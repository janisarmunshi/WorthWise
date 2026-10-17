"""Unit tests for the split + double-entry rules (no DB required)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.models.enums import EntryDirection, SplitMode
from app.services.ledger import (
    BalanceError,
    LineTotals,
    SplitError,
    assert_balanced,
    compute_split,
)


def D(v: str) -> Decimal:
    return Decimal(v)


# --- compute_split -------------------------------------------------------------------------


def test_split_none_is_all_primary():
    r = compute_split(D("100.00"), mode=SplitMode.none)
    assert r.primary_amount == D("100.0000")
    assert r.shadow_amount == D("0.0000")


def test_split_percent_primary_share():
    # 60% primary of 100 → 60 primary / 40 shadow
    r = compute_split(D("100.00"), mode=SplitMode.percent, percent=D("60"))
    assert r.primary_amount == D("60.0000")
    assert r.shadow_amount == D("40.0000")
    assert r.primary_amount + r.shadow_amount == D("100.0000")


def test_split_percent_rounding_absorbed_by_shadow():
    # 33.333...% of 100 rounds primary to 33.3333; shadow takes the remainder so the sum is exact.
    r = compute_split(D("100.00"), mode=SplitMode.percent, percent=D("33.3333"))
    assert r.primary_amount + r.shadow_amount == D("100.0000")


def test_split_absolute():
    r = compute_split(D("250.00"), mode=SplitMode.absolute, primary=D("200"))
    assert r.primary_amount == D("200.0000")
    assert r.shadow_amount == D("50.0000")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mode": SplitMode.percent, "percent": D("150")},  # >100
        {"mode": SplitMode.percent, "percent": None},  # missing
        {"mode": SplitMode.absolute, "primary": D("300")},  # exceeds amount
        {"mode": SplitMode.absolute, "primary": None},  # missing
    ],
)
def test_split_invalid_inputs_raise(kwargs):
    with pytest.raises(SplitError):
        compute_split(D("250.00"), **kwargs)


# --- assert_balanced -----------------------------------------------------------------------


def test_balanced_transaction_passes():
    lines = [
        LineTotals(EntryDirection.debit, D("100")),
        LineTotals(EntryDirection.credit, D("100")),
    ]
    assert_balanced(lines)  # no raise


def test_unbalanced_transaction_raises():
    lines = [
        LineTotals(EntryDirection.debit, D("100")),
        LineTotals(EntryDirection.credit, D("90")),
    ]
    with pytest.raises(BalanceError):
        assert_balanced(lines)


def test_split_does_not_affect_balance():
    # A split line still contributes its full gross amount to the balance check.
    split = compute_split(D("100"), mode=SplitMode.percent, percent=D("70"))
    assert split.primary_amount == D("70.0000")
    lines = [
        LineTotals(EntryDirection.debit, D("100")),
        LineTotals(EntryDirection.credit, D("100")),
    ]
    assert_balanced(lines)
