"""Give a model the entrance test and the questions of the blind trial, and print how it did.

Usage: python scripts/measure_model.py --model gemma4:12b
       python scripts/measure_model.py --model NAME --api openai --url http://127.0.0.1:8080

The questions come from docs/evidence/blind-trial.csv and are asked exactly as `errlineup lineup` would, one
round each. Sample 1 is left out because its lineups were made by an early version.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from errlineup.controls import CONTROL_PASS_MARK, questions
from errlineup.lineup import LETTERS, Question
from errlineup.witness import OllamaWitness, OpenAIWitness, WitnessError

TRIAL = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "blind-trial.csv"


def groups() -> dict[str, list[Question]]:
    known: list[Question] = []
    new: list[Question] = []
    vague: list[Question] = []
    with TRIAL.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["sample"] != "1":
                group = vague if row["kind"] == "vague" else new if row["sample"] == "4" else known
                group.append(Question(row["message"], tuple(row[x] for x in LETTERS), row["answer"]))
    return {
        f"control lineups (needs {CONTROL_PASS_MARK})": questions(),
        "real messages from well-known libraries": known,
        "real messages from new packages": new,
        "vague messages (guessing gives a quarter)": vague,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure how well a model reads error messages.")
    parser.add_argument("--model", required=True)
    parser.add_argument("--api", choices=["ollama", "openai"], default="ollama")
    parser.add_argument("--url")
    parser.add_argument("--allow-remote", action="store_true")
    args = parser.parse_args()
    kind = OllamaWitness if args.api == "ollama" else OpenAIWitness
    witness = kind(args.model, args.url or kind.DEFAULT_URL, allow_remote=args.allow_remote, timeout=600)
    try:
        for name, asked in groups().items():
            right = sum(witness.pick(q) == q.answer for q in asked)
            print(f"{right:3} of {len(asked)}  {right / len(asked):4.0%}  {name}", flush=True)
    except WitnessError as exc:
        print(exc, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
