"""Find every place that raises or logs an error. Reads source with `ast` and never runs it."""

from __future__ import annotations

import ast
import builtins
import fnmatch
import http
import os
import re
import warnings
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from .conditions import Condition, code, describe, exception_name
from .messages import Env, Text, dotted, names_in, percent, render, tidy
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
TEXT_KEYWORDS = ("detail", "message", "msg", "reason", "description", "error", "title", "text")
TEXT_ATTRIBUTES = ("message", "detail", "default_detail", "default_message", "msg", "description")
INTERESTING = re.compile(r"\b(?:raise|assert|error|critical|fatal)\b")
"""Every error the scanner reports has one of these words on one of its lines."""
IGNORE_COMMENT = re.compile(r"#\s*errlineup:\s*ignore\b")
MAX_CONDITIONS = 4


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
class _Class:
    """What matters about a class that might be an exception. The rest of its body is let go."""

    file: str
    parents: tuple[str, ...]
    init: ast.FunctionDef | None
    shows: ast.FunctionDef | None
    attributes: Env
    """Its class-level values, stored as `self.name`."""
    constants: Env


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
    classes: dict[str, list[_Class]] = {}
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
            walker = _Walker(name, _lines(source), tree, classes, logs)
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
    return source.replace(b"\r\n", b"\n").replace(b"\r", b"\n").decode("utf-8", "replace").split("\n")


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
    """Names assigned exactly once at module level to fixed text or numbers."""
    counts = Counter(_bound_names(tree.body))
    env: Env = {}
    for node in tree.body:
        target, value = _simple_assignment(node)
        if target and value is not None and counts[target] == 1 and target not in changed:
            text = render(value, env)
            if text.known:
                env[target] = text
    return env


def _read_class(node: ast.ClassDef, file: str, constants: Env) -> _Class:
    methods = {n.name: n for n in node.body if isinstance(n, ast.FunctionDef)}
    attributes: Env = {}
    for statement in node.body:
        name, value = _simple_assignment(statement)
        if name and value is not None:
            attributes[f"self.{name}"] = render(value, constants)
    parents = tuple(exception_name(b) for b in node.bases)
    return _Class(file, parents, methods.get("__init__"), methods.get("__str__"), attributes, constants)


def _simple_assignment(node: ast.stmt) -> tuple[str | None, ast.expr | None]:
    match node:
        case ast.Assign(targets=[ast.Name(id=name)], value=value):
            return name, value
        case ast.AnnAssign(target=ast.Name(id=name), value=value):
            return name, value
    return None, None


def _bound_names(nodes: Iterable[ast.AST]) -> Iterator[str]:
    """Every name these statements bind, without looking inside nested functions or classes."""
    for node in nodes:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            yield node.name
            continue
        if isinstance(node, ast.Lambda):
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store | ast.Del):
            yield node.id
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
            yield node.name
        elif isinstance(node, ast.MatchMapping) and node.rest:
            yield node.rest
        elif isinstance(node, ast.alias):
            yield (node.asname or node.name).split(".")[0]
        yield from _bound_names(ast.iter_child_nodes(node))


class _Walker:
    """Walks one file, tracking which conditions hold and what each variable contains."""

    def __init__(self, file: str, lines: list[str], tree: ast.Module, classes: dict[str, list[_Class]],
                 logs: bool) -> None:
        self.file = file
        self.logs = logs
        self.classes = classes
        self.sites: list[Site] = []
        self.raises: list[tuple[ast.Raise, _Place, Env]] = []
        self.modules: set[str] = set()
        self.shared: set[str] = set()
        """Names some inner function changes with `nonlocal`. Their value is anyone's guess."""
        self.ignored = {n for n, line in enumerate(lines, 1) if IGNORE_COMMENT.search(line)}
        self.interesting = [n for n, line in enumerate(lines, 1) if INTERESTING.search(line)]

        found: list[ast.ClassDef] = []
        changed: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                found.append(node)
            elif isinstance(node, ast.Global):
                changed.update(node.names)
            elif isinstance(node, ast.Nonlocal):
                self.shared.update(node.names)
            elif isinstance(node, ast.Import):
                self.modules.update((a.asname or a.name).split(".")[0] for a in node.names)
        self.constants = _module_constants(tree, changed)
        for node in found:
            if node.bases:  # an exception always has a parent
                classes.setdefault(node.name, []).append(_read_class(node, file, self.constants))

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
                if not self.is_ignored(node):
                    self.raises.append((node, place, dict(env)))
                return None
            case ast.Return() | ast.Continue() | ast.Break():
                return None
            case ast.Expr(value=ast.Call() as call):
                self.log(node, call, place, env)
            case ast.Assign() | ast.AnnAssign() | ast.AugAssign():
                self.assign(node, env)
            case _:
                for name in _bound_names([node]):
                    env.pop(name, None)
        return place

    def function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, place: _Place) -> None:
        if not self.worth_reading(node):
            return
        a = node.args
        params = [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]
        local = {p.arg for p in params if p} | set(_bound_names(node.body))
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
            for name in _bound_names([case.pattern]):
                env_case.pop(name, None)
            if self.block(case.body, inside, env_case) is not None:
                some_end = False
                envs.append(env_case)
        _merge(env, [*envs, dict(env)] if open_ended else envs)
        if not some_end:
            return place
        return place.when(replace(unmatched, weak=True)) if open_ended else None

    def assign(self, node: ast.Assign | ast.AnnAssign | ast.AugAssign, env: Env) -> None:
        name, value = _simple_assignment(node)
        if name in self.shared:
            env.pop(name, None)
            return
        if name and value is not None:
            env[name] = render(value, env)
            return
        if (isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name)
                and node.target.id not in self.shared):
            before = env.get(node.target.id)
            added = render(node.value, env)
            if before and isinstance(node.op, ast.Add) and (before.is_str or added.is_str):
                names = tuple(dict.fromkeys([*before.names, *added.names]))
                env[node.target.id] = Text(before.text + added.text, names, is_str=True)
                return
        for bound in _bound_names([node]):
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
        for name in _bound_names(parts):
            env.pop(name, None)

    def forget(self, node: ast.stmt, env: Env) -> None:
        """Drop variables this statement may change an unknown number of times."""
        for name in _bound_names(ast.iter_child_nodes(node)):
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
        name = exception_name(call.func if call else exc)
        looks_like_a_class = name.lstrip("_")[:1].isupper() or _builtin_exception(name) is not None
        if call is None and not looks_like_a_class:
            if not isinstance(exc, ast.Name | ast.Attribute | ast.Subscript):
                self.add(node, "raise", "Error", Text(VALUE), place, names_in(exc), env, builtin=True)
            return
        label = name if looks_like_a_class else "Error"
        if label in SIGNALS:
            return
        text = self.message(name, call, env)
        if not looks_like_a_class and (text is None or " " not in text.text):
            # Built by a helper such as `raise self.make_error("bad_id")`, so the real text is out of sight.
            text = Text(VALUE)
        if text is None and label in QUIET_WITHOUT_TEXT:
            return
        if label in QUIET_WITHOUT_TEXT and text is not None and not text.has_words:
            return
        builtin = _builtin_exception(name) is not None and name not in self.classes
        if text is None and builtin and place.dunder:
            return
        if self.caught_here(name, place):
            return
        shown = names_in(call) if call else []
        self.add(node, "raise", label, text, place, shown, env, builtin=builtin or label == "Error")

    def caught_here(self, name: str, place: _Place) -> bool:
        """True when a `try` in this same function swallows the error before anyone sees it."""
        raised = _builtin_exception(name)
        for handlers in reversed(place.handlers):
            for h in handlers:
                exact = not h.names or name in h.names or bool({"Exception", "BaseException"} & set(h.names))
                parents = [_builtin_exception(n) for n in h.names]
                if exact or (raised and any(p and issubclass(raised, p) for p in parents)):
                    return not h.surfaces
        return False

    def message(self, name: str, call: ast.Call | None, env: Env, depth: int = 0,
                attributes: Env | None = None) -> Text | None:
        """The text this exception will show, or None when it has none."""
        found = self.class_message(name, call, env, depth, attributes or {})
        if found is not None:
            return found if found.text else None
        return _argument_message(call, env, builtin=_builtin_exception(name) is not None) if call else None

    def class_message(self, name: str, call: ast.Call | None, env: Env, depth: int,
                      attributes: Env) -> Text | None:
        """Text set by the project's own exception class. None when the class doesn't set any.

        `attributes` holds what subclasses already set, because `self.text` in a parent means theirs.
        """
        info = self.find_class(name)
        if info is None or depth > 5:
            return None
        attributes = info.attributes | attributes
        inner = info.constants | attributes
        passed: ast.Call | None = None
        if info.init:
            inner.update(_bind(info.init, call, env))
            passed = _follow(info.init.body, inner)
        if info.shows:
            for node in info.shows.body:
                if isinstance(node, ast.Return) and node.value is not None:
                    return render(node.value, inner)
            return Text(VALUE)
        if passed:
            if not (passed.args or passed.keywords):
                return Text("", is_str=True)
            return self.message(info.parents[0], passed, inner, depth + 1, attributes)
        if not info.init:
            for parent in info.parents:
                above = self.class_message(parent, call, env, depth + 1, attributes)
                if above is not None:
                    return above
        if not (call and (call.args or call.keywords)) and self.has_unknown_parent(name):
            for attribute in TEXT_ATTRIBUTES:
                text = inner.get(f"self.{attribute}")
                if text and text.is_str and text.text:
                    return text
        return None

    def has_unknown_parent(self, name: str, depth: int = 0) -> bool:
        """True when the class comes from a library, whose error handler may show `detail` and the like.

        Python itself never shows such attributes.
        """
        info = self.find_class(name)
        if info is None or depth > 5:
            return _builtin_exception(name) is None
        return any(self.has_unknown_parent(p, depth + 1) for p in info.parents)

    def find_class(self, name: str) -> _Class | None:
        found = self.classes.get(name, [])
        here = [c for c in found if c.file == self.file]
        if len(here) == 1:
            return here[0]
        return found[0] if len(found) == 1 else None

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
    """Keep only what every branch that gets here agrees on."""
    if not outcomes:
        return
    first, rest = outcomes[0], outcomes[1:]
    agreed = {k: v for k, v in first.items() if all(o.get(k) == v for o in rest)}
    env.clear()
    env.update(agreed)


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


def _builtin_exception(name: str) -> type[BaseException] | None:
    found = getattr(builtins, name, None) if name else None
    return found if isinstance(found, type) and issubclass(found, BaseException) else None


def _argument_message(call: ast.Call, env: Env, *, builtin: bool) -> Text | None:
    """The message passed straight to the exception."""
    if not call.args and not call.keywords:
        return None
    texts = [render(a, env) for a in call.args if not isinstance(a, ast.Starred)]
    strings = [t for t in texts if t.is_str]
    if not builtin:
        # Some classes take a short code first and the sentence second, so prefer the sentence.
        strings.sort(key=lambda t: " " not in t.text.strip())
        by_name = {k.arg: render(k.value, env) for k in call.keywords if k.arg}
        strings += [by_name[k] for k in TEXT_KEYWORDS if k in by_name and by_name[k].is_str]
    chosen = strings[0] if strings else None
    status = None if builtin else _status(call, env)
    if status:
        rest = f": {chosen.text}" if chosen and chosen.text else ""
        return Text(f"{status}{rest}", chosen.names if chosen else (), is_str=True)
    if chosen is not None:
        return chosen if chosen.text else None
    return texts[0] if texts else Text(VALUE)


def _status(call: ast.Call, env: Env) -> int | None:
    """An HTTP error status, which API clients do see."""
    options = [k.value for k in call.keywords if k.arg in ("status_code", "status", "code")] + call.args[:1]
    for node in options:
        if re.fullmatch(r"[45]\d\d", text := render(node, env).text):
            return int(text)
        path = (dotted(node) or "").split(".")
        if m := re.fullmatch(r"HTTP_(\d{3})_\w+", path[-1]):
            return int(m[1])
        if path[-2:-1] == ["HTTPStatus"] and path[-1] in http.HTTPStatus.__members__:
            return int(http.HTTPStatus[path[-1]])
    return None


def _bind(init: ast.FunctionDef, call: ast.Call | None, env: Env) -> Env:
    """What each parameter of `__init__` holds for this call."""
    params = [a.arg for a in [*init.args.posonlyargs, *init.args.args]][1:]
    values: Env = {}
    defaults = init.args.defaults
    for name, default in zip(params[len(params) - len(defaults):], defaults, strict=False):
        values[name] = render(default, {})
    for arg, kw_default in zip(init.args.kwonlyargs, init.args.kw_defaults, strict=True):
        if kw_default is not None:
            values[arg.arg] = render(kw_default, {})
    if call:
        for name, value in zip(params, call.args, strict=False):
            if isinstance(value, ast.Starred):
                break
            values[name] = render(value, env)
        values.update({k.arg: render(k.value, env) for k in call.keywords if k.arg})
    return values


def _follow(body: list[ast.stmt], env: Env) -> ast.Call | None:
    """Run the simple assignments in `__init__` and return its `super().__init__(...)` call."""
    found: ast.Call | None = None
    for node in body:
        if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            text = render(node.value, env)
            for target in targets:
                path = dotted(target)
                if path:
                    env[path] = text
        elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
              and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "__init__"):
            call = node.value
            if not isinstance(node.value.func.value, ast.Call) and call.args:
                call = ast.Call(call.func, call.args[1:], call.keywords)  # Exception.__init__(self, text)
            found = found or call
        else:
            # Anything set inside an `if`, loop or `try` could be one of several things.
            for inner in ast.walk(node):
                if isinstance(inner, ast.Name | ast.Attribute) and isinstance(inner.ctx, ast.Store):
                    path = dotted(inner)
                    if path:
                        env[path] = Text(VALUE, (path,))
    return found
