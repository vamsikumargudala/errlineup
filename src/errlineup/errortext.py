"""Work out the text an exception shows, by following its class the way Python would."""

from __future__ import annotations

import ast
import builtins
import http
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import cast

from .conditions import exception_name
from .messages import (
    SUPER_TEXT,
    Env,
    Text,
    add,
    bound_names,
    common,
    dotted,
    either,
    join,
    render,
    simple_assignment,
    truth,
)
from .models import VALUE

TEXT_KEYWORDS = ("detail", "message", "msg", "reason", "description", "error", "title", "text")
TEXT_ATTRIBUTES = ("message", "detail", "default_detail", "default_message", "msg", "description")
NOT_ERRORS = {"object", "ABC", "Generic", "Protocol"}
"""Parents that say nothing about how an exception is shown."""
ONLY_LOOK = {"super", "type", "str", "repr", "format", "print", "id", "hash", "bool", "vars", "isinstance",
             "hasattr", "getattr", "__str__", "__repr__"}
"""Calls that can be given `self` without changing it."""
WRITES_INIT = {"dataclass", "define", "mutable", "frozen", "attrs", "s"}
"""Decorators from `dataclasses` and `attrs` that write an `__init__`."""
NOT_SIMPLE = re.compile(r"\b(?:init|kw_only|InitVar|KW_ONLY)\b")
UNSEEN_INIT = "an `__init__` that isn't in the code"
"""Stands in the order of a dataclass whose `__init__` is too complicated to work out."""
UNSEEN_STR = "    def __str__(self): return self"
HIDDEN = Text(VALUE)
MAX_CALLS = 50
"""Parents' `__init__` calls followed for one exception, so that hostile code can't keep us busy."""


@dataclass(frozen=True, eq=False)
class ErrorClass:
    """What matters about a class that might be an exception. The rest of its body is let go."""

    name: str
    file: str
    parents: tuple[str, ...]
    init_source: str
    shows_source: str
    """Its `__str__`. Few classes are ever raised, and text takes far less memory than a syntax tree."""
    attributes: Mapping[str, Text | None]
    """What it defines, stored as `self.name`. None for a method, property or anything else but a value."""
    properties: frozenset[str]
    """Attributes whose value a property decides, whatever `__init__` stores there."""
    changes: frozenset[str]
    """Attributes that its methods set. `__init__` doesn't count, because that one is followed."""
    constants: Env

    @cached_property
    def init(self) -> ast.FunctionDef:
        return _function(self.init_source)

    @cached_property
    def shows(self) -> ast.FunctionDef:
        return _function(self.shows_source)


Member = ErrorClass | type[BaseException] | str
"""Something an exception inherits from. A string is a library's class, which can't be seen into."""


@dataclass(frozen=True)
class Family:
    """A class and everything above it, in the order Python searches them."""

    order: tuple[Member, ...]

    def is_a(self, name: str) -> bool:
        """Would `except name` catch it, as far as can be seen?"""
        wanted = builtin_exception(name)
        return any(m is wanted if isinstance(m, type)
                   else (m if isinstance(m, str) else m.name).rsplit(".", 1)[-1] == name for m in self.order)


@dataclass(frozen=True)
class _Given:
    """The arguments of a call, already worked out."""

    args: tuple[Text, ...] = ()
    keywords: Mapping[str, Text] = field(default_factory=dict)
    more_args: bool = False
    """There may be others, because of a `*list` that can't be seen into."""
    more_keywords: bool = False


ANYTHING = _Given(more_args=True, more_keywords=True)


@dataclass
class _Error:
    """An exception while it's being made."""

    order: tuple[Member, ...]
    orders: Mapping[ErrorClass, Sequence[Member]]
    """The same for each class in it, for calls such as `Parent.__init__(self)`."""
    properties: frozenset[str]
    own: Env
    """Its attributes, stored as `self.name`."""
    given: _Given
    """What reaches the built-in or library class. Python keeps it in `self.args`."""
    handed_on: bool = False
    """The project's own code decided what that is."""
    calls: int = 0

    def hand_on(self, given: _Given) -> None:
        self.given, self.handed_on = given, True


class ErrorClasses:
    """Every class in the project. Ask about messages only after all files have been read."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._files: list[str] = []
        self._classes: dict[str, list[ErrorClass]] = {}
        self._imports: dict[str, dict[str, str]] = {}
        """For each file, what a name stands for. `E` may be `shop.errors.SoldOut`."""
        self._orders: dict[ErrorClass, list[Member]] = {}
        self._climbing: set[ErrorClass] = set()

    def add_file(self, file: str) -> None:
        self._files.append(file)
        self._imports[file] = {}

    def add_import(self, node: ast.Import | ast.ImportFrom, file: str) -> None:
        here = self._imports[file]
        for a in node.names:
            if isinstance(node, ast.Import):
                first = a.name.split(".")[0]
                here[a.asname or first] = a.name if a.asname else first
                continue
            module = [node.module] if node.module else []
            if node.level:
                folders = file.split("/")[:-1]
                keep = len(folders) + 1 - node.level
                module = (folders[:keep] if keep >= 0 else ["above the scanned folder"]) + module
            here[a.asname or a.name] = ".".join([*module, a.name])

    def add(self, node: ast.ClassDef, file: str, lines: Sequence[str], constants: Env) -> None:
        methods = {n.name: n for n in node.body if isinstance(n, ast.FunctionDef)}

        def source(name: str) -> str:
            m = methods.get(name)
            return "\n".join(lines[m.lineno - 1:m.end_lineno]) if m else ""

        init, shows = source("__init__"), source("__str__")
        methods.pop("__init__", None)
        parents = tuple(dotted(b.value if isinstance(b, ast.Subscript) else b) or "" for b in node.bases)
        fields: list[ast.AnnAssign] = []
        if not init and {_last_name(d) for d in node.decorator_list} & WRITES_INIT:
            fields = [n for n in node.body
                      if isinstance(n, ast.AnnAssign) and _last_name(n.annotation) != "ClassVar"]
            init = _written_init(node, fields)
            if not init:
                parents = (UNSEEN_INIT, *parents)
        seen: Env = dict(constants)
        attributes: dict[str, Text | None] = {}
        for statement in node.body:
            name, value = simple_assignment(statement)
            if name and value is not None and statement not in fields:
                attributes[f"self.{name}"] = seen[name] = render(value, seen)
            else:
                attributes.update({f"self.{n}": None for n in bound_names([statement])})
            if name == "__str__":
                shows = (source(value.id) if isinstance(value, ast.Name) else "") or UNSEEN_STR
        properties = frozenset(f"self.{n}" for n, m in methods.items() if any(
            _last_name(d) in ("property", "setter", "getter", "deleter") for d in m.decorator_list))
        changes = frozenset(
            dotted(n) or "" for m in methods.values() for n in ast.walk(m)
            if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load))
        self._classes.setdefault(node.name, []).append(
            ErrorClass(node.name, file, parents, init, shows, attributes, properties, changes, constants))

    def family(self, name: str, file: str) -> Family:
        return Family(tuple(self._order(name, file)))

    def find(self, name: str, file: str) -> tuple[str, bool]:
        """The name Python shows for this class, and whether it's a built-in one.

        They differ after `from errors import SoldOut as Problem`, or for `IOError`, which is `OSError`.
        """
        found = self._resolve(name, file) or name
        if isinstance(found, type):
            return found.__name__, True
        return (found if isinstance(found, str) else found.name).rsplit(".", 1)[-1], False

    def _order(self, name: str, file: str) -> list[Member]:
        found = self._resolve(name, file)
        if found is None:
            return []
        if isinstance(found, str):
            return [found, Exception, BaseException]  # if it isn't an exception, its place doesn't matter
        if isinstance(found, type):
            return [t for t in found.__mro__ if issubclass(t, BaseException)]
        if found not in self._orders:
            self._climbing.add(found)
            try:
                above = [self._order(p, found.file) for p in found.parents]
            finally:
                self._climbing.discard(found)
            self._orders[found] = [found, *_linear([*above, [a[0] for a in above if a]])]
        return self._orders[found]

    def _resolve(self, name: str, file: str) -> Member | None:
        """What a possibly dotted name in this file refers to. None if it can't matter."""
        for _ in range(MAX_CALLS):  # a class can be handed from module to module
            head, _, rest = name.partition(".")
            source = self._imports[file].get(head)
            if (here := self._defined(name.rsplit(".", 1)[-1], file)) and not (source and rest):
                return here
            if source is None:
                return self._unlisted(name, file)
            module, _, name = f"{source}.{rest}".rstrip(".").rpartition(".")
            where = self._modules.get(module)
            if where is None:
                return self._outside(module, name)
            if found := self._defined(name, where):
                return found
            if name not in self._imports[where]:
                return self._unlisted(name, where)
            file = where
        return name

    def _defined(self, name: str, file: str) -> ErrorClass | None:
        found = [c for c in self._classes.get(name, []) if c.file == file]
        return found[0] if len(found) == 1 and found[0] not in self._climbing else None

    def _unlisted(self, name: str, file: str) -> Member | None:
        """A name this file neither defines nor imports. It may come from `import *`."""
        last = name.rsplit(".", 1)[-1]
        builtin = builtin_exception(last)
        only = self._classes.get(last, [])
        if len(only) == 1 and only[0] not in self._climbing and not (
                builtin and name == last and "*" not in self._imports[file]):
            return only[0]
        return builtin or (None if last in NOT_ERRORS else name)

    def _outside(self, module: str, name: str) -> Member | None:
        """A class from a module that isn't among the scanned files."""
        if module.split(".")[0] in sys.stdlib_module_names:
            return builtin_exception(name) or (None if name in NOT_ERRORS else name)
        return f"{module}.{name}"

    @cached_property
    def _modules(self) -> dict[str, str]:
        """The file behind each module, by its path from the scanned folder and by its import name."""
        packages = {f.rpartition("/")[0] for f in self._files if f.rsplit("/", 1)[-1] == "__init__.py"}
        folder = self._root.resolve()
        above = [folder.name]  # the scanned folder may be a package itself, or be inside one
        while folder != folder.parent and (folder.parent / "__init__.py").is_file():
            folder = folder.parent
            above.insert(0, folder.name)
        found: dict[str, str] = {}
        for file in self._files:
            path = _module(file)
            outside = file.count("/")
            while outside and "/".join(path[:outside]) in packages:
                outside -= 1
            for start in range(1, outside + 1):  # folders such as `src` aren't part of the import name
                if path[start:] and path[start] not in sys.stdlib_module_names:
                    found.setdefault(".".join(path[start:]), file)
            found.setdefault(".".join([*above, *path]), file)
            found[".".join(path)] = file
        return found

    def message(self, name: str, call: ast.Call | None, env: Env, file: str) -> Text | None:
        """The text this exception will show, or None when it has none."""
        order = tuple(self._order(name, file))
        given = _arguments(call, env) if call else _Given()
        own: dict[str, Text | None] = {}
        properties: frozenset[str] = frozenset()
        for member in reversed(order):
            if isinstance(member, ErrorClass):
                own.update(member.attributes)
                properties = properties - member.attributes.keys() | member.properties
        error = _Error(order, self._orders, properties, {k: v for k, v in own.items() if v}, given)
        starts = _with_init(order)
        if isinstance(starts, ErrorClass) and OSError in order:
            error.given = _Given()  # with an `__init__` of its own, it only knows what is handed on
        _make(error, given, 0)
        text = _show(error, 0)
        if not (text and text.text) and isinstance(starts, ErrorClass) and not error.handed_on:
            # Python prints nothing, but whoever passed `message=` surely shows it somewhere.
            text = _by_keyword(given)
        return text if text and text.text else None


def _linear(lists: list[list[Member]]) -> list[Member]:
    """Merge the parents' orders by Python's rule (C3): no class comes before one that inherits from it."""
    merged: list[Member] = []
    queues = [x[::-1] for x in lists if x]
    behind = Counter(m for q in queues for m in q[:-1])
    while queues:
        first = next((q[-1] for q in queues if not behind[q[-1]]), queues[0][-1])
        merged.append(first)
        for q in queues:
            if q[-1] == first:
                q.pop()
                if q:
                    behind[q[-1]] -= 1
        queues = [q for q in queues if q]
    return merged


def _last_name(node: ast.expr) -> str:
    """`dataclass` for `@dataclasses.dataclass(frozen=True)`, or `ClassVar` for `ClassVar[int]`."""
    if isinstance(node, ast.Call):
        node = node.func
    return exception_name(node.value if isinstance(node, ast.Subscript) else node)


def _written_init(node: ast.ClassDef, fields: Sequence[ast.AnnAssign]) -> str:
    """The `__init__` that `@dataclass` writes: it stores its fields. Empty when there is more to it."""
    text = " ".join(ast.unparse(n) for n in [*node.decorator_list, *fields])
    alone = all(builtin_exception(exception_name(b)) for b in node.bases)
    if "dataclass" not in text or NOT_SIMPLE.search(text) or not alone:
        return ""
    names = [ast.unparse(f.target) for f in fields]
    params = [f"{n}={ast.unparse(f.value)}" if f.value else n for n, f in zip(names, fields, strict=True)]
    stored = "; ".join(f"self.{n} = {n}" for n in names) or "pass"
    return f"    def __init__(self, {', '.join(params)}): {stored}"


def _function(source: str) -> ast.FunctionDef:
    """Parse a method again, with the indentation it had in its class."""
    return cast(ast.FunctionDef, cast(ast.ClassDef, ast.parse(f"class _:\n{source}").body[0]).body[0])


def _module(file: str) -> list[str]:
    path = file.removesuffix(".py").split("/")
    return path[:-1] if path[-1] == "__init__" else path


def builtin_exception(name: str) -> type[BaseException] | None:
    found = getattr(builtins, name, None) if name else None
    return found if isinstance(found, type) and issubclass(found, BaseException) else None


# Making it


def _with_init(order: Sequence[Member]) -> Member | None:
    """Whose `__init__` runs. Built-in exceptions and library classes always have one."""
    return next((m for m in order if not isinstance(m, ErrorClass) or m.init_source), None)


def _make(error: _Error, given: _Given, at: int) -> None:
    """Run the first `__init__` from this class up. Without one, the arguments reach the built-in class."""
    error.calls += 1
    if error.calls > MAX_CALLS:
        error.given = ANYTHING
        return
    for i, member in enumerate(error.order[at:], at):
        if not isinstance(member, ErrorClass):
            if at:
                error.hand_on(given)
            return
        if member.init_source:
            method = _Method(error, i, member.constants | error.own)
            method.bind(member.init, given, member.constants)
            method.follow(member.init)
            return


def _arguments(call: ast.Call, env: Env, rest: _Given = ANYTHING,
               stars: tuple[str, str] = ("", "")) -> _Given:
    """Work out a call's arguments. `rest` holds what `*args` and `**kwargs` stand for here."""
    args: list[Text] = []
    keywords: dict[str, Text] = {}
    more_args = more_keywords = False
    for a in call.args:
        if not isinstance(a, ast.Starred):
            args.append(render(a, env))
        elif isinstance(a.value, ast.Name) and a.value.id == stars[0] and not rest.more_args:
            args += rest.args
        else:
            more_args = True
            break  # the position of anything after it is unknown
    for k in call.keywords:
        if k.arg:
            keywords[k.arg] = render(k.value, env)
        elif isinstance(k.value, ast.Name) and k.value.id == stars[1]:
            keywords |= rest.keywords
            more_keywords |= rest.more_keywords
        else:
            more_keywords = True
    return _Given(tuple(args), keywords, more_args, more_keywords)


@dataclass(frozen=True)
class _State:
    """What is known at some point in a method."""

    env: Env
    given: _Given
    handed_on: bool


class _Method:
    """Follows one method as far as that's possible without running it.

    A variable or attribute that isn't in `env` can't be known.
    """

    def __init__(self, error: _Error, place: int, env: Env) -> None:
        self.error = error
        self.place = place
        self.env = env
        self.rest = ANYTHING
        self.stars = ("", "")
        self.ends: list[tuple[Text | None, _State]] = []

    def follow(self, method: ast.FunctionDef) -> Text | None:
        """The text it returns. Afterwards, `error` holds what is certain whichever way it went."""
        if self.steps(method.body) or not self.ends:
            self.ends.append((None, self.state()))
        self.become([state for _, state in self.ends])
        self.error.own = self.attributes()
        return _one_of([text for text, _ in self.ends])

    def state(self) -> _State:
        return _State(dict(self.env), self.error.given, self.error.handed_on)

    def become(self, states: Sequence[_State]) -> None:
        """Go on knowing only what holds in all of these."""
        if states:
            self.env = common([s.env for s in states])
            self.error.given = _same([s.given for s in states])
            self.error.handed_on = any(s.handed_on for s in states)

    def attributes(self) -> Env:
        return {k: v for k, v in self.env.items() if k.startswith("self.")}

    def bind(self, init: ast.FunctionDef, given: _Given, constants: Env) -> None:
        """Give each parameter of `__init__` its value for this call."""
        a = init.args
        names = [p.arg for p in [*a.posonlyargs, *a.args]][1:]
        defaults: dict[str, ast.expr | None] = dict.fromkeys(names)
        defaults.update(zip(reversed(names), reversed(a.defaults), strict=False))
        defaults.update(zip((p.arg for p in a.kwonlyargs), a.kw_defaults, strict=True))
        by_place = dict(zip(names, given.args, strict=False))
        self.stars = (a.vararg.arg if a.vararg else "", a.kwarg.arg if a.kwarg else "")
        for name in (*defaults, *self.stars):
            self.env.pop(name, None)
        for name, default in defaults.items():
            uncertain = given.more_keywords or (given.more_args and name in names)
            if name in by_place or name in given.keywords:
                self.env[name] = by_place.get(name) or given.keywords[name]
            elif default and not uncertain:
                self.env[name] = render(default, constants)
        extra = {k: v for k, v in given.keywords.items() if k not in defaults}
        self.rest = _Given(given.args[len(names):], extra, given.more_args, given.more_keywords)

    def steps(self, body: Sequence[ast.stmt]) -> bool:
        """Follow these statements. False when the method never gets past them."""
        for node in body:
            match node:
                case ast.Return(value=value):
                    if value:
                        self.do(value)
                    self.ends.append((render(value, self.env) if value else None, self.state()))
                    return False
                case ast.Raise():
                    return False
                case ast.If(test=test, body=then, orelse=other):
                    self.do(test)
                    if not self.branch(truth(test, self.env), then, other):
                        return False
                case ast.Assign(targets=targets, value=value):
                    self.do(value)
                    for target in targets:
                        self.assign(target, value)
                case ast.AnnAssign(target=target, value=ast.expr() as value):
                    self.do(value)
                    self.assign(target, value)
                case ast.AugAssign(target=target, op=op, value=value):
                    self.do(value)
                    longer = add(self.env.get(dotted(target) or ""), render(value, self.env))
                    self.put(target, longer if isinstance(op, ast.Add) else None)
                case ast.Expr(value=value):
                    self.do(value)
                case ast.AnnAssign() | ast.Pass() | ast.FunctionDef() | ast.Import() | ast.ImportFrom():
                    pass
                case _:
                    self.skip(node)
        return True

    def branch(self, holds: bool | None, then: Sequence[ast.stmt], other: Sequence[ast.stmt]) -> bool:
        if holds is not None:
            return self.steps(then if holds else other)
        start = self.state()
        ways = []
        for body in (then, other):
            self.become([start])
            if self.steps(body):
                ways.append(self.state())
        self.become(ways)
        return bool(ways)

    def skip(self, node: ast.stmt) -> None:
        """A loop, `try` or `with`. Whatever it changes is no longer known."""
        self.do(node)
        for inner in ast.walk(node):
            if isinstance(inner, ast.Name | ast.Attribute) and not isinstance(inner.ctx, ast.Load):
                self.put(inner, None)
        if any(isinstance(inner, ast.Return) for inner in ast.walk(node)):
            self.ends.append((HIDDEN, self.state()))

    def do(self, node: ast.AST) -> None:
        """Follow a call of a parent's `__init__`, and forget what other calls or a `:=` inside may change."""
        for inner in ast.walk(node):
            if isinstance(inner, ast.NamedExpr):
                self.put(inner.target, None)
            elif not isinstance(inner, ast.Call):
                continue
            elif _is_init(inner):
                if inner is not node:  # it may or may not happen
                    self.error.hand_on(ANYTHING)
                    self.lose(self.attributes())
            elif _last_name(inner) not in ONLY_LOOK and any(map(_is_self, _inputs(inner))):
                self.lose(self.attributes())
            elif (dotted(inner.func) or "").startswith("self."):
                self.lose(n for m in self.error.order if isinstance(m, ErrorClass) for n in m.changes)
        if isinstance(node, ast.Call) and _is_init(node):
            self.parent(node)

    def lose(self, names: Iterable[str]) -> None:
        for name in list(names):
            self.env.pop(name, None)

    def assign(self, target: ast.expr, value: ast.expr) -> None:
        if dotted(target) == "self.args":
            self.error.hand_on(self.items(value))
        elif not isinstance(target, ast.Tuple | ast.List):
            self.put(target, render(value, self.env))
        elif isinstance(value, ast.Tuple | ast.List) and len(value.elts) == len(target.elts):
            texts = [render(v, self.env) for v in value.elts]
            for one, text in zip(target.elts, texts, strict=True):
                self.put(one, text)
        else:
            for one in target.elts:
                self.put(one, None)

    def items(self, value: ast.expr) -> _Given:
        """What `self.args` becomes when it's set to this."""
        if isinstance(value, ast.Tuple | ast.List):
            return self.arguments(ast.Call(value, value.elts, []))
        if isinstance(value, ast.Name) and value.id == self.stars[0]:
            return _Given(self.rest.args, {}, self.rest.more_args)
        return ANYTHING

    def put(self, target: ast.expr, text: Text | None) -> None:
        """Store a value. None means it can't be known."""
        if isinstance(target, ast.Starred):
            target, text = target.value, None
        path = dotted(target)
        if path == "self.args":
            self.error.hand_on(ANYTHING)
        elif path and text and path not in self.error.properties:
            self.env[path] = text
        elif path:
            self.env.pop(path, None)

    def parent(self, call: ast.Call) -> None:
        """Follow `super().__init__(...)` or `Parent.__init__(self, ...)`."""
        owner = call.func.value if isinstance(call.func, ast.Attribute) else call.func
        order, at = self.error.order, self.place + 1
        if isinstance(owner, ast.Call):  # super()
            target = order[at] if at < len(order) else None
        elif not (call.args and _is_self(call.args[0])):
            return  # another object's
        else:
            call = ast.Call(call.func, call.args[1:], call.keywords)
            name = exception_name(owner)
            named = next((m for m in order if isinstance(m, ErrorClass) and m.name == name), None)
            stranger = next((m for m in order if isinstance(m, str) and m.rsplit(".", 1)[-1] == name), name)
            target = _with_init(self.error.orders[named]) if named else builtin_exception(name) or stranger
        if target is None or target in NOT_ERRORS:
            return  # it ends at `object`, which does nothing
        if isinstance(target, str) and self.error.handed_on:
            return  # a library's mixin, called after the parent that matters
        given = self.arguments(call)
        if target in order[at:]:
            self.error.own = self.attributes()
            _make(self.error, given, order.index(target, at))
            self.lose(self.attributes())
            self.env.update(self.error.own)
        else:
            self.error.hand_on(given)

    def arguments(self, call: ast.Call) -> _Given:
        return _arguments(call, self.env, self.rest, self.stars)


def _is_init(call: ast.Call) -> bool:
    return isinstance(call.func, ast.Attribute) and call.func.attr == "__init__"


def _is_self(node: ast.expr) -> bool:
    return isinstance(node, ast.Name) and node.id == "self"


def _inputs(call: ast.Call) -> list[ast.expr]:
    return [*call.args, *(k.value for k in call.keywords)]


def _same(givens: Sequence[_Given]) -> _Given:
    """The arguments that are certain when any one of these could be the case."""
    first = givens[0]
    if all(g == first for g in givens):
        return first
    if any(g.more_args or len(g.args) != len(first.args) for g in givens):
        return ANYTHING
    args = tuple(_one_of(texts) or HIDDEN for texts in zip(*(g.args for g in givens), strict=True))
    return _Given(args, more_keywords=True)


def _one_of(texts: Sequence[Text | None]) -> Text | None:
    """What these have in common, or None when that's nothing."""
    result = texts[0]
    for text in texts[1:]:
        result = either(result, text) if result and text else None
    return result


# Showing it


def _show(error: _Error, at: int) -> Text | None:
    """What `str()` gives: the first `__str__` from this class up, or else the built-in one."""
    for i, member in enumerate(error.order[at:], at):
        if member == UNSEEN_INIT:
            continue
        if isinstance(member, str):
            break
        if isinstance(member, type):
            if "__str__" in vars(member):
                return _python_text(member, error.given)
        elif member.shows_source:
            env = member.constants | error.own
            env[SUPER_TEXT] = _show(error, i + 1) or Text("", is_str=True)
            if not error.given.more_args:
                env.update({f"self.args[{n}]": text for n, text in enumerate(error.given.args)})
                env["self.args"] = _all_of(error.given.args)
            return _Method(error, i, env).follow(member.shows) or HIDDEN
    return _library_text(error.given, error.own)


def _python_text(kind: type[BaseException], given: _Given) -> Text | None:
    """What a built-in exception shows. With several arguments that's all of them, brackets included."""
    args = given.args
    if given.more_args:
        return HIDDEN
    if len(args) < 2:
        return args[0] if args else None
    if issubclass(kind, OSError) and len(args) <= 5:
        parts = [Text("[Errno "), args[0], Text("] "), args[1]]
        for before, path in ((": ", args[2:3]), (" -> ", args[4:5])):
            if path and (path[0].known or path[0].is_str):
                parts += [Text(before), _quoted(path[0])] if path[0].text != "None" else []
            elif path:
                parts.append(Text(f" {VALUE}", path[0].names))  # nothing is added for None
        return join(parts)
    if issubclass(kind, UnicodeError) and len(args) == 5:
        return join([Text(f"{VALUE}: "), args[4]])
    if issubclass(kind, SyntaxError | BaseExceptionGroup):
        return join([args[0], Text(f" {VALUE}")])  # a place or a count
    return _all_of(args)


def _all_of(args: Sequence[Text]) -> Text:
    """How Python prints `self.args`."""
    inside = [part for text in args for part in (Text(", "), _quoted(text))][1:]
    return join([Text("("), *inside, Text(",)" if len(args) == 1 else ")")])


def _quoted(text: Text) -> Text:
    return Text(repr(text.text), text.names, is_str=True) if text.is_str else text


def _library_text(given: _Given, own: Env) -> Text | None:
    """A library's class may do anything with its arguments. A good guess is the status and first sentence."""
    if given == _Given():
        shown = [own[k] for k in (f"self.{a}" for a in TEXT_ATTRIBUTES) if k in own]
        return next((t for t in shown if t.is_str and t.text), HIDDEN)  # it may have a text of its own
    # Some classes take a short code first and the sentence second.
    sentences = sorted((t for t in given.args if t.is_str), key=lambda t: " " not in t.text.strip())
    first = sentences[0] if sentences else _by_keyword(given)
    if status := _status(given):
        rest = f": {first.text}" if first and first.text else ""
        return Text(f"{status}{rest}", first.names if first else (), is_str=True)
    return first or (given.args[0] if given.args else HIDDEN)


def _by_keyword(given: _Given) -> Text | None:
    found = (given.keywords.get(k) for k in TEXT_KEYWORDS)
    return next((t for t in found if t and t.is_str), None)


def _status(given: _Given) -> int | None:
    """An HTTP error status, which API clients do see."""
    named = [given.keywords[k] for k in ("status_code", "status", "code") if k in given.keywords]
    for value in [*named, *given.args[:1]]:
        if re.fullmatch(r"[45]\d\d", value.text):
            return int(value.text)
        path = value.names[0].split(".") if value.text == VALUE and len(value.names) == 1 else [""]
        if m := re.fullmatch(r"HTTP_(\d{3})_\w+", path[-1]):
            return int(m[1])
        if path[-2:-1] == ["HTTPStatus"] and path[-1] in http.HTTPStatus.__members__:
            return int(http.HTTPStatus[path[-1]])
    return None
