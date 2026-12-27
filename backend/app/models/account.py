"""Shared chart of accounts.

Accounts are owned at the **household** level (not per project) so a transaction in any project
points at the same ``account_id`` — making consolidation a trivial ``GROUP BY account_id``.
Optional ``account_project_visibility`` restricts an account to specific projects to keep each
project's entry forms tidy.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import AccountType, NormalBalance


class Account(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "account"
    __table_args__ = (
        UniqueConstraint("household_id", "code"),
        Index(
            "uq_account_system_key",
            "household_id",
            "system_key",
            unique=True,
            postgresql_where=text("system_key IS NOT NULL"),
        ),
    )

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[AccountType] = mapped_column(
        Enum(AccountType, name="account_type"),
        nullable=False,
    )
    subtype: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # bank, card and wallet details (see ``app.schemas.account.AccountDetails``); never a full number
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # a card's statement password, sealed with the household key ("enc1:..."); never sent to a browser
    statement_password_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    # the card's statement layout (own or shared); cleared when the layout is deleted
    statement_layout_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("statement_layout.id", ondelete="SET NULL"), nullable=True
    )

    @property
    def has_statement_password(self) -> bool:
        return self.statement_password_enc is not None

    parent_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account.id", ondelete="SET NULL"),
        nullable=True,
    )
    normal_balance: Mapped[NormalBalance] = mapped_column(
        Enum(NormalBalance, name="normal_balance"),
        nullable=False,
    )
    # NULL = multi-currency account.
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    system_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Names an account the app itself posts to (services.system_accounts); NULL for the rest.
    system_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # "Cash or bank" account. Its descendants count as cash too (cash flow statement).
    is_cash: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    # Balance at account creation time. ``current_balance`` (opening_balance + net posted
    # transactions) is computed on read in app.services.ledger, never stored.
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0, nullable=False)

    # Self-referential hierarchy. ``parent`` is the many-to-one side (remote_side = id);
    # ``children`` is the one-to-many list.
    parent: Mapped[Account | None] = relationship(
        "Account",
        remote_side="Account.id",
        back_populates="children",
    )
    children: Mapped[list[Account]] = relationship(
        "Account",
        back_populates="parent",
    )


class AccountProjectVisibility(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Optional allow-list restricting an account to particular projects (empty = all projects)."""

    __tablename__ = "account_project_visibility"
    __table_args__ = (UniqueConstraint("account_id", "project_id"),)

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
