"""Ledger rules: the primary/shadow split and double-entry balance check.

Everything here is pure (no DB, no I/O) so it can be unit tested directly and reused by both the
API layer and any import/batch jobs.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.models.enums import EntryDirection, SplitMode

# Money is rounded to 4 dp internally (Numeric(20, 4)); per-currency display rounding is a UI
# concern driven by ``currency.decimals``.
QUANT = Decimal("0.0001")


class SplitError(ValueError):
    """Raised when a requested split is invalid (bad percent, shadow exceeds total, etc.)."""


class BalanceError(ValueError):
    """Raised when a transaction's debits do not equal its credits."""


def _q(value: Decimal) -> Decimal:
    return value.quantize(QUANT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class SplitResult:
    primary_amount: Decimal
    shadow_amount: Decimal


def compute_split(
    amount: Decimal,
    *,
    mode: SplitMode,
    percent: Decimal | None = None,
    primary: Decimal | None = None,
) -> SplitResult:
    """Resolve a line's primary/shadow amounts from the chosen split mode.

    * ``none``     — no shadow portion; the whole amount is primary.
    * ``percent``  — ``percent`` is the **primary** share (0–100); shadow = remainder.
    * ``absolute`` — ``primary`` is the explicit primary amount; shadow = amount − primary.

    The result always satisfies ``primary + shadow == amount`` exactly (after quantizing), so it
    can never violate the DB check constraint.
    """
    amount = _q(amount)
    if amount < 0:
        raise SplitError("amount must be non-negative")

    if mode is SplitMode.none:
        return SplitResult(primary_amount=amount, shadow_amount=Decimal("0").quantize(QUANT))

    if mode is SplitMode.percent:
        if percent is None:
            raise SplitError("percent split requires a percent value")
        if not (Decimal(0) <= percent <= Decimal(100)):
            raise SplitError("percent must be between 0 and 100")
        primary_amount = _q(amount * percent / Decimal(100))
        shadow_amount = _q(amount - primary_amount)  # absorb rounding into shadow
        return SplitResult(primary_amount=primary_amount, shadow_amount=shadow_amount)

    if mode is SplitMode.absolute:
        if primary is None:
            raise SplitError("absolute split requires a primary amount")
        primary_amount = _q(primary)
        if not (Decimal(0) <= primary_amount <= amount):
            raise SplitError("primary amount must be between 0 and the total amount")
        shadow_amount = _q(amount - primary_amount)
        return SplitResult(primary_amount=primary_amount, shadow_amount=shadow_amount)

    raise SplitError(f"unknown split mode: {mode!r}")


@dataclass(frozen=True)
class LineTotals:
    direction: EntryDirection
    amount: Decimal


def assert_balanced(lines: Iterable[LineTotals]) -> None:
    """Validate double-entry: total debits == total credits (on the gross ``amount``).

    The split is orthogonal to balancing — both the primary and shadow portions live inside
    ``amount``, so a transaction balances on the totals regardless of how each line is split.
    """
    # Materialize once: callers may pass a single-use generator, and we iterate twice.
    lines = list(lines)
    debit = sum((ln.amount for ln in lines if ln.direction is EntryDirection.debit), Decimal(0))
    credit = sum((ln.amount for ln in lines if ln.direction is EntryDirection.credit), Decimal(0))
    if _q(debit) != _q(credit):
        raise BalanceError(
            f"transaction does not balance: debits={_q(debit)} != credits={_q(credit)}"
        )
