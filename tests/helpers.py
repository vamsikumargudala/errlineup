"""Small helpers shared by the tests."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

from errlineup.lineup import LETTERS, Question
from errlineup.models import VALUE, Site
from errlineup.scanner import scan
from errlineup.wording import words


def sites_in(tmp_path: Path, **files: str) -> list[Site]:
    """Write each `name=source` as name.py and scan the folder. `a__b` and `a/b` both mean a/b.py."""
    for name, source in files.items():
        path = tmp_path / f"{name if '/' in name else name.replace('__', '/')}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source), encoding="utf-8")
    result = scan(tmp_path)
    assert result.problems == []
    return result.sites


def fits(predicted: str | None, real: str) -> bool:
    """Is this the text we predicted? A `<value>` stands for anything, and spacing doesn't count."""
    parts = re.split(f"({VALUE})", predicted or "")
    pattern = "".join(".*" if part == VALUE else re.escape(part).replace(r"\ ", r"\s*") for part in parts)
    return re.fullmatch(pattern, " ".join(real.split())) is not None


def only(sites: list[Site]) -> Site:
    assert len(sites) == 1, [s.statement for s in sites]
    return sites[0]


class Scripted:
    """A witness that answers by calling a function with the question."""

    identity = "scripted"

    def __init__(self, answer):
        self.answer = answer
        self.questions: list[Question] = []

    def pick(self, question: Question) -> str | None:
        self.questions.append(question)
        return self.answer(question)


class WordWitness:
    """Picks the card that shares the most words with the message.

    This was meant to be a witness for people without a model. It turned out to be a poor reader, so it lives
    here as something the control lineups must turn away.
    """

    identity = "words:1"

    _HINTS = (
        (r" is None|`not \w", "missing required none empty without provide need set"),
        (r" >=? ", "exceed more greater above large long max maximum many limit over high older"),
        (r" <=? ", "less below small short min minimum few least under low younger"),
        (r" not in ", "unknown unsupported allowed accept expected known one has no"),
        (r" in ", "already duplicate twice exists once appears"),
        (r" != ", "expected mismatch match differ called"),
        (r"== 0", "empty no zero none"),
        (r"isinstance\(", "type instance must"),
        (r"len\(", "length long short characters count number many"),
        (r"KeyError|IndexError|LookupError", "missing found unknown no"),
        (r"NotFound", "exist found missing"),
        (r"Timeout", "time timed out slow answer"),
        (r"ImportError|ModuleNotFound", "install installed module package"),
    )

    def pick(self, question: Question) -> str | None:
        said = words(question.statement)
        direct = [words(card) for card in question.cards]
        hinted = [
            words(" ".join(text for pattern, text in self._HINTS if re.search(pattern, card)))
            for card in question.cards
        ]
        scores = [
            sum(1 / sum(w in d for d in direct) for w in said & own)
            + 0.5 * sum(1 / sum(w in h for h in hinted) for w in (said & hints) - own)
            for own, hints in zip(direct, hinted, strict=True)
        ]
        return LETTERS[scores.index(max(scores))]
