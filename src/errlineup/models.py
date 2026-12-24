"""The core model: one place in the code that raises or logs an error."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from functools import cached_property
from typing import Any, Literal

VALUE = "<value>"
"""Stands for anything only known at run time. A reader never sees the variable's name, so neither do we."""

Kind = Literal["raise", "assert", "log"]


@dataclass(frozen=True)
class Site:
    """One place that raises or logs an error."""

    file: str
    line: int
    function: str
    """Qualified name such as ``Server.bind``. Empty at module level."""
    kind: Kind
    label: str
    """Exception type for raises, level for log calls."""
    message: str | None
    """The text with ``<value>`` for run-time parts. None when there is no message at all."""
    conditions: tuple[str, ...] = ()
    """What had to be true to get here, outermost first."""
    trigger: str = ""
    """The nearest condition. Two sites with the same trigger fail for the same reason."""
    builtin: bool = False
    dynamic: bool = False
    """The message is built somewhere the scanner can't follow, so it is never judged."""
    tested: tuple[str, ...] = ()
    """Values the trigger compares, whose content a reader can't guess from the condition."""
    mentioned: tuple[str, ...] = ()
    """Values the message shows."""

    @cached_property
    def statement(self) -> str:
        """What a reader sees when this error happens."""
        if self.kind == "log":
            return f"{self.label} {self.message or ''}".strip()
        return f"{self.label}: {self.message}" if self.message else self.label

    @cached_property
    def card(self) -> str:
        """How this site is described as a suspect. Never includes the message or the file."""
        where = f"In `{self.function}`" if self.function else "While the module is loading"
        if not self.conditions:
            return f"{where}, with no condition"
        return f"{where}, when {' and '.join(self.conditions)}"

    @cached_property
    def fingerprint(self) -> str:
        """Identity that survives line moves but not a change of message or trigger."""
        parts = (self.file, self.function, self.kind, self.statement, self.trigger)
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]

    @property
    def silent(self) -> bool:
        """True when the reader gets no information beyond a generic type or level."""
        return not self.message and not self.dynamic and (self.builtin or self.kind == "log")

    @property
    def location(self) -> str:
        return f"{self.file}:{self.line}"

    def same_cause(self, other: Site) -> bool:
        """Same trigger, and either the same words or the same function (a log call before a raise)."""
        if self.trigger != other.trigger:
            return False
        same_function = (self.file, self.function) == (other.file, other.function)
        return same_function or self.statement == other.statement

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "statement": self.statement,
            "card": self.card,
            "fingerprint": self.fingerprint,
        }
