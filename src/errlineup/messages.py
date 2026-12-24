"""Work out the text of an error message from the expression that builds it."""

from __future__ import annotations

import ast
import re
import string
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import takewhile

from .models import VALUE


@dataclass(frozen=True)
class Text:
    """A message, or part of one. Run-time values appear as ``<value>``."""

    text: str
    names: tuple[str, ...] = ()
    """The variables behind the ``<value>`` parts."""
    is_str: bool = False
    """Known to be a string, so ``+`` means joining rather than adding numbers."""

    @property
    def known(self) -> bool:
        return VALUE not in self.text

    @property
    def has_words(self) -> bool:
        return any(c.isalpha() for c in self.text.replace(VALUE, ""))


Env = dict[str, Text]
SUPER_TEXT = "super().__str__()"
"""The name under which an `Env` holds what a parent's `__str__` gives."""

_TRANSLATE = {"_", "_l", "N_", "gettext", "gettext_lazy", "lazy_gettext", "ugettext", "dedent", "cleandoc"}
_TRIMS = {"strip", "lstrip", "rstrip"}
_CASES = {"lower", "upper", "title", "capitalize"}
_PERCENT = re.compile(
    r"%(?:\((?P<name>[^)]*)\))?(?P<shape>[#0\- +]*(?:\*|\d+)?(?:\.(?:\*|\d+))?)[hlL]?"
    r"(?P<kind>[diouxXeEfFgGcrsa%])"
)


def render(node: ast.expr, env: Mapping[str, Text]) -> Text:
    """Turn an expression into the text a reader would see."""
    match node:
        case ast.Constant(value=str() as text):
            return Text(text, is_str=True)
        case ast.Constant(value=int() | float() | None as value):
            try:
                return Text(str(value))
            except ValueError:
                return Text(VALUE)  # Python refuses to print integers beyond a few thousand digits
        case ast.Name() | ast.Attribute():
            return env.get(dotted(node) or "", _hole(node))
        case ast.Subscript(value=ast.Attribute() as value, slice=ast.Constant(value=int() as index)):
            return env.get(f"{dotted(value)}[{index}]", _hole(node))
        case ast.JoinedStr(values=values):
            return join([_formatted(v, env) for v in values])
        case ast.BinOp(left=left, op=ast.Add(), right=right):
            return add(render(left, env), render(right, env)) or _hole(node)
        case ast.BinOp(left=left, op=ast.Mod(), right=right):
            template = render(left, env)
            return percent(template, right, env) if template.is_str else _hole(node)
        case ast.NamedExpr(value=value):
            return render(value, env)
        case ast.BoolOp(op=ast.Or(), values=values):
            for value in values:
                holds = truth(value, env)
                if holds is not False:
                    return render(value, env) if holds else _hole(node)
        case ast.Call():
            return _call(node, env)
    return _hole(node)


def percent(template: Text, args: ast.expr | list[ast.expr], env: Mapping[str, Text]) -> Text:
    """Apply ``%`` formatting. Log calls pass their arguments as a list."""
    named: dict[str, Text] = {}
    spread: list[Text] = []
    if isinstance(args, ast.Tuple):
        args = args.elts
    elif isinstance(args, ast.Dict):
        named = {k.value: render(v, env) for k, v in zip(args.keys, args.values, strict=True)
                 if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        args = [args]
    elif not isinstance(args, list):
        spread = [env[k] for i in range(len(env)) if (k := f"{dotted(args)}[{i}]") in env]  # `% self.args`
        args = [args]
    queue = spread or _in_place(args, env)
    names = [n for a in args for n in names_in(a)]

    def fill(m: re.Match[str]) -> str:
        if m["kind"] == "%":
            return "%"
        value = named.get(m["name"]) if m["name"] is not None else queue.pop(0) if queue else None
        if m["shape"] or m["kind"] not in "sdr":
            return VALUE  # rounding and padding would change the text
        if m["kind"] == "r" and value is not None and value.is_str:
            return repr(value.text) if value.known else VALUE
        return _inline(value)

    return Text(_PERCENT.sub(fill, template.text), _unique([*template.names, *names]), is_str=True)


def names_in(node: ast.AST) -> list[str]:
    """Variables an expression reads, as dotted paths. ``len(self.items)`` gives ``self.items``."""
    if isinstance(node, ast.Call):
        found = names_in(node.func.value) if isinstance(node.func, ast.Attribute) else []
        for arg in [*node.args, *(k.value for k in node.keywords)]:
            found += names_in(arg)
        return found
    if isinstance(node, ast.Name | ast.Attribute):
        path = dotted(node)
        if path:
            return [path]
    if isinstance(node, ast.Lambda | ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp):
        own = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        return [n.id for n in ast.walk(node) if isinstance(n, ast.Name) and n.id not in own]
    return [name for child in ast.iter_child_nodes(node) for name in names_in(child)]


def dotted(node: ast.AST) -> str | None:
    """``self.config.port`` as text, or None if the base isn't a plain name."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([node.id, *reversed(parts)])


def tidy(text: str, limit: int = 400) -> str:
    """One line, single spaces, never long enough to flood a prompt, and safe to print.

    Control and direction characters are replaced, because scanned code must not be able to drive a terminal.
    """
    text = "".join(c if c.isprintable() else "\N{REPLACEMENT CHARACTER}" for c in " ".join(text.split()))
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _hole(node: ast.AST) -> Text:
    return Text(VALUE, _unique(names_in(node)))


def simple_assignment(node: ast.stmt) -> tuple[str | None, ast.expr | None]:
    """The name and value of a plain ``name = value``."""
    match node:
        case ast.Assign(targets=[ast.Name(id=name)], value=value):
            return name, value
        case ast.AnnAssign(target=ast.Name(id=name), value=value):
            return name, value
    return None, None


def add(left: Text | None, right: Text) -> Text | None:
    """``left + right``, or None unless it's certain to be text."""
    return join([left, right]) if left and (left.is_str or right.is_str) else None


def bound_names(nodes: Iterable[ast.AST]) -> Iterator[str]:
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
        yield from bound_names(ast.iter_child_nodes(node))


def truth(test: ast.expr, env: Mapping[str, Text]) -> bool | None:
    """Whether a condition holds, or None when that depends on run-time values."""
    match test:
        case ast.UnaryOp(op=ast.Not(), operand=inner):
            holds = truth(inner, env)
            return None if holds is None else not holds
        case ast.BoolOp(op=op, values=values):
            decides = isinstance(op, ast.Or)
            answers = [truth(v, env) for v in values]
            return decides if decides in answers else None if None in answers else not decides
        case ast.Compare(left, [ast.Is() | ast.IsNot() as op], [ast.Constant(value=None)]):
            text = render(left, env)
            if not (text.known or text.is_str):
                return None
            return (text.text == "None" and not text.is_str) == isinstance(op, ast.Is)
    text = render(test, env)
    if text.known:
        return text.text not in (("", "()") if text.is_str else ("None", "False", "0", "0.0"))
    return True if text.is_str and text.text.replace(VALUE, "") else None


def common(envs: Sequence[Env]) -> Env:
    """What is certain about each variable when any one of these could be the case."""
    shared = envs[0]
    for other in envs[1:]:
        both = {k: either(v, other[k]) for k, v in shared.items() if k in other}
        shared = {k: v for k, v in both.items() if v}
    return dict(shared)


def either(a: Text, b: Text) -> Text | None:
    """A text that may have something added to it. None when the two differ in any other way."""
    names = _unique([*a.names, *b.names])
    if (a.text, a.is_str) == (b.text, b.is_str):
        return Text(a.text, names, a.is_str)
    short, long = sorted((t.text.removesuffix(f" {VALUE}") for t in (a, b)), key=len)
    cuts_a_word = (short[-1:] + long[len(short):][:1]).isalnum()
    if a.is_str and b.is_str and short and long.startswith(short) and not cuts_a_word:
        return Text(f"{short} {VALUE}", names, is_str=True)
    return None


def join(parts: Iterable[Text]) -> Text:
    parts = list(parts)
    return Text("".join(p.text for p in parts), _unique(n for p in parts for n in p.names), is_str=True)


def _inline(text: Text | None) -> str:
    return text.text if text is not None and (text.known or text.is_str) else VALUE


def _formatted(part: ast.expr, env: Mapping[str, Text]) -> Text:
    if not isinstance(part, ast.FormattedValue):
        return render(part, env)
    inner = render(part.value, env)
    if (inner.known or inner.is_str) and part.conversion in (-1, ord("s")) and part.format_spec is None:
        return inner
    return Text(VALUE, _unique([*names_in(part.value), *inner.names]))


def _call(node: ast.Call, env: Mapping[str, Text]) -> Text:
    func, args = node.func, node.args
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    if name in _TRANSLATE and args:
        return render(args[0], env)
    if name == "ngettext" and len(args) > 1:
        return render(args[1], env)
    if name in ("str", "repr") and isinstance(func, ast.Name) and len(args) == 1:
        inner = render(args[0], env)
        keep = name == "str" and (inner.known or inner.is_str)
        return Text(inner.text if keep else VALUE, inner.names or _unique(names_in(args[0])), is_str=True)
    if isinstance(func, ast.Attribute):
        if name == "__str__" and isinstance(func.value, ast.Call):
            return env.get(SUPER_TEXT, _hole(node))
        base = render(func.value, env)
        if base.is_str:
            if name in _TRIMS | _CASES:
                return _edited(base, name, node, env)
            if name in ("format", "format_map"):
                return _format(base, node, env)
            if name == "join" and len(args) == 1 and isinstance(args[0], ast.List | ast.Tuple):
                pieces = [render(e, env) for e in args[0].elts]
                return Text(base.text.join(_inline(p) for p in pieces),
                            _unique(n for p in pieces for n in p.names), is_str=True)
            return Text(VALUE, _unique(names_in(node)), is_str=True)
    return _hole(node)


def _edited(base: Text, method: str, node: ast.Call, env: Mapping[str, Text]) -> Text:
    """Apply a string method such as `.upper()` where the result is certain."""
    args = [render(a, env) for a in node.args]
    if base.known and all(a.known and a.is_str for a in args):
        return Text(getattr(base.text, method)(*(a.text for a in args)), is_str=True)
    if method in _TRIMS and not args:
        return Text(getattr(base.text, method)(), base.names, is_str=True)
    return Text(VALUE, _unique([*base.names, *names_in(node)]), is_str=True)


def _in_place(args: Iterable[ast.expr], env: Mapping[str, Text]) -> list[Text]:
    """The arguments whose position is certain. After a ``*list`` nobody knows."""
    return [render(a, env) for a in takewhile(lambda a: not isinstance(a, ast.Starred), args)]


def _format(template: Text, node: ast.Call, env: Mapping[str, Text]) -> Text:
    positional = _in_place(node.args, env)
    named = {k.arg: render(k.value, env) for k in node.keywords if k.arg}
    out: list[str] = []
    auto = 0
    try:
        for literal, field, spec, conversion in string.Formatter().parse(template.text):
            out.append(literal)
            if field is None:
                continue
            key = field
            if key == "":
                key, auto = str(auto), auto + 1
            value = positional[int(key)] if key.isdigit() and int(key) < len(positional) else named.get(key)
            out.append(VALUE if spec or conversion else _inline(value))
    except ValueError:
        out = [template.text]
    names = [n for t in [*positional, *named.values()] for n in t.names]
    return Text("".join(out), _unique([*template.names, *names]), is_str=True)


def _unique(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(names))
