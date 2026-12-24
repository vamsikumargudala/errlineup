"""Shared fixtures, plus the hook that tells scripts/gate.py which milestones were proven."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
_results: dict[str, dict[str, object]] = {}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    entry = _results.setdefault(
        item.nodeid,
        {
            "milestones": [m.args[0] for m in item.iter_markers("milestone")],
            "kind": Path(str(item.fspath)).relative_to(TESTS).parts[0],
            "outcome": "passed",
        },
    )
    if report.failed:
        entry["outcome"] = "failed"
    elif report.skipped and entry["outcome"] == "passed":
        entry["outcome"] = "skipped"


def pytest_sessionfinish(session):
    target = os.environ.get("ERRLINEUP_GATE_OUT")
    if target:
        Path(target).write_text(json.dumps(_results, indent=1), encoding="utf-8")


@pytest.fixture
def shop() -> Path:
    """The sample project with planted problems."""
    return TESTS / "fixtures" / "shop"
