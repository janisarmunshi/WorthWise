"""A normalized counterparty, so transaction rules can match/rename reliably.

``Transaction.counterparty`` (free text) still exists for display/legacy rows; new transactions
prefer ``Transaction.payee_id`` once a payee is matched or created.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Payee(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "payee"
    __table_args__ = (UniqueConstraint("household_id", "name"),)

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # The rule that auto-created this payee's rename mapping, if any (nullable: most payees are
    # created manually or from a plain first-seen transaction, not a rule).
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rule.id", ondelete="SET NULL"),
        nullable=True,
    )


class PayeeKnown(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A payee used only in projects someone can't open, which they named themselves.

    Naming it hands them the existing payee; from then on it answers like one they made, so trying
    a name again can't tell them whether it is used where they can't look.
    """

    __tablename__ = "payee_known"
    __table_args__ = (UniqueConstraint("user_id", "payee_id"),)

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)
    payee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("payee.id", ondelete="CASCADE"), nullable=False)
