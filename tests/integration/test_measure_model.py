"""The script that anyone can use to measure another model."""

import csv
import runpy
import sys
from pathlib import Path

from fake_ai import FakeAI

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "measure_model.py"


def measure(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *args])
    return runpy.run_path(str(SCRIPT))["main"]()


def test_it_asks_every_question_and_counts_the_right_answers(monkeypatch, capsys):
    with FakeAI() as ai:  # knows the controls and says A to everything else
        assert measure(monkeypatch, "--model", "tiny", "--url", ai.url) == 0
        assert len(ai.prompts) == 24 + 40 + 40 + 64
    with (ROOT / "docs" / "evidence" / "blind-trial.csv").open(encoding="utf-8", newline="") as file:
        known = [r["answer"] for r in csv.DictReader(file) if r["kind"] == "real" and r["sample"] in ("2", "3")]
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert [line[2] for line in lines] == ["24", "40", "40", "64"]
    assert [int(line[0]) for line in lines[:2]] == [24, known.count("A")]
    assert int(lines[2][0]) >= 24, "the controls come from these"


def test_a_server_that_is_not_there_is_named(monkeypatch, capsys):
    assert measure(monkeypatch, "--model", "tiny", "--url", "http://127.0.0.1:9") == 3
    assert "can't reach Ollama" in capsys.readouterr().err
