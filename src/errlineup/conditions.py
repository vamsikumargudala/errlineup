"""Describe conditions in words a reader can follow, and find what they leave unsaid."""

from __future__ import annotations

import ast
import itertools
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from .messages import dotted, names_in

_OPPOSITE: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE, ast.GtE: ast.Lt,
    ast.Gt: ast.LtE, ast.LtE: ast.Gt,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}

_SECRET_WORDS = {
    "password", "passwd", "passphrase", "pwd", "secret", "token", "credential", "credentials", "auth",
    "authorization", "cookie", "session", "otp", "pin", "cvv", "cvc", "ssn", "signature", "hmac", "digest",
    "apikey", "jwt", "nonce", "salt",
}
_SECRET_PAIRS = {("api", "key"), ("private", "key"), ("secret", "key"), ("access", "key"), ("card", "number")}


@dataclass(frozen=True)
class Condition:
    """Something that was true when the error happened.

    The wording is worked out only when an error needs it. Most conditions in a project lead to no error.
    """

    say: Callable[[], str]
    compare: Callable[[], list[str]] = list
    weak: bool = False
    """An earlier exit or a loop. Used only when nothing nearer explains the error."""
    loop: bool = False
    """Being inside a loop. The last thing to mention."""

    @cached_property
    def text(self) -> str:
        return self.say()

    @cached_property
    def tested(self) -> tuple[str, ...]:
        """Values it compares whose content the text doesn't reveal."""
        return tuple(dict.fromkeys(self.compare()))


def describe(test: ast.expr, holds: bool, *, weak: bool = False) -> Condition:
    """The condition as it stands when `test` is true (or false, when `holds` is False)."""
    return Condition(lambda: code(_settle(test, holds)), lambda: unknown_values(test, holds), weak)


def code(node: ast.AST, limit: int = 120) -> str:
    """Source text in backticks, on one line."""
    try:
        text = " ".join(ast.unparse(node).split())
    except ValueError:
        return "`…`"  # it contains an integer too large for Python to print
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return f"`{text}`"


def _settle(test: ast.expr, holds: bool) -> ast.expr:
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return _settle(test.operand, not holds)
    if holds:
        return test
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        return ast.Compare(test.left, [_OPPOSITE[type(test.ops[0])]()], test.comparators)
    return ast.UnaryOp(ast.Not(), test)


def unknown_values(test: ast.expr, holds: bool) -> list[str]:
    """Variables whose value matters here but can't be read off the condition.

    ``port > 65535`` leaves the port unknown. ``mode == "w"``, ``mode in ("r", "w")``
    and ``user is None`` leave little or nothing unknown.
    Plain truthiness is ignored on purpose, because ``if self.closed`` has nothing more to tell.
    """
    match test:
        case ast.UnaryOp(op=ast.Not(), operand=operand):
            return unknown_values(operand, not holds)
        case ast.BoolOp(values=values):
            return [name for v in values for name in unknown_values(v, holds)]
        case ast.Call(func=ast.Name(id="isinstance" | "issubclass"), args=[subject, _]):
            return [] if holds else _variables(subject)
        case ast.Compare(left=left, ops=[op], comparators=[right]):
            kind = type(op) if holds else _OPPOSITE[type(op)]
            listed = isinstance(right, ast.List | ast.Tuple | ast.Set)
            if kind is ast.NotIn or (kind is ast.In and not listed):
                return _variables(left)
            if kind in (ast.Lt, ast.LtE, ast.Gt, ast.GtE):
                return _variables(left) + _variables(right)
            if kind is ast.NotEq and not _is_flag(left) and not _is_flag(right):
                return _variables(left) + _variables(right)
        case ast.Compare(left=left, comparators=others):
            return [name for side in [left, *others] for name in _variables(side)]
    return []


def _is_flag(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and (node.value is None or isinstance(node.value, bool))


def _variables(node: ast.expr) -> list[str]:
    """Variables only. ALL_CAPS names are constants, which the reader can look up."""
    return [n for n in names_in(node) if n not in ("self", "cls") and not n.rsplit(".", 1)[-1].isupper()]


def is_sensitive(name: str) -> bool:
    """True when showing this value in a message could leak a secret."""
    words = [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name)]
    return any(w in _SECRET_WORDS or w.rstrip("s") in _SECRET_WORDS for w in words) or any(
        pair in _SECRET_PAIRS for pair in itertools.pairwise(words)
    )


def exception_name(node: ast.expr) -> str:
    """The last part of a dotted exception name, or an empty string."""
    return (dotted(node) or "").rsplit(".", 1)[-1]
