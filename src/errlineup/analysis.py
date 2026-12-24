"""Scan a project and find what can be found without AI. Shared by the command line and the dashboard."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .findings import Finding, find
from .models import Site
from .scanner import ScanResult, scan


@dataclass(frozen=True)
class Analysis:
    root: Path
    result: ScanResult
    findings: list[Finding]

    @property
    def twins(self) -> list[Site]:
        """Messages that nobody can place, so there is no need to ask."""
        return [s for f in self.findings if f.code == "twin" and f.fails for s in f.sites]

    def path(self, file: str) -> str:
        """A file's path as seen from where the command was run, so editors and CI can open it."""
        full = self.root if self.root.is_file() else self.root / file
        return Path(os.path.normpath(full)).as_posix()

    def where(self, site: Site) -> str:
        return f"{self.path(site.file)}:{site.line}"


def analyse(root: str | Path, *, exclude: Sequence[str] = (), logs: bool = True) -> Analysis:
    result = scan(root, exclude=exclude, logs=logs)
    return Analysis(Path(root), result, find(result.sites))
