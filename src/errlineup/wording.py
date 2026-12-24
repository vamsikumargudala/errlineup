"""Compare the words of a message with the words of a condition."""

from __future__ import annotations

import re
from functools import lru_cache

from .models import VALUE

_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")

_OPERATOR = re.compile(r"[<>]=?|[=!]=|\b(?:is not|not in|is|in|not)\b")

_FILLER = set(
    "a an and are as at be been but by can cannot could did do does for from had has have if in into is it "
    "its may must no none not of on only or should so than that the their then there these this to too true "
    "false was were when which while will with would you your self cls got get given using use used "
    "please".split()
)

# Words that say something failed without saying what.
_FAILURE = set(
    "bad error exception fail failed failure illegal incorrect invalid issue malformed problem unable "
    "unexpected unknown unsupported wrong".split()
)
# Words that could be about anything.
_ANYTHING = set("argument data input object occurred operation parameter something type value went".split())


@lru_cache(maxsize=65536)
def words(text: str) -> frozenset[str]:
    """Meaningful words, with identifiers split apart and endings removed.

    ``maxRetries_exceeded`` gives ``max``, ``retry``, ``exceed``.
    """
    found = (w.lower() for w in _WORD.findall(text.replace(VALUE, " ")))
    return frozenset(_stem(w) for w in found if w not in _FILLER and (len(w) > 1 or w.isdigit()))


@lru_cache(maxsize=65536)
def telling_words(text: str) -> frozenset[str]:
    """Like `words`, without the ones that only say "it failed"."""
    return words(text) - _FAILURE_STEMS - _ANYTHING_STEMS


def says_it_failed(message: str) -> bool:
    """True when the message uses a word such as "invalid", which leaves open what is wrong."""
    return bool(words(message) & _FAILURE_STEMS)


def names_the_cause(message: str, condition: str) -> bool:
    """True when the message shares a telling word with the condition behind it."""
    return any(_alike(a, b) for a in telling_words(message) for b in telling_words(condition))


def similarity(a: str, b: str) -> float:
    """How alike two conditions are, from 0 to 1. `n > limit` and `n < limit` share words but not meaning."""
    x, y = words(a) | _operators(a), words(b) | _operators(b)
    return len(x & y) / len(x | y) if x | y else float(a == b)


def _operators(condition: str) -> frozenset[str]:
    return frozenset(_OPERATOR.findall(condition))


def _alike(a: str, b: str) -> bool:
    short, long = sorted((a, b), key=len)
    return a == b or (len(short) >= 4 and long.startswith(short))


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    for ending in ("ing", "ed", "es", "s", "e"):
        if len(word) - len(ending) >= 3 and word.endswith(ending) and not word.endswith("ss"):
            return word[: -len(ending)]
    return word


_FAILURE_STEMS = frozenset(_stem(w) for w in _FAILURE)
_ANYTHING_STEMS = frozenset(_stem(w) for w in _ANYTHING)
