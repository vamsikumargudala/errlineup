"""Prove the code review: every bug's test must fail on the code before the fix and pass on the code now.

Usage: python scripts/prove_review.py

Checks out the commit that was reviewed into a temporary folder, runs today's review tests there and here,
and writes the comparison to docs/evidence/code-review.md.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEWED = "Phase 5: end-to-end tests"
TESTS = ["tests/integration/test_review_findings.py", "tests/e2e/test_review_findings.py"]
SUPPORT = ["tests/helpers.py", "tests/fake_ai.py", "tests/conftest.py", "tests/e2e/conftest.py"]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def results(folder: Path) -> dict[str, list[str]]:
    """Outcomes per test function, for example {"test_cr01_...": ["failed", "passed"]}."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "results.json"
        env = {**os.environ, "PYTHONPATH": str(folder / "src"), "ERRLINEUP_GATE_OUT": str(out)}
        subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-p", "no:cacheprovider"], cwd=folder,
                       env=env, capture_output=True, check=False)
        found: dict[str, list[str]] = {}
        for node, r in json.loads(out.read_text(encoding="utf-8")).items():
            name = node.split("::")[1].split("[")[0]
            found.setdefault(name, []).append(r["outcome"])
    return found


def main() -> int:
    commit = git("log", "--format=%H", "--fixed-strings", f"--grep={REVIEWED}").splitlines()[-1]
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp) / "reviewed"
        git("worktree", "add", "--detach", str(old), commit)
        try:
            for file in TESTS + SUPPORT:
                shutil.copy(ROOT / file, old / file)
            before = results(old)
        finally:
            git("worktree", "remove", "--force", str(old))
    after = results(ROOT)

    rows, good = [], True
    for name in sorted(after):
        was, now = before.get(name, []), after[name]
        failed = sum(o != "passed" for o in was)
        proven = failed > 0 and all(o == "passed" for o in now)
        control = name == "test_cr02_but_frameworks_do_show_it"  # guards the fix, was never broken
        good &= proven or control
        words = name.removeprefix("test_").split("_", 1)
        rows.append(f"| {words[0].upper().replace('CR', 'CR-')} | {words[1].replace('_', ' ')} | "
                    f"{failed} of {len(was)} fail | {len(now)} of {len(now)} pass |"
                    if all(o == "passed" for o in now) else f"| {name} | still fails | | |")
    text = "\n".join([
        "# Code review evidence", "",
        "Written by `scripts/prove_review.py`. Don't edit by hand.", "",
        f"The same tests were run on the reviewed commit (\"{REVIEWED}\") and on the current code.", "",
        "| Finding | Test | Reviewed code | Current code |", "| --- | --- | --- | --- |", *rows, "",
    ])
    (ROOT / "docs" / "evidence" / "code-review.md").write_text(text, encoding="utf-8")
    print(re.sub(r"(?s)^.*?\| Finding", "| Finding", text))
    print("PROVEN" if good else "NOT PROVEN")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
