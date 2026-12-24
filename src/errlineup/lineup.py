"""Build lineups: one true suspect, three believable others, asked four times in rotated order."""

from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from .models import VALUE, Site
from .wording import words

LETTERS = "ABCD"
SUSPECTS = len(LETTERS)
ROUNDS = SUSPECTS
"""One round per position, so a witness that always gives the same letter is right exactly once."""
PASS_MARK = 3
"""Guessing reaches 3 of 4 about 5% of the time."""
INSTRUCTIONS_VERSION = 1
"""Raise this when the wording of the question changes, so old answers aren't reused."""


@dataclass(frozen=True)
class Question:
    """What a witness is asked. `answer` stays out of the text."""

    statement: str
    cards: tuple[str, ...]
    answer: str

    @property
    def text(self) -> str:
        lines = ["Error message:", self.statement, ""]
        if VALUE in self.statement:
            lines += [f"{VALUE} stands for a real value that was filled in when the error happened.", ""]
        lines.append("Which situation produced this message?")
        lines += [f"{letter}. {card}" for letter, card in zip(LETTERS, self.cards, strict=True)]
        return "\n".join(lines)


@dataclass(frozen=True)
class Lineup:
    """The true site and its decoys, in a fixed starting order."""

    site: Site
    suspects: tuple[Site, ...]

    def order(self, round_number: int) -> tuple[Site, ...]:
        """The suspects as they stand in this round."""
        shift = round_number % SUSPECTS
        return self.suspects[shift:] + self.suspects[:shift]

    def question(self, round_number: int) -> Question:
        order = self.order(round_number)
        return Question(self.site.statement, tuple(s.card for s in order), LETTERS[order.index(self.site)])


def build(sites: Sequence[Site], twins: Collection[Site] = ()) -> tuple[list[Lineup], list[tuple[Site, str]]]:
    """Lineups for every site that can be judged, and the reason for each one that can't.

    `twins` are already known to be ambiguous, so nobody needs to be asked about them.
    """
    known = {s.fingerprint for s in twins}
    candidates = [s for s in sites if not s.silent and not s.dynamic]
    index = _Index(candidates)
    lineups: list[Lineup] = []
    unjudged: list[tuple[Site, str]] = []
    for site in sites:
        if site.silent:
            unjudged.append((site, "it has no message"))
        elif site.dynamic:
            unjudged.append((site, "its message is only known at run time"))
        elif site.fingerprint in known:
            unjudged.append((site, "it is already reported as a twin"))
        else:
            decoys = _decoys(site, index)
            if len(decoys) < SUSPECTS - 1:
                unjudged.append((site, "the project has too few different errors to compare it with"))
            else:
                lineups.append(Lineup(site, _starting_order(site, decoys)))
    return lineups, unjudged


class _Index:
    """Finds the sites whose cards fit a message best. Rare words count more.

    Only cards are compared, because a card is all a reader sees of a decoy. It also means that rewording one
    message can't change anyone else's lineup.
    """

    def __init__(self, sites: Sequence[Site]) -> None:
        self.sites = sites
        self.words = [words(s.card) for s in sites]
        seen = Counter(w for ws in self.words for w in ws)
        self.weight = {w: math.log(1 + len(sites) / n) for w, n in seen.items()}
        self.length = [math.sqrt(sum(self.weight[w] ** 2 for w in ws)) or 1.0 for ws in self.words]
        self.having: dict[str, list[int]] = defaultdict(list)
        for i, ws in enumerate(self.words):
            for w in ws:
                self.having[w].append(i)

    def closest(self, site: Site) -> list[Site]:
        """Every other site, most confusable first.

        Errors of the same type come first. The type is part of what a reader sees, so an ImportError next to
        three cards that import nothing would give itself away.
        """
        score: dict[int, float] = defaultdict(float)
        for w in words(site.statement):
            for i in self.having.get(w, ()):
                score[i] += self.weight[w] ** 2 / self.length[i]

        def rank(i: int) -> tuple[bool, float, bool, str, str]:
            other = self.sites[i]
            return (other.label != site.label, -round(score.get(i, 0.0), 9), other.file != site.file,
                    _mix(site, other), other.location)

        return [self.sites[i] for i in sorted(range(len(self.sites)), key=rank)]


def _decoys(site: Site, index: _Index) -> list[Site]:
    """The closest sites that say something else, fail for another reason and have their own card.

    A decoy with the very same message would make the question impossible, however good the message is.
    """
    chosen: list[Site] = []
    cards = {site.card}
    for other in index.closest(site):
        if other.card in cards or other.statement == site.statement or site.same_cause(other):
            continue
        cards.add(other.card)
        chosen.append(other)
        if len(chosen) == SUSPECTS - 1:
            break
    return chosen


def _starting_order(site: Site, decoys: list[Site]) -> tuple[Site, ...]:
    return tuple(sorted([site, *decoys], key=lambda s: _mix(site, s)))


def _mix(site: Site, other: Site) -> str:
    """A fixed but arbitrary order that differs from site to site. Built from cards, never from messages."""
    return hashlib.sha256(f"{site.card}\x1f{other.card}".encode()).hexdigest()
