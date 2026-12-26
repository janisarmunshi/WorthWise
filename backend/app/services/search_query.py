"""Reads a global-search query into words and at most one rough amount.

``Kofi 500`` means: records about Kofi with an amount near 500. A token counts as an amount when
it is a plain number, optionally with thousands commas, a decimal point, and a leading currency
sign or three-letter code (``₵1,200``, ``$50``, ``GHS300``). Anything else, including
``1.200,50``, is a word. Only the first number is the amount; later numbers are words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

MAX_QUERY = 200
MIN_WORD = 2
TOLERANCE = Decimal("0.1")

_AMOUNT = re.compile(r"^(?:[₵₦₹$£€]|[A-Za-z]{3})?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)$")


@dataclass(frozen=True)
class SearchQuery:
    words: list[str] = field(default_factory=list)
    amount: Decimal | None = None
    amount_text: str | None = None  # the number as typed: an account code to owners and admins

    @property
    def is_empty(self) -> bool:
        return not self.words and self.amount is None


def parse_query(q: str) -> SearchQuery:
    words: list[str] = []
    amount: Decimal | None = None
    amount_text: str | None = None
    for token in q[:MAX_QUERY].split():
        m = _AMOUNT.match(token)
        if m and amount is None:
            amount = Decimal(m.group(1).replace(",", ""))
            amount_text = token
            continue
        word = token.lower()
        if len(word) >= MIN_WORD or (m is not None):
            words.append(word)
    return SearchQuery(words=words, amount=amount, amount_text=amount_text)


def amount_bounds(amount: Decimal) -> tuple[Decimal, Decimal]:
    """The ±10% window a typed amount matches."""
    return amount * (1 - TOLERANCE), amount * (1 + TOLERANCE)
