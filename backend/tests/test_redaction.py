"""The shadow portion must never leak to a member who cannot view it."""

from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

from app.models.enums import EntryDirection, SplitMode
from app.schemas.transaction import TransactionLineRead


def _line():
    return SimpleNamespace(
        id=uuid.uuid4(),
        account_id=uuid.uuid4(),
        direction=EntryDirection.debit,
        amount=Decimal("100.0000"),
        split_mode=SplitMode.percent,
        primary_amount=Decimal("60.0000"),
        shadow_amount=Decimal("40.0000"),
        memo="rent",
    )


def test_authorized_sees_full_split():
    out = TransactionLineRead.from_line(_line(), can_view_shadow=True)
    assert out.amount == Decimal("100.0000")
    assert out.shadow_amount == Decimal("40.0000")
    assert out.restricted is False
    assert out.split_mode is SplitMode.percent


def test_unauthorized_sees_only_primary():
    out = TransactionLineRead.from_line(_line(), can_view_shadow=False)
    # amount collapses to the primary figure; shadow is hidden entirely.
    assert out.amount == Decimal("60.0000")
    assert out.primary_amount == Decimal("60.0000")
    assert out.shadow_amount is None
    assert out.restricted is True
    # the existence of a split is not leaked beyond the `restricted` flag
    assert out.split_mode is SplitMode.none
