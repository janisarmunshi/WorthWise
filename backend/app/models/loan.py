"""Loans you are repaying: a fixed EMI split into principal and interest on a schedule.

``loan_installment`` rows are the amortisation schedule. They are made when the loan is added (and
again when a prepayment changes what is left), and each one is posted as a transaction on its due
date: the principal reduces the loan liability, the interest is an expense, and the EMI leaves the
paying account.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _fk(table: str, *, ondelete: str, nullable: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class Loan(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "loan"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    project_id: Mapped[uuid.UUID] = _fk("project", ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    lender: Mapped[str | None] = mapped_column(String(200), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    # the amount still owed on the first installment's month, the yearly rate (percent) and the
    # number of monthly installments left, as entered
    principal: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    annual_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4), nullable=False)
    tenure_months: Mapped[int] = mapped_column(Integer, nullable=False)
    first_due: Mapped[date] = mapped_column(Date, nullable=False)
    emi: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    # the liability the principal comes off, the expense the interest goes to, the account paid from
    loan_account_id: Mapped[uuid.UUID] = _fk("account", ondelete="RESTRICT")
    interest_account_id: Mapped[uuid.UUID] = _fk("account", ondelete="RESTRICT")
    pay_account_id: Mapped[uuid.UUID] = _fk("account", ondelete="RESTRICT")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID | None] = _fk("app_user", ondelete="SET NULL", nullable=True)


class LoanInstallment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "loan_installment"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    loan_id: Mapped[uuid.UUID] = _fk("loan", ondelete="CASCADE")
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    principal: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    interest: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    # "scheduled", "posted" (made into a transaction), or "skipped"
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="scheduled")
    transaction_id: Mapped[uuid.UUID | None] = _fk("transaction", ondelete="SET NULL", nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
