"""Check the scanner against Python itself.

Random programs are written, scanned and then really run. Whenever an error comes out, the scanner's claims
about it must match what happened. The seeds are fixed, so a failure can be repeated. Set
ERRLINEUP_FUZZ_PROGRAMS to try more programs than the default.
"""

import os
import random
import re

import pytest
from helpers import fits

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
            real = str(caught.value)
            assert type(caught.value).__name__ == site.label, body
            assert fits(said, real), f"{body}\n  predicted: {said}\n  real:      {real}"
            checked += 1
            exact += said == " ".join(real.split())
    assert checked == PROGRAMS * 8
    assert exact > checked / 5


class Families:
    """Writes exception classes that decide their text in every way we claim to follow."""

    WORDS = ("no such port", "E1", "disk is full", "", "100%")
    SHAPES = (
        [("A", "{base}")],
        [("A", "{base}"), ("B", "A")],
        [("M", ""), ("A", "{base}, M")],
        [("M", ""), ("A", "M, {base}")],
        [("A", "{base}"), ("B", "A"), ("C", "A"), ("D", "B, C")],
    )

    def __init__(self, seed):
        self.rng = random.Random(seed)

    def word(self):
        return repr(self.rng.choice(self.WORDS))

    def text(self, names):
        """An expression for a message that may use one of these variables."""
        name = self.rng.choice(names) if names else "'k'"
        return self.rng.choice([self.word(), name, f"'got ' + str({name})", f"'%s is bad' % ({name},)",
                                f"'{{}} left'.format({name})", f"({name} or 'nothing')"])

    def step(self, names, name, parents, rest):
        """One statement of `__init__`. Adds what it defines to `names`."""
        rng, value = self.rng, self.text(names)
        some = rng.choice(names) if names else "self"
        given = rng.choice(["", value, value, f"{value}, {self.text(names)}", *(["*args"] if "*args" in rest else [])])
        call = rng.choice([f"super().__init__({given})", f"super({name}, self).__init__({given})",
                           f"{rng.choice(parents)}.__init__(self, {given})"])
        target = rng.choice(["self.message", "self.code", "msg"])
        kind = rng.choices(["set", "pair", "add", "change", "leave", "call", "maybe", "loop", "default", "args"],
                           [22, 5, 5, 4, 4, 32, 9, 3, 10, 6])[0]
        if kind in ("set", "pair"):
            names.append(target)
            return [f"{target} = {value}" if kind == "set" else f"{target}, self.code = {value}, {some}"]
        if kind == "add":
            return [f"msg = str({some})", f"msg += {self.word()}"]
        if kind == "leave":
            return [f"if {some}:", "    return"]
        if kind == "maybe":
            return [f"if {some}:", f"    {call}", "else:", f"    super().__init__({self.text(names)})"]
        if kind == "loop":
            return ["for _ in range(1):", f"    {call}"]
        if kind == "default":
            return [f"if {some} is None:", f"    {some} = {self.word()}"] if names else ["pass"]
        return {"change": ["self.change()"], "call": [call], "args": [f"self.args = ({value}, {some})[:{rng.choice([1, 2])}]"
                if rng.random() < 0.2 else f"self.args = ({value},)"]}[kind]

    def cls(self, name, parents):
        """The source of a class, and what its `__init__` takes (None if it has none)."""
        rng, lines, names, takes = self.rng, [], [], None
        if rng.random() < 0.4:
            lines += [f"    message = {self.word()}"]
            names += ["self.message"]
        if rng.random() < 0.6:
            params, rest = ["a", "b"][: rng.randint(0, 2)], rng.choice(["", "", "*args", "**kw", "*args, **kw"])
            default = rng.choice(["", "", "=None", "='thing'"])
            takes = (params, default, rest)
            inside = [*names, *params]
            signature = ", ".join(["self", *(p + default for p in params), *([rest] if rest else [])])
            lines += [f"    def __init__({signature}):"]
            for _ in range(rng.randint(1, 4)):
                lines += ["        " + x for x in self.step(inside, name, parents or ["object"], rest)]
            names = [n for n in dict.fromkeys(inside) if n.startswith("self.")]
        if rng.random() < 0.3:
            some = rng.choice(names) if names else "self.args"
            lines += ["    def __str__(self):", *("        " + x for x in rng.choice([
                [f"return str({self.text(names)})"], ["return super().__str__()"], ["return f'[{super().__str__()}]'"],
                ["return str(self.args[0]) if self.args else 'none'"], ["for x in self.args:", "    return 'a'", "return 'b'"],
                [f"if {some}:", "    return 'first text'", "return 'second text'"],
                [f"out = str({self.text(names)})", f"if {some}:", "    out += ' and more'", "return out"]]))]
        lines += ["    def change(self):", "        self.message = 'changed'"]
        return [f"class {name}({', '.join(parents)}):", *lines], takes

    def program(self):
        rng, lines, takes = self.rng, [], {}
        base = rng.choice(["Exception", "ValueError", "RuntimeError"])
        for name, above in rng.choice(self.SHAPES):
            parents = [p for p in above.format(base=base).split(", ") if p]
            source, own = self.cls(name, parents)
            lines += source
            takes[name] = own or next((takes[p] for p in parents if takes.get(p)), None)
        params, default, rest = takes[name] or (["a"] * rng.randint(0, 3), "", "")
        values = [rng.choice(["n", "s", "3", "None", self.word()]) for _ in params]
        if default and rng.random() < 0.5:
            values = values[:-1]
        if "*args" in rest and len(values) == len(params):
            values += rng.choice([[], ["n"], ["*(s, 1)"]])
        return "\n".join([*lines, "def f(n, s):", f"    raise {name}({', '.join(values)})"]) + "\n"


@pytest.mark.milestone("P2.2")
def test_every_exception_class_shows_what_we_predict(tmp_path):
    writer, file, checked, exact = Families(20261224), tmp_path / "program.py", 0, 0
    for _ in range(PROGRAMS * 4):
        source = writer.program()
        file.write_text(source, encoding="utf-8")
        site = scan(file).sites[-1]
        assert site.function == "f"
        space: dict = {}
        exec(compile(source, "program", "exec"), space)  # noqa: S102
        for args in ((0, "s p"), (5, ""), (None, "é")):
            with pytest.raises(Exception) as caught:
                space["f"](*args)
            error = caught.value
            if caught.traceback[-1].name != "f" or type(error).__name__ != site.label:
                continue  # the class can't be made this way
            try:
                real = str(error)
            except Exception:  # noqa: S112
                continue  # a `__str__` that returns None, for example
            assert fits(site.message, real), f"{source}\n  predicted: {site.message}\n  real:      {real}"
            checked += 1
            exact += (site.message or "") == " ".join(real.split())
    assert checked > PROGRAMS * 8
    assert exact > checked / 2
