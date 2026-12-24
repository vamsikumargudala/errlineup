"""Small helpers shared by the tests."""

from __future__ import annotations

import textwrap
from pathlib import Path

from errlineup.models import Site
from errlineup.scanner import scan


def sites_in(tmp_path: Path, **files: str) -> list[Site]:
    """Write each `name=source` as name.py and scan the folder."""
    for name, source in files.items():
        path = tmp_path / f"{name.replace('__', '/')}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source), encoding="utf-8")
    result = scan(tmp_path)
    assert result.problems == []
    return result.sites


def only(sites: list[Site]) -> Site:
    assert len(sites) == 1, [s.statement for s in sites]
    return sites[0]
