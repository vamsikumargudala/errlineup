"""Check the scanner against Python itself.

Random programs are written, scanned and then really run. Whenever an error comes out, the scanner's claims
about it must match what happened. The seeds are fixed, so a failure can be repeated. Set
ERRLINEUP_FUZZ_PROGRAMS to try more programs than the default.
"""

import os
import random
import re

import pytest

from errlineup.models import VALUE
from errlineup.scanner import scan

PROGRAMS = int(os.environ.get("ERRLINEUP_FUZZ_PROGRAMS", "250"))
VARIABLES = ["a", "b", "c"]


class Flow:
    """Writes functions full of branches, loops, handlers and early exits."""

    PRELUDE = """
import contextlib
def boom(x):
    if x == 1: raise KeyError(x)
    if x == 2: raise ValueError(x)
"""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.errors = 0

    def program(self):
        return f"{self.PRELUDE}\ndef f(a, b, c):\n" + "\n".join(self.block(0, False, 1)) + "\n"

    def simple(self):
        v, n = self.rng.choice(VARIABLES), self.rng.randint(0, 3)
        return self.rng.choice([f"({v} or 0) {op} {n}" for op in ("==", "!=", "<", "<=", ">", ">=")]
                               + [f"{v} in (0, {n})", f"{v} not in (0, {n})", f"{v} is None", f"{v} is not None", v])

    def condition(self, depth=0):
        kind = self.rng.random() if depth < 2 else 0
        if kind < 0.6:
            return self.simple()
        if kind < 0.75:
            return f"{self.condition(depth + 1)} and {self.condition(depth + 1)}"
        if kind < 0.9:
            return f"({self.condition(depth + 1)} or {self.condition(depth + 1)})"
        return f"not ({self.condition(depth + 1)})"

    def block(self, depth, loop, indent):
        return [line for _ in range(self.rng.randint(1, 3)) for line in self.statement(depth, loop, indent)]

    def statement(self, depth, loop, indent):
        pad, rng = "    " * indent, self.rng

        def inside(looping=loop, extra=1):
            return self.block(depth + 1, looping, indent + extra)

        kind = rng.choices(["leaf", "if", "for", "while", "try", "match", "with"], [18, 42, 9, 7, 12, 8, 4])[0]
        if depth >= 4 or kind == "leaf":
            self.errors += 1
            error = f"raise RuntimeError('error {self.errors}')"
            return [pad + rng.choice(["pass", "return", error, error, *(["break", "continue"] if loop else [])])]
        if kind == "if":
            lines = [f"{pad}if {self.condition()}:", *inside()]
            for _ in range(rng.choice([0, 0, 1, 2])):
                lines += [f"{pad}elif {self.condition()}:", *inside()]
            return lines + ([f"{pad}else:", *inside()] if rng.random() < 0.4 else [])
        if kind == "for":
            lines = [f"{pad}for i{indent} in range({rng.randint(0, 2)}):", *inside(True)]
            return lines + ([f"{pad}else:", *inside()] if rng.random() < 0.3 else [])
        if kind == "while":  # ends for sure, because the last line leaves it
            lines = [f"{pad}while {self.condition()}:", *inside(True), f"{pad}    break"]
            return [f"{pad}pass"] if any("continue" in line for line in lines) else lines
        if kind == "try":
            caught = rng.choice(["ValueError", "KeyError", "(KeyError, ValueError)", "Exception"])
            lines = [f"{pad}try:", f"{pad}    boom({rng.choice(VARIABLES)})", *(inside() if rng.random() < 0.5 else [])]
            lines += [f"{pad}except {caught}:", *inside()]
            return lines + ([f"{pad}else:", *inside()] if rng.random() < 0.3 else [])
        if kind == "match":
            lines = [f"{pad}match {rng.choice(VARIABLES)}:"]
            for _ in range(rng.randint(1, 2)):
                guard = rng.choice(["", f" if {self.simple()}"])
                lines += [f"{pad}    case {rng.choice(['0', '1', 'None', '1 | 2'])}{guard}:", *inside(extra=2)]
            return lines + ([f"{pad}    case _:", *inside(extra=2)] if rng.random() < 0.5 else [])
        return [f"{pad}with contextlib.nullcontext():", *inside()]


@pytest.mark.milestone("P2.3")
def test_every_condition_on_a_card_was_true_when_the_error_happened(tmp_path):
    flow, file, errors, conditions = Flow(20261224), tmp_path / "program.py", 0, 0
    for _ in range(PROGRAMS):
        source = flow.program()
        try:
            compiled = compile(source, "program", "exec")
        except SyntaxError:
            continue  # such as a case that can never be reached
        file.write_text(source)
        sites = {s.line: s for s in scan(file).sites}
        space: dict = {}
        exec(compiled, space)  # noqa: S102
        for args in [(a, b, c) for a in (None, 0, 1, 2, 3) for b in (None, 0, 1) for c in (None, 0, 2)]:
            try:
                space["f"](*args)
            except RuntimeError as error:
                frame = error.__traceback__.tb_next.tb_frame
                line = error.__traceback__.tb_next.tb_lineno
                assert line in sites, f"missed the error on line {line} of\n{source}"
                assert sites[line].message == str(error)
                errors += 1
                for text in sites[line].conditions:
                    if re.fullmatch(r"`[^`…]*`", text):
                        holds = eval(text.strip("`"), space, frame.f_locals)  # noqa: S307
                        assert holds, f"{text} was false for f{args}, line {line} of\n{source}"
                        conditions += 1
            except (KeyError, ValueError):
                pass  # boom() outside a try
    assert errors > PROGRAMS * 10
    assert conditions > errors


CLASSES = """
LIMIT, WORD = 10, "word"
MODE = "fast"
class Plain(Exception): pass
class Coded(Exception):
    def __init__(self, text, code=7):
        super().__init__(f"E{code}: {text}")
class Child(Coded):
    prefix = "child "
    def __init__(self, n):
        super().__init__(self.prefix + "n=" + str(n), code=n)
class Shown(Exception):
    tail = "gone"
    def __init__(self, what="thing"):
        self.what = what
    def __str__(self):
        return f"{self.what} is {self.tail}"
class Late(Shown):
    tail = "late"
class Hidden(Exception):
    message = "never shown"
class Template(Exception):
    fmt = "nothing"
    def __init__(self, **kw):
        super().__init__(self.fmt.format(**kw))
class Filled(Template):
    fmt = "{x} of {y} left"
"""


class Messages:
    """Writes functions that put a message together in every way we claim to read."""

    PIECES = ("port", "too large", "100%", "bad", "a b", "-", "50", "None", "", " tab\there", "é")
    VALUES = ("n", "s", "len(s)", "s.upper()", "n + 1", "str(n)", "LIMIT", "MODE", "WORD")

    def __init__(self, seed):
        self.rng = random.Random(seed)

    def words(self, double=""):
        text = " ".join(self.rng.choice(self.PIECES) for _ in range(self.rng.randint(0, 3)))
        return text.replace(double, double * 2) if double else text

    def value(self):
        return self.rng.choice(self.VALUES)

    def text(self, depth=0):
        rng = self.rng
        kind = rng.randint(0, 9) if depth < 3 else 0
        if kind <= 1:
            return repr(self.words())
        if kind <= 3:
            tail = rng.choice(["", "", "!r", "!s", ":>8"])
            return f"f{self.words() + ' {' + self.value() + tail + '} ' + self.words()!r}"
        if kind == 4:
            shape = rng.choice(["%s", "%r", "%s.", "%8s"])
            return f"{self.words('%') + ' ' + shape + ' %s'!r} % ({self.value()}, {self.value()})"
        if kind == 5:
            shape = rng.choice(["{}", "{0} {0}", "{a}", "{!r}", "{:>5}", "{0}/{a}"])
            return f"{self.words() + ' ' + shape!r}.format({self.value()}, a={self.value()})"
        if kind == 6:
            return f"{self.text(depth + 1)} + {self.text(depth + 1)}"
        if kind == 7:
            method = rng.choice(["strip()", "upper()", "lower()", "title()", "rstrip('-')", "lstrip()"])
            return f"({self.text(depth + 1)}).{method}"
        if kind == 8:
            return f"', '.join([{self.text(depth + 1)}, {self.text(depth + 1)}])"
        return f"({rng.choice(['None', 'WORD'])} or {self.text(depth + 1)})"

    def body(self):
        text = self.text()
        return self.rng.choice([
            [f"raise ValueError({text})"],
            [f"raise {self.rng.choice(['Plain', 'Coded', 'Shown', 'Late', 'Hidden'])}({text})"],
            [f"msg = {text}", "raise ValueError(msg)"],
            [f"msg = {text}", f"msg += {self.text(1)}", "raise ValueError(msg)"],
            [f"if n: msg = {text}", "else: msg = 'other'", "raise ValueError(msg)"],
            [self.rng.choice(["raise Child(n)", "raise Shown()", "raise Late", "raise Late(s)", "raise Hidden",
                              "raise Hidden()", "raise Filled(x=n, y=s)", "raise Template()", "raise Coded('x', 3)",
                              "raise Coded(text=s)", "raise Plain"])],
        ])


@pytest.mark.milestone("P2.1")
@pytest.mark.milestone("P2.2")
def test_every_predicted_message_is_what_python_shows(tmp_path):
    writer, file, checked, exact = Messages(20261224), tmp_path / "program.py", 0, 0
    for _ in range(PROGRAMS * 4):
        body = writer.body()
        source = CLASSES + "def f(n, s):\n" + "".join(f"    {line}\n" for line in body)
        file.write_text(source, encoding="utf-8")
        site = scan(file).sites[-1]
        said = site.message or ""
        space: dict = {}
        exec(compile(source, "program", "exec"), space)  # noqa: S102
        for args in ((0, "s p"), (5, "")):
            with pytest.raises(Exception) as caught:
                space["f"](*args)
            real = " ".join(str(caught.value).split())
            assert type(caught.value).__name__ == site.label, body
            pattern = "".join(".*" if part == VALUE else re.escape(part).replace(r"\ ", r"\s*")
                              for part in re.split(f"({VALUE})", said))
            assert re.fullmatch(pattern, real), f"{body}\n  predicted: {said}\n  real:      {real}"
            checked += 1
            exact += said == real
    assert checked == PROGRAMS * 8
    assert exact > checked / 5
