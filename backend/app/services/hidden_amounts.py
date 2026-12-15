"""A line's hidden part is encrypted with the household's data key before it reaches the database.

A stored value reads ``enc1:`` followed by the AES-GCM ciphertext of the amount (four decimals),
bound to the household and the line id, so a ciphertext copied elsewhere does not decrypt.
NULL means the line has no hidden part.
Nothing here ever puts an amount in an error text.
"""

from __future__ import annotations

import binascii
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from cryptography.exceptions import InvalidTag
from sqlalchemy import false, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_field, encrypt_field, unwrap_dek
from app.models.household import Household
from app.models.transaction import Transaction

if TYPE_CHECKING:
    from app.services.balances import BalanceView

PREFIX = "enc1:"
KEY_INFO = "ww_line_key"
_QUANT = Decimal("0.0001")


class HiddenAmountError(RuntimeError):
    pass


@dataclass(frozen=True)
class LineKey:
    household_id: uuid.UUID
    dek: bytes


def line_aad(household_id: uuid.UUID, line_id: uuid.UUID) -> str:
    return f"line:{household_id}:{line_id}"


def seal(key: LineKey, line_id: uuid.UUID, hidden: Decimal) -> str | None:
    """The stored form of a hidden part, or None when there is none."""
    if hidden < 0:
        raise ValueError("hidden amount cannot be negative")
    value = hidden.quantize(_QUANT)
    if value == 0:  # a stored hidden part is always > 0
        return None
    return PREFIX + encrypt_field(key.dek, str(value), aad=line_aad(key.household_id, line_id))


def open_hidden(key: LineKey, line_id: uuid.UUID, stored: str | None) -> Decimal:
    if stored is None:
        return Decimal("0.0000")
    if not stored.startswith(PREFIX):
        raise HiddenAmountError(f"hidden amount of line {line_id} is not in the expected format")
    try:
        text = decrypt_field(key.dek, stored[len(PREFIX):], aad=line_aad(key.household_id, line_id))
        return Decimal(text).quantize(_QUANT)
    except (InvalidTag, binascii.Error, ValueError, UnicodeError, ArithmeticError):
        raise HiddenAmountError(f"hidden amount of line {line_id} could not be read") from None


async def attach_key(
    db: AsyncSession, household_id: uuid.UUID, *, source: AsyncSession | None = None
) -> None:
    """Make the household's line key available to every line loaded through this session.

    ``source`` reads the household row instead of ``db``, for callers whose row-level security
    does not show it (a nominee, an acting-as admin, a member on their first request).
    """
    row = await (source or db).execute(
        select(Household.wrapped_dek).where(Household.id == household_id)
    )
    wrapped = row.scalar_one_or_none()
    if wrapped is None:
        db.info.pop(KEY_INFO, None)
        return
    db.info[KEY_INFO] = LineKey(household_id=household_id, dek=unwrap_dek(wrapped))


def session_key(session: AsyncSession | Session | None) -> LineKey:
    info = session.info if session is not None else {}
    key = info.get(KEY_INFO)
    if key is None:
        raise HiddenAmountError("no line key on this session")
    return key


def full_lines(view: BalanceView | None):
    """SQL condition: the caller sees this line's full amount."""
    ids = None if view is None else view.full_amount_project_ids
    if ids is None:
        return true()
    if not ids:
        return false()
    return Transaction.project_id.in_(ids)
