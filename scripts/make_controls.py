"""Write the control lineups that a model must solve before it may judge anyone's messages.

Usage: python scripts/make_controls.py

They are real messages from the last sample of the blind trial, whose packages are younger than any model
that was tested. A strong reader placed every one of them without knowing the answer, so each can be solved
from the message alone. Which of them are used, and in which order, is drawn at random.
"""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from errlineup.lineup import LETTERS

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "evidence" / "blind-trial.csv"
TARGET = ROOT / "src" / "errlineup" / "controls.json"
SAMPLE = "4"
UNSURE = {"2", "12", "54", "57"}
"""Placed correctly, but the reader hesitated."""
COUNT = 24


def make() -> list[dict[str, object]]:
    """Every control as it is stored: what is shown, the four cards, and the right letter."""
    with SOURCE.open(encoding="utf-8", newline="") as file:
        solved = [
            row for row in csv.DictReader(file)
            if row["sample"] == SAMPLE and row["kind"] == "real" and row["right"] == "yes"
            and row["question"] not in UNSURE
        ]
    draw = random.Random(COUNT)  # noqa: S311 (nothing secret about it)
    letters = list(LETTERS) * (COUNT // len(LETTERS))
    draw.shuffle(letters)
    made: list[dict[str, object]] = []
    for row, letter in zip(draw.sample(solved, COUNT), letters, strict=True):
        cards = [row[x] for x in LETTERS]
        turn = LETTERS.index(row["answer"]) - LETTERS.index(letter)
        made.append({"statement": row["message"], "cards": cards[turn:] + cards[:turn], "answer": letter})
    return made


if __name__ == "__main__":
    TARGET.write_text(json.dumps(make(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
