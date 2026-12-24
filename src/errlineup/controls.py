"""Lineups that a competent reader solves. A witness that can't has no business judging yours.

These are real messages from packages published in November and December 2026. A strong reader placed each of
them in a blind trial (docs/FIELD_TEST.md). To make them again: python scripts/make_controls.py
"""

from __future__ import annotations

import json
from pathlib import Path

from .lineup import Question

CONTROL_PASS_MARK = 21
"""Out of 24. A reader who is right 95% of the time gets there 97 times in 100, one who is right 70% of the
time 4 times in 100. The second one would call a third of your good messages unclear."""


def questions() -> list[Question]:
    """Each letter is the right answer six times, so always giving one letter scores 6 of 24."""
    text = Path(__file__).with_name("controls.json").read_text(encoding="utf-8")
    return [Question(x["statement"], tuple(x["cards"]), x["answer"]) for x in json.loads(text)]
