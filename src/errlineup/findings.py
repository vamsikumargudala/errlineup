"""Problems that can be shown without asking an AI."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from .conditions import is_sensitive
from .models import VALUE, Site
from .wording import names_the_cause, says_it_failed, similarity

Code = Literal["silent", "twin", "withheld"]


@dataclass(frozen=True)
class Finding:
    code: Code
    sites: tuple[Site, ...]
    detail: str
    advice: str

    @property
    def fails(self) -> bool:
        """Whether this fails the build. Everything else is advice.

        Three checks behind "invalid input" leave the reader in the dark. Three checks behind "the file is
        empty" may all mean just that, so whether they should differ is for a person to decide.
        """
        return self.code == "silent" or (self.code == "twin" and says_it_failed(self.sites[0].message or ""))

    @property
    def fingerprint(self) -> str:
        """Identity for baselines. A twin keeps it when only line numbers move."""
        key = "\x1f".join([self.code, *sorted({s.fingerprint for s in self.sites})])
        return hashlib.sha256(key.encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "fails": self.fails,
            "detail": self.detail,
            "advice": self.advice,
            "fingerprint": self.fingerprint,
            "sites": [s.to_dict() for s in self.sites],
        }


def find(sites: Sequence[Site]) -> list[Finding]:
    """All findings, in file order."""
    found = [_silent(s) for s in sites if s.silent]
    found += _twins(sites)
    found += [f for s in sites if (f := _withheld(s))]
    return sorted(found, key=lambda f: (f.sites[0].file, f.sites[0].line, f.code))


def _silent(site: Site) -> Finding:
    what = "This log line has no text." if site.kind == "log" else f"A reader only sees `{site.label}`."
    return Finding("silent", (site,), what, "Say what went wrong and with which value.")


def _twins(sites: Sequence[Site]) -> list[Finding]:
    """One fixed text for unrelated checks, where the text doesn't say what was checked.

    It stays quiet whenever the message is likely to be good enough. "END cannot be a start node" may come
    from two checks and still be clear. A text with a run-time value may well differ
    each time. A sync and an async copy of one check are one check. A bare "404" speaks for itself.
    """
    groups: dict[str, list[Site]] = defaultdict(list)
    for s in sites:
        if s.message and VALUE not in s.message and any(c.isalpha() for c in s.message):
            groups[s.statement].append(s)
    found = []
    for group in groups.values():
        checks = list(dict.fromkeys(s.trigger for s in group))
        # The name of a built-in type says nothing: `KeyError` isn't about a variable called `key`.
        said = group[0].message or "" if group[0].builtin else group[0].statement
        unexplained = [c for c in checks if not names_the_cause(said, c)]
        if _unrelated(unexplained) > 1:
            detail = f"{len(checks)} different checks show this exact text, and it names none of them."
            advice = "Say in each message which check failed."
            if not says_it_failed(group[0].message or ""):
                advice = "Fine if they all mean the same to a reader. If not, say which check failed."
            found.append(Finding("twin", tuple(group), detail, advice))
    return found


def _unrelated(checks: list[str]) -> int:
    """How many groups are left after putting checks with mostly the same words together."""
    groups: list[list[str]] = []
    for check in checks:
        near = [g for g in groups if any(similarity(check, other) > 0.5 for other in g)]
        groups = [g for g in groups if g not in near] + [[check, *(c for g in near for c in g)]]
    return len(groups)


def _withheld(site: Site) -> Finding | None:
    if site.silent or site.dynamic or not site.tested:
        return None
    if any(_covers(shown, tested) for shown in site.mentioned for tested in site.tested):
        return None
    if _states_a_limit(site):
        return None
    safe = [t for t in site.tested if not is_sensitive(t)]
    if not safe:
        return None
    names = " or ".join(f"`{n}`" for n in safe[:3])
    return Finding("withheld", (site,), f"The code checks {names}, but the message doesn't show it.",
                   f"Say what {names} was.")


def _states_a_limit(site: Site) -> bool:
    """`port > 65535` with "the maximum is 65535" tells the reader enough."""
    has_number = any(c.isdigit() for c in (site.message or "").replace(VALUE, ""))
    return has_number and re.search(r" [<>]=? ", site.trigger) is not None


def _covers(shown: str, tested: str) -> bool:
    """`path` tells about `path.name`, `radius` about `self.radius`, and `a.shape` about `a.ndim`."""
    if shown == tested or shown.startswith(tested + ".") or tested.startswith(shown + "."):
        return True
    shown, tested = shown.removeprefix("self."), tested.removeprefix("self.")
    array, _, last = shown.rpartition(".")
    return shown == tested or (last == "shape" and tested in (f"{array}.ndim", f"{array}.size"))
