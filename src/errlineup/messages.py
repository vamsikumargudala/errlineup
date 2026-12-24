"""Work out the text of an error message from the expression that builds it."""

from __future__ import annotations

import ast
import re
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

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
        case ast.JoinedStr(values=values):
            return _join([_formatted(v, env) for v in values])
        case ast.BinOp(left=left, op=ast.Add(), right=right):
            a, b = render(left, env), render(right, env)
            return _join([a, b]) if a.is_str or b.is_str else _hole(node)
        case ast.BinOp(left=left, op=ast.Mod(), right=right):
            template = render(left, env)
            return percent(template, right, env) if template.is_str else _hole(node)
        case ast.NamedExpr(value=value):
            return render(value, env)
        case ast.BoolOp(op=ast.Or(), values=values):
            for choice in (render(v, env) for v in values):
                if choice.text not in ("None", "", "0", "False"):
                    return choice if choice.known else _hole(node)
        case ast.Call():
            return _call(node, env)
    return _hole(node)


def percent(template: Text, args: ast.expr | list[ast.expr], env: Mapping[str, Text]) -> Text:
    """Apply ``%`` formatting. Log calls pass their arguments as a list."""
    named: dict[str, Text] = {}
    if isinstance(args, ast.Tuple):
        args = args.elts
    elif isinstance(args, ast.Dict):
        named = {k.value: render(v, env) for k, v in zip(args.keys, args.values, strict=True)
                 if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        args = [args]
    elif not isinstance(args, list):
        args = [args]
    queue = [render(a, env) for a in args]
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


def _join(parts: Iterable[Text]) -> Text:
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


def _format(template: Text, node: ast.Call, env: Mapping[str, Text]) -> Text:
    positional = [render(a, env) for a in node.args]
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
