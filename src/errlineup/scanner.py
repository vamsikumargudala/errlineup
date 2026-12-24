"""Find every place that raises or logs an error. Reads source with `ast` and never runs it."""

from __future__ import annotations

import ast
import fnmatch
import io
import os
import re
import tokenize
import warnings
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from .conditions import Condition, code, describe, exception_name
from .errortext import ErrorClasses, builtin_exception
from .messages import (
    Env,
    Text,
    add,
    bound_names,
    common,
    dotted,
    names_in,
    percent,
    render,
    simple_assignment,
    tidy,
)
from .models import VALUE, Kind, Site

SKIP_FOLDERS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".tox", ".nox",
                ".eggs", "site-packages", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
SKIP_TOP_FOLDERS = {"build", "dist"}
TEST_FOLDERS = {"test", "tests"}

# These signal control flow, so nobody ever reads them as an error.
SIGNALS = {"NotImplementedError", "StopIteration", "StopAsyncIteration", "GeneratorExit", "KeyboardInterrupt",
           "CancelledError"}
QUIET_WITHOUT_TEXT = {"SystemExit", "EOFError", "Exit", "Abort"}
# Built-ins raised bare in other dunder methods are how Python protocols work.
ORDINARY_DUNDERS = {"__init__", "__new__", "__call__", "__enter__", "__exit__", "__aenter__", "__aexit__",
                    "__post_init__"}
LOG_LEVELS = {"error", "critical", "fatal"}
LOGGER_NAME = re.compile(r"(?:^|_)log(?:ging)?$|logger$", re.I)
INTERESTING = re.compile(r"\b(?:raise|assert|error|critical|fatal)\b")
"""Every error the scanner reports has one of these words on one of its lines."""
IGNORE_COMMENT = re.compile(r"#\s*errlineup:\s*ignore\b")
MAX_CONDITIONS = 4
MOST_NAMES = 20
"""How many of the variables behind a value are remembered."""


@dataclass(frozen=True)
class Problem:
    """A file that couldn't be scanned."""

    file: str
    line: int
    reason: str


@dataclass
class ScanResult:
    sites: list[Site] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    files: int = 0


@dataclass(frozen=True)
class _Handler:
    names: tuple[str, ...]
    """Empty for a bare `except:`."""
    surfaces: bool
    """It re-raises, uses the caught error, or prints its traceback."""


@dataclass(frozen=True)
class _Place:
    """Where the walker currently is."""

    function: str = ""
    dunder: bool = False
    conditions: tuple[Condition, ...] = ()
    handlers: tuple[tuple[_Handler, ...], ...] = ()

    def when(self, condition: Condition) -> _Place:
        """Enter a condition. A strong one replaces earlier exits and loops, which now matter less."""
        if condition.weak:
            return replace(self, conditions=(*self.conditions, condition))
        kept = tuple(c for c in self.conditions if not c.weak)
        return replace(self, conditions=(*kept, condition))


def scan(root: str | Path, *, exclude: Sequence[str] = (), logs: bool = True) -> ScanResult:
    """Scan a folder or a single file.

    Each syntax tree is dropped as soon as its file has been walked. Only raises are kept until the end,
    because the text of an exception may be set by a class in a file that comes later.
    """
    base = Path(root)
    if not base.exists():
        raise FileNotFoundError(f"no such file or folder: {base}")
    result = ScanResult()
    errors = ErrorClasses(base)
    walkers: list[_Walker] = []

    def closed(exc: OSError) -> None:
        folder = Path(exc.filename or base)
        shown = folder.relative_to(base).as_posix() if folder.is_relative_to(base) else str(folder)
        result.problems.append(Problem(shown, 1, f"can't open the folder: {exc.strerror}"))

    for path in _python_files(base, exclude, closed):
        name = path.name if base.is_file() else path.relative_to(base).as_posix()
        result.files += 1
        try:
            source = path.read_bytes()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(source)
            walker = _Walker(name, _lines(source), tree, errors, logs)
            walkers.append(walker)
            walker.walk(tree)
        except SyntaxError as exc:
            result.problems.append(Problem(name, exc.lineno or 1, f"syntax error: {exc.msg}"))
        except RecursionError:
            result.problems.append(Problem(name, 1, "the code is nested too deeply to follow"))
        except (OSError, ValueError) as exc:
            result.problems.append(Problem(name, 1, f"can't read the file: {exc}"))
    for walker in walkers:
        try:
            walker.finish()
        except RecursionError:
            result.problems.append(Problem(walker.file, 1, "the code is nested too deeply to follow"))
        result.sites += walker.sites
    result.sites.sort(key=lambda s: (s.file, s.line))
    return result


def _lines(source: bytes) -> list[str]:
    """Lines as Python counts them. `str.splitlines` also splits at page breaks and other odd characters."""
    encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
    return source.decode(encoding, "replace").replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _python_files(base: Path, exclude: Sequence[str], closed: Callable[[OSError], None]) -> Iterator[Path]:
    if base.is_file():
        yield base
        return
    for folder, subfolders, files in os.walk(base, onerror=closed):
        here = Path(folder)
        relative = here.relative_to(base)
        subfolders[:] = sorted(
            d for d in subfolders
            if d not in SKIP_FOLDERS | TEST_FOLDERS
            and not (here == base and d in SKIP_TOP_FOLDERS)
            and not (here / d / "pyvenv.cfg").exists()
            and not _excluded((relative / d).as_posix(), exclude)
        )
        for file in sorted(files):
            is_test = file.startswith("test_") or file.endswith("_test.py") or file == "conftest.py"
            if (file.endswith(".py") and not is_test and not _excluded((relative / file).as_posix(), exclude)
                    and (here / file).is_file()):  # not a pipe, and not a link to nowhere
                yield here / file


def _excluded(path: str, patterns: Sequence[str]) -> bool:
    """A pattern with a slash is matched from the top. Without one, it matches a name at any depth."""
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(path if "/" in p else name, p) for p in (p.rstrip("/") for p in patterns))


def _module_constants(tree: ast.Module, changed: set[str]) -> Env:
    """What each name holds that is assigned exactly once at module level."""
    counts = Counter(bound_names(tree.body))
    env: Env = {}
    for node in tree.body:
        target, value = simple_assignment(node)
        if target and value is not None and counts[target] == 1 and target not in changed:
            env[target] = render(value, env)
    return env


class _Walker:
    """Walks one file, tracking which conditions hold and what each variable contains."""

    def __init__(self, file: str, lines: list[str], tree: ast.Module, errors: ErrorClasses,
                 logs: bool) -> None:
        self.file = file
        self.logs = logs
        self.errors = errors
        self.sites: list[Site] = []
        self.raises: list[tuple[ast.Raise, _Place, Env]] = []
        self.modules: set[str] = set()
        self.shared: set[str] = set()
        """Names some inner function changes with `nonlocal`. Their value is anyone's guess."""
        self.ignored = {n for n, line in enumerate(lines, 1) if IGNORE_COMMENT.search(line)}
        self.interesting = [n for n, line in enumerate(lines, 1) if INTERESTING.search(line)]

        errors.add_file(file)
        found: list[ast.ClassDef] = []
        changed: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                found.append(node)
            elif isinstance(node, ast.Global):
                changed.update(node.names)
            elif isinstance(node, ast.Nonlocal):
                self.shared.update(node.names)
            elif isinstance(node, ast.Import | ast.ImportFrom):
                errors.add_import(node, file)
                if isinstance(node, ast.Import):
                    self.modules.update((a.asname or a.name).split(".")[0] for a in node.names)
        self.constants = _module_constants(tree, changed)
        for node in found:
            errors.add(node, file, lines, self.constants)

    def walk(self, tree: ast.Module) -> None:
        if self.interesting:
            self.block(tree.body, _Place(), dict(self.constants))

    def finish(self) -> None:
        """Work out the raises, now that every class in the project is known."""
        for node, place, env in self.raises:
            self.raise_(node, place, env)
        self.raises = []

    def worth_reading(self, node: ast.stmt) -> bool:
        """False when no line of this statement can raise or log anything."""
        i = bisect_left(self.interesting, node.lineno)
        return i < len(self.interesting) and self.interesting[i] <= (node.end_lineno or node.lineno)

    def is_ignored(self, node: ast.stmt) -> bool:
        return any(n in self.ignored for n in range(node.lineno, (node.end_lineno or node.lineno) + 1))

    # Statements. Each step returns the place after the statement, or None if the code never gets past it.

    def block(self, body: Sequence[ast.stmt], place: _Place, env: Env) -> _Place | None:
        ended = False
        for node in body:
            after = self.statement(node, place, env)
            if after is None:
                ended = True
            else:
                place = after
        return None if ended else place

    def statement(self, node: ast.stmt, place: _Place, env: Env) -> _Place | None:
        self.rebind(node, env)
        match node:
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                self.function(node, place)
                env.pop(node.name, None)
            case ast.ClassDef():
                inside = _Place(function=_inside(place.function, node.name))
                self.block(node.body, inside, dict(self.constants))
                env.pop(node.name, None)
            case ast.If():
                return self.if_(node, place, env)
            case ast.While():
                return self.while_(node, place, env)
            case ast.For() | ast.AsyncFor():
                return self.for_(node, place, env)
            case ast.Try() | ast.TryStar():
                return self.try_(node, place, env)
            case ast.With() | ast.AsyncWith():
                after = self.block(node.body, place, env)
                hides = any(exception_name(getattr(i.context_expr, "func", i.context_expr)) in
                            ("suppress", "raises") for i in node.items)
                return place if hides else after
            case ast.Match():
                return self.match_(node, place, env)
            case ast.Assert(test=test, msg=msg) if msg is not None:
                here = place.when(describe(test, False))
                text = render(msg, env)
                self.add(node, "assert", "AssertionError", text, here, names_in(msg), env, builtin=True)
            case ast.Raise():
                self.raises.append((node, place, dict(env)))
                return None
            case ast.Return() | ast.Continue() | ast.Break():
                return None
            case ast.Expr(value=ast.Call() as call):
                self.log(node, call, place, env)
            case ast.Assign() | ast.AnnAssign() | ast.AugAssign():
                self.assign(node, env)
            case _:
                for name in bound_names([node]):
                    env.pop(name, None)
        return place

    def function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, place: _Place) -> None:
        if not self.worth_reading(node):
            return
        a = node.args
        params = [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]
        local = {p.arg for p in params if p} | set(bound_names(node.body))
        name = node.name
        dunder = name.startswith("__") and name.endswith("__") and name not in ORDINARY_DUNDERS
        self.block(
            node.body,
            _Place(function=_inside(place.function, name), dunder=dunder),
            {k: v for k, v in self.constants.items() if k not in local},
        )

    def if_(self, node: ast.If, place: _Place, env: Env) -> _Place | None:
        env_yes, env_no = dict(env), dict(env)
        yes = self.block(node.body, place.when(describe(node.test, True)), env_yes)
        no_place = place.when(describe(node.test, False))
        no = self.block(node.orelse, no_place, env_no)
        _merge(env, [e for e, p in ((env_yes, yes), (env_no, no)) if p is not None])
        if yes is None and no is None:
            return None
        survivor = no if yes is None else yes if no is None else None
        if survivor is None:
            return place
        # Only one branch gets past here, so its condition holds from now on, as do its own exits.
        entered = sum(not c.weak for c in place.conditions)
        gained = tuple(replace(c, weak=True) for c in survivor.conditions[entered:])
        return replace(place, conditions=(*place.conditions, *gained))

    def while_(self, node: ast.While, place: _Place, env: Env) -> _Place | None:
        self.forget(node, env)
        endless = isinstance(node.test, ast.Constant) and bool(node.test.value)
        self.block(node.body, place if endless else place.when(describe(node.test, True)), dict(env))
        ended = place if endless else place.when(describe(node.test, False, weak=True))
        self.block(node.orelse, ended, dict(env))
        breaks = _has_break(node.body)
        if endless and not breaks:
            return None
        return place if breaks else ended

    def for_(self, node: ast.For | ast.AsyncFor, place: _Place, env: Env) -> _Place | None:
        self.forget(node, env)
        looping = Condition(lambda: f"looping over {code(node.iter)}", weak=True, loop=True)
        self.block(node.body, place.when(looping), dict(env))
        ended = place.when(
            Condition(lambda: f"the loop over {code(node.iter)} ended without a result", weak=True))
        if node.orelse:
            breaks = _has_break(node.body)
            # After a break the else part never ran, so nothing it sets is certain.
            after = self.block(node.orelse, ended, dict(env) if breaks else env)
            if breaks:
                self.forget(node, env)
            return place if breaks else after
        return ended if _has_return(node.body) and not _has_break(node.body) else place

    def try_(self, node: ast.Try | ast.TryStar, place: _Place, env: Env) -> _Place | None:
        caught = tuple(_handler(h) for h in node.handlers)
        inside = replace(place, handlers=(*place.handlers, caught)) if caught else place
        env_body = dict(env)
        after: _Place | None = self.block(node.body, inside, env_body)
        self.forget(node, env)
        if node.orelse and after is not None:
            after = self.block(node.orelse, replace(after, handlers=place.handlers), env_body)
        survivors: list[Condition] = []
        for h in node.handlers:
            failed = _failure(h, node.body)
            env_handler = dict(env)
            if self.block(h.body, place.when(failed), env_handler) is not None:
                survivors.append(replace(failed, weak=True))
        if node.finalbody and self.block(node.finalbody, place, dict(env)) is None:
            return None
        if after is not None:
            return place
        if not survivors:
            return None
        return place.when(survivors[0]) if len(survivors) == 1 else place

    def match_(self, node: ast.Match, place: _Place, env: Env) -> _Place | None:
        subject = node.subject
        unmatched = Condition(lambda: f"{code(subject)} matches none of the known cases",
                              lambda: [n for n in names_in(subject) if n not in ("self", "cls")])
        envs: list[Env] = []
        some_end = open_ended = True
        for case in node.cases:
            anything = isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None
            if anything and not case.guard:
                open_ended = False
                inside = place.when(unmatched)
            else:
                inside = place.when(_matches(subject, case))
            env_case = dict(env)
            for name in bound_names([case.pattern]):
                env_case.pop(name, None)
            if self.block(case.body, inside, env_case) is not None:
                some_end = False
                envs.append(env_case)
        _merge(env, [*envs, dict(env)] if open_ended else envs)
        if not some_end:
            return place
        return place.when(replace(unmatched, weak=True)) if open_ended else None

    def assign(self, node: ast.Assign | ast.AnnAssign | ast.AugAssign, env: Env) -> None:
        name, value = simple_assignment(node)
        if name in self.shared:
            env.pop(name, None)
            return
        if name and value is not None:
            text = render(value, env)
            # `m` still comes from `metric` after `m = metric.strip()` and then `m = ALIASES.get(m, m)`.
            behind = [n for used in text.names if (known := env.get(used.split(".")[0])) for n in known.names]
            env[name] = replace(text, names=tuple(dict.fromkeys([*text.names, *behind]))[:MOST_NAMES])
            return
        if (isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name)
                and node.target.id not in self.shared):
            longer = add(env.get(node.target.id), render(node.value, env))
            if longer and isinstance(node.op, ast.Add):
                env[node.target.id] = longer
                return
        for bound in bound_names([node]):
            env.pop(bound, None)

    def rebind(self, node: ast.stmt, env: Env) -> None:
        """Forget variables that change inside an expression, as `if (m := find()):` does."""
        match node:
            case ast.If() | ast.Assert():
                parts: list[ast.AST] = [node.test]
            case ast.With() | ast.AsyncWith():
                parts = list(node.items)
            case ast.Match():
                parts = [node.subject]
            case ast.Expr() | ast.Assign() | ast.AnnAssign() | ast.AugAssign() if node.value:
                parts = [node.value]
            case _:
                return
        for name in bound_names(parts):
            env.pop(name, None)

    def forget(self, node: ast.stmt, env: Env) -> None:
        """Drop variables this statement may change an unknown number of times."""
        for name in bound_names(ast.iter_child_nodes(node)):
            env.pop(name, None)

    # Errors

    def raise_(self, node: ast.Raise, place: _Place, env: Env) -> None:
        exc = node.exc
        while (isinstance(exc, ast.Call) and isinstance(exc.func, ast.Attribute)
               and exc.func.attr == "with_traceback"):
            exc = exc.func.value
        if exc is None:
            return
        call = exc if isinstance(exc, ast.Call) else None
        path = dotted(call.func if call else exc) or ""
        name = path.rsplit(".", 1)[-1]
        looks_like_a_class = name.lstrip("_")[:1].isupper() or builtin_exception(name) is not None
        if call is None and not looks_like_a_class:
            if not isinstance(exc, ast.Name | ast.Attribute | ast.Subscript):
                self.add(node, "raise", "Error", Text(VALUE), place, names_in(exc), env, builtin=True)
            return
        shown_as, builtin = self.errors.find(path, self.file)
        label = shown_as if looks_like_a_class else "Error"
        if label in SIGNALS:
            return
        text = self.errors.message(path, call, env, self.file)
        if not looks_like_a_class and (text is None or " " not in text.text):
            # Built by a helper such as `raise self.make_error("bad_id")`, so the real text is out of sight.
            text = Text(VALUE)
        if text is None and label in QUIET_WITHOUT_TEXT:
            return
        if label in QUIET_WITHOUT_TEXT and text is not None and not text.has_words:
            return
        if text is None and builtin and place.dunder:
            return
        if self.caught_here(path, place):
            return
        shown = names_in(call) if call else []
        self.add(node, "raise", label, text, place, shown, env, builtin=builtin or label == "Error")

    def caught_here(self, path: str, place: _Place) -> bool:
        """True when a `try` in this same function swallows the error before anyone sees it."""
        family = self.errors.family(path, self.file)
        for handlers in reversed(place.handlers):
            for h in handlers:
                everything = not h.names or {"Exception", "BaseException"} & set(h.names)
                if everything or any(family.is_a(n) for n in h.names):
                    return not h.surfaces
        return False

    def log(self, node: ast.Expr, call: ast.Call, place: _Place, env: Env) -> None:
        func = call.func
        if not self.logs or not isinstance(func, ast.Attribute) or func.attr not in LOG_LEVELS:
            return
        made = isinstance(func.value, ast.Call) and exception_name(func.value.func) == "getLogger"
        if not made and not LOGGER_NAME.search(exception_name(func.value)):
            return
        for k in call.keywords:
            off = isinstance(k.value, ast.Constant) and not k.value.value
            if k.arg in ("exc_info", "stack_info") and not off:
                return
        text: Text | None = None
        if call.args:
            text = render(call.args[0], env)
            if text.is_str and len(call.args) > 1:
                text = percent(text, call.args[1:], env)
        level = "ERROR" if func.attr == "error" else "CRITICAL"
        self.add(node, "log", level, text, place, names_in(call), env, builtin=True)

    def add(self, node: ast.stmt, kind: Kind, label: str, text: Text | None, place: _Place,
            shown: list[str], env: Env, *, builtin: bool) -> None:
        if self.is_ignored(node):
            return
        conditions = place.conditions
        nearest = _nearest(conditions)
        names = [*(text.names if text else ()), *shown]
        # After `parts = urlsplit(url)`, a message that shows `url` also tells the reader about `parts`.
        for name in (n for c in nearest for n in c.tested):
            source = env.get(name.split(".")[0])
            if source and set(source.names) & set(names):
                names.append(name)
        message = tidy(text.text) if text else None
        self.sites.append(Site(
            file=self.file,
            line=node.lineno,
            function=place.function,
            kind=kind,
            label=label,
            message=message or None,
            conditions=tuple(c.text for c in _shown(conditions)),
            trigger=" and ".join(c.text for c in nearest),
            builtin=builtin,
            dynamic=bool(text and VALUE in text.text and not text.has_words),
            tested=tuple(dict.fromkeys(
                n for c in nearest for n in c.tested if n.split(".")[0] not in self.modules)),
            mentioned=tuple(dict.fromkeys(names)),
        ))


def _nearest(conditions: tuple[Condition, ...]) -> tuple[Condition, ...]:
    """The exits since the last strong condition, or that condition itself. Loops only as a last resort."""
    trailing: list[Condition] = []
    for c in reversed(conditions):
        if not c.weak:
            break
        trailing.append(c)
    exits = [c for c in reversed(trailing) if not c.loop]
    if exits:
        return tuple(exits)
    strong = [c for c in conditions if not c.weak]
    return (strong[-1],) if strong else tuple(reversed(trailing))


def _shown(conditions: tuple[Condition, ...]) -> tuple[Condition, ...]:
    """What the card lists: the nearest few, without repeats."""
    unique = {c.text: c for c in conditions}
    if any(not c.loop for c in unique.values()):
        unique = {t: c for t, c in unique.items() if not c.loop}
    return tuple(unique.values())[-MAX_CONDITIONS:]


def _inside(outer: str, name: str) -> str:
    return f"{outer}.{name}" if outer else name


def _merge(env: Env, outcomes: list[Env]) -> None:
    """Keep only what is certain after any of the branches that get here."""
    if outcomes:
        certain = common(outcomes)
        env.clear()
        env.update(certain)


def _has_break(body: Sequence[ast.stmt]) -> bool:
    for node in body:
        if isinstance(node, ast.Break):
            return True
        if isinstance(node, ast.For | ast.AsyncFor | ast.While):
            if _has_break(node.orelse):
                return True
            continue
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        if any(_has_break(part) for part in _bodies(node)):
            return True
    return False


def _has_return(body: Sequence[ast.stmt]) -> bool:
    return any(
        isinstance(node, ast.Return)
        or (not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            and any(_has_return(part) for part in _bodies(node)))
        for node in body
    )


def _bodies(node: ast.stmt) -> Iterator[list[ast.stmt]]:
    for name in ("body", "orelse", "finalbody"):
        part = getattr(node, name, None)
        if part:
            yield part
    for name in ("handlers", "cases"):
        for child in getattr(node, name, []):
            yield child.body


def _handler(h: ast.ExceptHandler) -> _Handler:
    kinds = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else []
    surfaces = False
    for node in (n for stmt in h.body for n in ast.walk(stmt)):
        reraises = isinstance(node, ast.Raise) and node.exc is None
        uses = h.name is not None and isinstance(node, ast.Name) and node.id == h.name
        prints = isinstance(node, ast.Attribute) and node.attr in ("exception", "print_exc", "format_exc",
                                                                   "exc_info")
        if reraises or uses or prints:
            surfaces = True
    return _Handler(tuple(exception_name(k) for k in kinds), surfaces)


def _matches(subject: ast.expr, case: ast.match_case) -> Condition:
    guard = case.guard
    return Condition(lambda: f"{code(subject)} matches {code(case.pattern)}"
                     + (f" and {code(guard)}" if guard else ""))


def _failure(h: ast.ExceptHandler, body: list[ast.stmt]) -> Condition:
    return Condition(lambda: _failure_text(h, body[0]))


def _failure_text(h: ast.ExceptHandler, first: ast.stmt) -> str:
    kinds = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else []
    what = " or ".join(f"`{exception_name(k) or 'an error'}`" for k in kinds) or "an error"
    source: ast.AST = first
    if isinstance(first, ast.Expr | ast.Return | ast.Assign | ast.AnnAssign | ast.AugAssign) and first.value:
        source = first.value.value if isinstance(first.value, ast.Await) else first.value
    if isinstance(first, ast.With | ast.AsyncWith):
        source = first.items[0].context_expr
    elif isinstance(first, ast.If | ast.For | ast.AsyncFor | ast.While | ast.Try | ast.TryStar | ast.Match
                    | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return f"{what} was raised"
    return f"{code(source, 80)} raised {what}"
