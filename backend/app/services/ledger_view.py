"""Per-account ledger: posted entries with a running balance, in the caller's visible amounts.

Every figure (opening, each entry, running balance, totals, closing) is built from the same
visible amounts the chart balances use (primary amounts in SQL, plus the decrypted hidden parts of
lines whose full amount the caller sees), so a restricted caller can never subtract their way to a
hidden figure. ``restricted`` only says the caller sees primary amounts on that project.
"""

from __future__ import annotations

import uuid
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.account import Account
from app.models.enums import EntryDirection, NormalBalance, TransactionStatus
from app.models.payee import Payee
from app.models.transaction import Transaction, TransactionLine
from app.schemas.ledger import LedgerEntry
from app.services.balances import BalanceView, is_restricted, view_conditions
from app.services.hidden_amounts import full_lines, open_hidden, sees_no_hidden, session_key

ZERO = Decimal("0")


def descendant_ids(accounts: list[Account], root_id: uuid.UUID) -> set[uuid.UUID]:
    """``root_id`` plus every account below it (inactive included)."""
    children: dict[uuid.UUID, list[uuid.UUID]] = {}
    for a in accounts:
        if a.parent_account_id is not None:
            children.setdefault(a.parent_account_id, []).append(a.id)
    out: set[uuid.UUID] = set()
    stack = [root_id]
    while stack:
        current = stack.pop()
        if current not in out:
            out.add(current)
            stack.extend(children.get(current, []))
    return out


async def _hidden_lines(db: AsyncSession, joined, base: list, date_from, date_to, view):
    """``[(order key, date, is debit, sign, hidden part)]`` in ledger order, for every line the
    opening or the range covers whose full amount the caller sees. The sign turns a part into
    movement on the line's own account in its normal direction."""
    if sees_no_hidden(view):
        return []
    conditions = [*base, TransactionLine.hidden_enc.is_not(None), full_lines(view)]
    if date_to is not None:
        before = Transaction.date < date_from if date_from is not None else None
        in_or_before = Transaction.date <= date_to
        conditions.append(in_or_before if before is None else (before | in_or_before))
    order = (
        Transaction.date,
        Transaction.created_at,
        Transaction.id,
        TransactionLine.sort_order,
        TransactionLine.id,
    )
    rows = (
        await db.execute(
            joined(
                select(
                    *order,
                    TransactionLine.direction,
                    Account.normal_balance,
                    TransactionLine.hidden_enc,
                )
            )
            .where(*conditions)
            .order_by(*order)
        )
    ).all()
    if not rows:
        return []
    key = session_key(db)
    out = []
    for r in rows:
        is_debit = r[5] is EntryDirection.debit
        sign = 1 if is_debit == (r[6] is NormalBalance.debit) else -1
        out.append((tuple(r[:5]), r[0], is_debit, sign, open_hidden(key, r[4], r[7])))
    return out


@dataclass
class LedgerData:
    #: balances and totals are ``None`` when the entries are in more than one currency
    opening_balance: Decimal | None
    closing_balance: Decimal | None
    total_debit: Decimal | None
    total_credit: Decimal | None
    total_entries: int
    entries: list[LedgerEntry]
    currency: str | None = None
    mixed_currencies: bool = False


async def account_ledger(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    account_ids: set[uuid.UUID],
    view: BalanceView | None,
    date_from: date | None = None,
    date_to: date | None = None,
    project_ids: list[uuid.UUID] | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> LedgerData:
    amount = TransactionLine.primary_amount
    debit_side = TransactionLine.direction == EntryDirection.debit
    # Movement on the line's own account in its normal direction.
    natural = debit_side == (Account.normal_balance == NormalBalance.debit)
    signed = case((natural, amount), else_=-amount)

    base = [
        Transaction.household_id == household_id,
        Transaction.status == TransactionStatus.posted,
        Transaction.deleted_at.is_(None),
        TransactionLine.account_id.in_(account_ids),
        *view_conditions(view),  # project-limited callers; the filter below can only narrow it
    ]
    if project_ids:
        base.append(Transaction.project_id.in_(project_ids))

    def joined(stmt):
        return (
            stmt.select_from(TransactionLine)
            .join(Transaction, Transaction.id == TransactionLine.transaction_id)
            .join(Account, Account.id == TransactionLine.account_id)
        )

    # every line the figures are built from, the opening balance's included
    up_to = list(base) if date_to is None else [*base, Transaction.date <= date_to]
    currencies = (
        (await db.execute(joined(select(Transaction.currency)).where(*up_to).distinct()))
        .scalars()
        .all()
    )
    mixed = len(currencies) > 1

    opening = ZERO
    if date_from is not None:
        opening = (
            await db.execute(
                joined(select(func.coalesce(func.sum(signed), 0))).where(
                    *base, Transaction.date < date_from
                )
            )
        ).scalar_one()

    in_range = list(base)
    if date_from is not None:
        in_range.append(Transaction.date >= date_from)
    if date_to is not None:
        in_range.append(Transaction.date <= date_to)

    total_debit, total_credit, movement, total_entries = (
        await db.execute(
            joined(
                select(
                    func.coalesce(func.sum(case((debit_side, amount), else_=0)), 0),
                    func.coalesce(func.sum(case((debit_side, 0), else_=amount)), 0),
                    func.coalesce(func.sum(signed), 0),
                    func.count(),
                )
            ).where(*in_range)
        )
    ).one()

    # Hidden parts the caller may see, in ledger order: added to the opening, the totals, each
    # entry and the running balance on top of the primary-only SQL figures.
    sql_opening = opening
    hidden_opening = ZERO
    in_range_keys: list[tuple] = []  # sorted: fetched in ledger order
    prefix = [ZERO]  # prefix[i]: signed hidden movement of the first i in-range hidden lines
    own_hidden: dict[uuid.UUID, Decimal] = {}
    for key, day, is_debit, sign, value in await _hidden_lines(
        db, joined, base, date_from, date_to, view
    ):
        if date_from is not None and day < date_from:
            hidden_opening += sign * value
            continue
        in_range_keys.append(key)
        prefix.append(prefix[-1] + sign * value)
        own_hidden[key[-1]] = value
        if is_debit:
            total_debit += value
        else:
            total_credit += value
        movement += sign * value
    opening = sql_opening + hidden_opening

    other = aliased(TransactionLine)
    other_acc = aliased(Account)
    others = (
        select(
            func.count(func.distinct(other_acc.id)).label("n"),
            func.string_agg(func.distinct(other_acc.name), literal(", ")).label("names"),
        )
        .select_from(other)
        .join(other_acc, other_acc.id == other.account_id)
        .where(
            other.transaction_id == Transaction.id,
            other.account_id != TransactionLine.account_id,
        )
        .correlate(Transaction, TransactionLine)
        .lateral("others")
    )

    order = (
        Transaction.date,
        Transaction.created_at,
        Transaction.id,
        TransactionLine.sort_order,
        TransactionLine.id,
    )
    stmt = (
        joined(
            select(
                Transaction.id,
                Transaction.date,
                Transaction.project_id,
                Transaction.description,
                func.coalesce(Payee.name, Transaction.counterparty),
                Transaction.reference_no,
                Account.id,
                Account.name,
                others.c.n,
                others.c.names,
                case((debit_side, amount), else_=0),
                case((debit_side, 0), else_=amount),
                func.sum(signed).over(order_by=order) + sql_opening,
                Transaction.reversal_of_id.is_not(None),
                Transaction.replaces_id.is_not(None),
                Transaction.is_opening,
                is_restricted(view),
                Transaction.currency,
                *order,
                TransactionLine.direction,
            )
        )
        .outerjoin(Payee, Payee.id == Transaction.payee_id)
        .join(others, literal(True))
        .where(*in_range)
        .order_by(*order)
        .offset(offset)
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    entries = []
    for r in (await db.execute(stmt)).all():
        key = tuple(r[18:23])
        debit, credit = r[10], r[11]
        extra = own_hidden.get(key[-1])
        if extra is not None:
            if r[23] is EntryDirection.debit:
                debit += extra
            else:
                credit += extra
        balance = r[12] + hidden_opening + prefix[bisect_right(in_range_keys, key)]
        entries.append(
            LedgerEntry(
                transaction_id=r[0],
                date=r[1],
                project_id=r[2],
                description=r[3],
                payee_name=r[4],
                reference_no=r[5],
                account_id=r[6],
                account_name=r[7],
                other_accounts="Split" if r[8] > 1 else (r[9] or ""),
                debit=debit,
                credit=credit,
                balance=None if mixed else balance,
                currency=r[17],
                is_reversal=r[13],
                is_replacement=r[14],
                is_opening=r[15],
                restricted=r[16],
            )
        )
    # amounts in different currencies are never added: no totals, no running balance
    return LedgerData(
        opening_balance=None if mixed else opening,
        closing_balance=None if mixed else opening + movement,
        total_debit=None if mixed else total_debit,
        total_credit=None if mixed else total_credit,
        total_entries=total_entries,
        entries=entries,
        currency=currencies[0] if len(currencies) == 1 else None,
        mixed_currencies=mixed,
    )
