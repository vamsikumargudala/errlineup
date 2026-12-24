"""Build lineups: one true suspect, three believable others, asked four times in rotated order."""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

from .models import VALUE, Site
from .wording import telling_words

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


class LineupMaker:
    """Makes lineups one at a time, so opening a large project doesn't mean making thousands."""

    def __init__(self, sites: Sequence[Site], twins: Collection[Site] = ()) -> None:
        """`twins` are already known to be ambiguous, so nobody needs to be asked about them."""
        self._twins = {s.fingerprint for s in twins}
        self._index = _Index([s for s in sites if not s.silent and not s.dynamic])

    def refusal(self, site: Site) -> str | None:
        """Why this message can't be judged whatever the rest of the project looks like."""
        if site.silent:
            return "it has no message"
        if site.dynamic:
            return "its message can't be read from the code"
        if site.fingerprint in self._twins:
            return "it is already reported as a twin"
        return None

    def make(self, site: Site) -> Lineup | str:
        """The lineup for this message, or the reason there can't be one."""
        if reason := self.refusal(site):
            return reason
        decoys = _decoys(site, self._index)
        if len(decoys) < SUSPECTS - 1:
            return "the project has too few different errors to compare it with"
        return Lineup(site, _starting_order(site, decoys))


def build(sites: Sequence[Site], twins: Collection[Site] = ()) -> tuple[list[Lineup], list[tuple[Site, str]]]:
    """Lineups for every site that can be judged, and the reason for each one that can't."""
    maker = LineupMaker(sites, twins)
    lineups: list[Lineup] = []
    unjudged: list[tuple[Site, str]] = []
    for site in sites:
        made = maker.make(site)
        if isinstance(made, Lineup):
            lineups.append(made)
        else:
            unjudged.append((site, made))
    return lineups, unjudged


class _Index:
    """Finds the sites whose cards fit a message best. Rare words count more, and words such as "error" don't.

    Only cards are compared, because a card is all a reader sees of a decoy. It also means that rewording one
    message can't change anyone else's lineup.
    """

    def __init__(self, sites: Sequence[Site]) -> None:
        self.sites = sites
        self.mix = [_mix(s) for s in sites]
        self.having: dict[str, list[int]] = defaultdict(list)
        self.typed: dict[str, list[int]] = defaultdict(list)
        card_words = [telling_words(s.card) for s in sites]
        for i, (site, found) in enumerate(zip(sites, card_words, strict=True)):
            self.typed[site.label].append(i)
            for w in found:
                self.having[w].append(i)
        self.weight = {w: math.log(1 + len(sites) / len(places)) for w, places in self.having.items()}
        self.length = [math.sqrt(sum(self.weight[w] ** 2 for w in found)) or 1.0 for found in card_words]

    def closest(self, site: Site) -> Iterator[Site]:
        """Every other site, most confusable first.

        Errors of the same type come first. The type is part of what a reader sees, so an ImportError next to
        three cards that import nothing would give itself away. Among them, only the message counts: every
        card of a class called `Template` would seem close to a TemplateError.
        """
        own = _mix(site) | 1

        def ranked(group: Iterable[int], score: Mapping[int, float]) -> Iterator[Site]:
            def rank(i: int) -> tuple[float, bool, int, str]:
                other = self.sites[i]
                shuffled = self.mix[i] * own % 2**64  # a different order for every message
                return (-round(score.get(i, 0.0), 9), other.file != site.file, shuffled, other.location)

            return (self.sites[i] for i in sorted(group, key=rank))

        # Later groups are only looked at when the earlier ones don't fill the lineup.
        said = telling_words(site.message or "")
        score, same_type = self._score(said), self.typed[site.label]
        yield from ranked([i for i in score if self.sites[i].label == site.label], score)
        yield from ranked([i for i in same_type if i not in score], score)
        score = self._score(said | telling_words(site.label))
        yield from ranked([i for i in score if self.sites[i].label != site.label], score)
        others = (i for i, s in enumerate(self.sites) if s.label != site.label and i not in score)
        yield from ranked(others, score)

    def _score(self, found: frozenset[str]) -> dict[int, float]:
        """How well each card with at least one of these words fits them."""
        score: dict[int, float] = defaultdict(float)
        for w in sorted(found):
            for i in self.having.get(w, ()):
                score[i] += self.weight[w] ** 2 / self.length[i]
        return score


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
    own = _mix(site, "order")
    return tuple(sorted([site, *decoys], key=lambda s: _mix(s) ^ own))


def _mix(site: Site, purpose: str = "") -> int:
    """A fixed but arbitrary number. Built from the card, never from the message."""
    return int.from_bytes(hashlib.sha256(f"{purpose}{site.card}".encode()).digest()[:8])
