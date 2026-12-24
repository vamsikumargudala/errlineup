"""Milestone gate: a phase is done only when every checklist item is proven by a passing test.

Usage: python scripts/gate.py PHASE

Reads the checklist from docs/PLAN.md, runs the tests, and checks that every item in this phase and all
earlier phases has at least one passing test. Any failed or skipped test closes the gate. On success it
ticks the boxes in the plan and writes the proof to docs/evidence/phase-N.md.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "docs" / "PLAN.md"
ITEM = re.compile(r"^- \[[ x]\] (P(\d)\.\d+) (.+)$", re.M)
NEEDED_KINDS = {1: ["unit", "integration"], 2: ["unit", "integration"], 3: ["unit", "integration"],
                4: ["unit", "integration"], 5: ["e2e"]}


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in "12345":
        print("usage: python scripts/gate.py PHASE   (1 to 5)")
        return 2
    phase = int(sys.argv[1])
    items = [(i, int(p), text) for i, p, text in ITEM.findall(PLAN.read_text(encoding="utf-8"))]
    folders = ["tests/unit", "tests/integration"] + (["tests/e2e"] if phase == 5 else [])

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "results.json"
        started = time.monotonic()
        run = subprocess.run(
            [sys.executable, "-m", "pytest", *folders, "-p", "no:cacheprovider"],
            cwd=ROOT, env={**os.environ, "ERRLINEUP_GATE_OUT": str(out)}, capture_output=True, text=True,
            check=False,
        )
        seconds = time.monotonic() - started
        results = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    problems: list[str] = []
    if run.returncode not in (0, 5):
        problems.append("pytest failed")
        print(run.stdout[-6000:], run.stderr[-2000:])
    not_passed = [n for n, r in results.items() if r["outcome"] != "passed"]
    problems += [f"{results[n]['outcome']}: {n}" for n in not_passed]

    proof: dict[str, list[tuple[str, str]]] = {i: [] for i, _, _ in items}
    broken: set[str] = set()
    for node, r in results.items():
        for mid in r["milestones"]:
            if mid not in proof:
                problems.append(f"{node} claims {mid}, which is not in the plan")
            elif r["outcome"] == "passed":
                proof[mid].append((r["kind"], node))
            else:
                broken.add(mid)
    wanted = [(i, p, t) for i, p, t in items if p <= phase]
    problems += [f"{i} has no passing test: {t}" for i, _, t in wanted if not proof[i]]
    for p in range(1, phase + 1):
        kinds = {k for i, q, _ in wanted if q == p for k, _ in proof[i]}
        problems += [f"phase {p} has no {k} test" for k in NEEDED_KINDS[p] if k not in kinds]

    print(f"\nPhase {phase} gate")
    for i, p, text in wanted:
        if p == phase:
            done = proof[i] and i not in broken
            print(f"  [{'x' if done else ' '}] {i} {text}  ({len(proof[i])} passing tests)")
    if problems:
        print("\nGATE CLOSED")
        for line in problems:
            print("  -", line)
        return 1

    tick(phase)
    write_evidence(phase, wanted, proof, results, seconds)
    print(f"\nGATE OPEN: {len(results)} tests passed in {seconds:.1f}s, 0 failed, 0 skipped")
    return 0


def tick(phase: int) -> None:
    text = PLAN.read_text(encoding="utf-8")
    PLAN.write_text(re.sub(rf"^- \[ \] (P{phase}\.)", r"- [x] \1", text, flags=re.M), encoding="utf-8")


def write_evidence(phase, wanted, proof, results, seconds) -> None:
    kinds = {k: sum(r["kind"] == k for r in results.values()) for k in ("unit", "integration", "e2e")}
    lines = [
        f"# Phase {phase} evidence",
        "",
        "Written by `scripts/gate.py`. Don't edit by hand.",
        "",
        f"- Result: gate open, {len(results)} tests passed, 0 failed, 0 skipped",
        f"- Tests: {kinds['unit']} unit, {kinds['integration']} integration, {kinds['e2e']} end-to-end",
        f"- Time: {seconds:.1f}s on Python {platform.python_version()}, {platform.system()}",
        "",
        "| Item | Proven by |",
        "| --- | --- |",
    ]
    for i, p, text in wanted:
        if p == phase:
            names = "<br>".join(f"`{n.removeprefix('tests/')}`" for _, n in sorted(proof[i]))
            lines.append(f"| {i} {text.replace('|', chr(92) + '|')} | {names} |")
    folder = ROOT / "docs" / "evidence"
    folder.mkdir(exist_ok=True)
    (folder / f"phase-{phase}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
