"""Run the lineups: check the witness first, then judge each message."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field

from . import controls
from .lineup import INSTRUCTIONS_VERSION, LETTERS, PASS_MARK, ROUNDS, Lineup, Question, build
from .models import Site
from .store import Store
from .witness import Witness

Progress = Callable[[str, int, int], None]


@dataclass(frozen=True)
class Qualification:
    correct: int
    total: int
    needed: int

    @property
    def passed(self) -> bool:
        return self.correct >= self.needed


@dataclass(frozen=True)
class Verdict:
    site: Site
    hits: int
    confused_with: Site | None
    """The wrong suspect picked most often."""

    @property
    def clear(self) -> bool:
        return self.hits >= PASS_MARK


@dataclass
class Trial:
    witness: str
    qualification: Qualification
    verdicts: list[Verdict] = field(default_factory=list)
    unjudged: list[tuple[Site, str]] = field(default_factory=list)
    asked: int = 0
    remembered: int = 0


def run(sites: Sequence[Site], witness: Witness, store: Store, *, twins: Collection[Site] = (),
        limit: int | None = None, progress: Progress = lambda *_: None) -> Trial:
    """Judge every message. An unqualified witness gives no verdicts at all."""
    desk = _Desk(witness, store)
    checks = controls.questions()
    correct = 0
    for i, question in enumerate(checks):
        progress("Checking the model", i, len(checks))
        correct += desk.ask(question) == question.answer
    trial = Trial(witness.identity, Qualification(correct, len(checks), controls.CONTROL_PASS_MARK))
    if trial.qualification.passed:
        lineups, trial.unjudged = build(sites, twins)
        if limit is not None:
            trial.unjudged += [(x.site, "it is past the --limit") for x in lineups[limit:]]
            lineups = lineups[:limit]
        for i, lineup in enumerate(lineups):
            progress("Judging messages", i, len(lineups))
            trial.verdicts.append(_judge(lineup, desk))
    trial.asked, trial.remembered = desk.asked, desk.remembered
    return trial


def _judge(lineup: Lineup, desk: _Desk) -> Verdict:
    picks: list[Site | None] = []
    for n in range(ROUNDS):
        letter = desk.ask(lineup.question(n))
        picks.append(lineup.order(n)[LETTERS.index(letter)] if letter else None)
    wrong = Counter(p for p in picks if p is not None and p != lineup.site)
    return Verdict(lineup.site, picks.count(lineup.site), wrong.most_common(1)[0][0] if wrong else None)


class _Desk:
    """Asks the witness, unless it has answered the very same question before."""

    def __init__(self, witness: Witness, store: Store) -> None:
        self.witness, self.store = witness, store
        self.asked = self.remembered = 0

    def ask(self, question: Question) -> str | None:
        identity = self.witness.identity
        key = hashlib.sha256(f"{INSTRUCTIONS_VERSION}\x1f{identity}\x1f{question.text}".encode()).hexdigest()
        found, letter = self.store.get_answer(key)
        if found:
            self.remembered += 1
            return letter
        letter = self.witness.pick(question)
        self.asked += 1
        self.store.put_answer(key, identity, letter)
        return letter
