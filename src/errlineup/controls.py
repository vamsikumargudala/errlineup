"""Twelve lineups that a competent reader solves. A witness that can't has no business judging yours.

The messages are clear but avoid the words used in the code, so matching words isn't enough.
"""

from __future__ import annotations

from .lineup import LETTERS, Question

CONTROL_PASS_MARK = 9
"""Out of 12. Guessing gets there 0.04% of the time, a reader who is right 90% of the time gets there 97%."""

_GROUPS: tuple[tuple[tuple[str, str], ...], ...] = (
    (
        ("ValueError: only 5, 10 and 20 rupee pieces work here",
         "In `Meter.insert`, when `coin.value not in ACCEPTED_COINS`"),
        ("ValueError: nobody may stay that long, the most you can book is <value>",
         "In `Meter.start`, when `minutes > self.max_minutes`"),
        ("RuntimeError: there is nothing left to print your receipt on",
         "In `Meter.finish`, when `self.paper_left == 0`"),
        ("RuntimeError: it is too late to get your money back",
         "In `Meter.cancel`, when `now - paid_at > REFUND_WINDOW`"),
    ),
    (
        ("ImportFailed: there is nothing at <value>",
         "In `load_table`, when `open(path)` raised `FileNotFoundError`"),
        ("ImportFailed: the leftmost column has the wrong title, got <value>",
         "In `load_table`, when `header[0] != 'id'`"),
        ("ImportFailed: <value> was used for two different records",
         "In `load_table`, when `row_id in seen`"),
        ("ImportFailed: there is a heading but no records below it",
         "In `load_table`, when `row_count == 0`"),
    ),
    (
        ("ValueError: <value> is not somewhere we can send mail",
         "In `Account.set_contact`, when `'@' not in address`"),
        ("ValueError: this service is for adults",
         "In `Account.sign_up`, when `age < MINIMUM_AGE`"),
        ("ValueError: please pick something shorter, <value> letters is too much",
         "In `Account.rename`, when `len(username) > 30`"),
        ("ValueError: withdraw what is left before you leave",
         "In `Account.close`, when `self.balance != 0`"),
    ),
)


def questions() -> list[Question]:
    """Each letter is the right answer three times, so always giving one letter scores 3 of 12."""
    return [
        Question(statement, tuple(card for _, card in group), letter)
        for group in _GROUPS
        for letter, (statement, _) in zip(LETTERS, group, strict=True)
    ]
