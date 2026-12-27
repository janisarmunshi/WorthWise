"""Shared chart of accounts (household-scoped)."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date
from decimal import Decimal

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import RequestContext, require_household, require_permission
from app.db.seed import COA_ADDONS
from app.models.account import Account
from app.models.currency import Currency
from app.models.enums import AccountType, TransactionStatus
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.schemas.account import AccountCreate, AccountRead, AccountUpdate, StatementPasswordIn, details_json
from app.schemas.statement_layout import CardLayoutIn
from app.services import statement_password
from app.schemas.ledger import LedgerResponse
from app.services.account_visibility import hidden_account_ids
from app.services.account_codes import (
    DEFAULT_NORMAL_BALANCE,
    SERIES_BY_TYPE,
    next_child_code,
    next_top_level_code,
)
from app.services.balances import (
    compute_balances_by_currency,
    compute_opening_amounts,
    rollup,
)
from app.services.headings import ADVANCE_PAID, ADVANCE_RECEIVED, CURRENCY_EXCHANGE, EXCHANGE_GAIN_LOSS, heading_ids

# accounts the app posts to itself: no sub-accounts, no fixed currency
_APP_ACCOUNTS = (CURRENCY_EXCHANGE, EXCHANGE_GAIN_LOSS, ADVANCE_RECEIVED, ADVANCE_PAID)
from app.services.csv_safe import safe_text
from app.services.currencies import assert_known_currency, household_settings
from app.services.ledger_view import account_ledger, descendant_ids
from app.services.rates import load_rate_book
from app.services.opening import (
    find_opening_equity_account,
    live_opening_entries,
    opening_entries,
    set_opening_balance,
)

router = APIRouter(tags=["accounts"])


async def _get_owned_account(ctx: RequestContext, account_id: uuid.UUID) -> Account:
    result = await ctx.db.execute(
        select(Account).where(
            Account.id == account_id,
            Account.household_id == ctx.household_id,
        )
    )
    account = result.scalar_one_or_none()
    if account is None or account.id in await hidden_account_ids(ctx):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="account not found")
    return account


async def _assert_valid_parent(
    ctx: RequestContext,
    *,
    parent_account_id: uuid.UUID | None,
    self_id: uuid.UUID | None,
) -> Account | None:
    """Reject a parent from another household, or one that would create a cycle."""
    if parent_account_id is None:
        return None

    result = await ctx.db.execute(
        select(Account).where(Account.id == parent_account_id)
    )
    parent = result.scalar_one_or_none()
    if (
        parent is None
        or parent.household_id != ctx.household_id
        or parent.id in await hidden_account_ids(ctx)
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid parent_account_id")
    if parent.system_key in _APP_ACCOUNTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"'{parent.name}' cannot have sub-accounts",
        )

    # Walk up from the proposed parent; if we hit self_id, it's a cycle.
    if self_id is not None:
        cursor: Account | None = parent
        seen: set[uuid.UUID] = set()
        while cursor is not None:
            if cursor.id == self_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="parent_account_id would create a cycle",
                )
            if cursor.id in seen:
                break  # defensive: shouldn't happen with valid data
            seen.add(cursor.id)
            if cursor.parent_account_id is None:
                break
            result = await ctx.db.execute(
                select(Account).where(Account.id == cursor.parent_account_id)
            )
            cursor = result.scalar_one_or_none()
    return parent


async def _visible_balances(ctx: RequestContext, accounts: list[Account]) -> dict[uuid.UUID, dict]:
    """The balance fields of ``AccountRead`` for each account, in the caller's view.

    A heading's figure is its own plus all descendants'. Currencies are never added: several are
    converted to the reader's currency at today's rates, or not shown at all.
    """
    tree = list(
        (await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id)))
        .scalars()
        .all()
    )
    own = await compute_balances_by_currency(
        ctx.db, household_id=ctx.household_id, accounts=tree, view=await ctx.balance_view()
    )
    by_currency = {
        currency: rollup(tree, {a: held[currency] for a, held in own.items() if currency in held})
        for currency in {c for held in own.values() for c in held}
    }
    book = None
    reader = None
    out: dict[uuid.UUID, dict] = {}
    for account in accounts:
        used = _currencies_under(tree, own, account.id)
        if len(used) <= 1:
            currency = next(iter(used), None)
            value = by_currency[currency][account.id] if currency else Decimal("0")
            out[account.id] = {
                "current_balance": value,
                "balance_currency": currency or account.currency,
            }
            continue
        if book is None:
            book = await load_rate_book(ctx.db, ctx.household_id)
            reader = (ctx.member.report_currency if ctx.member else None) or (
                await household_settings(ctx.db, ctx.household_id)
            ).base_currency
        total: Decimal | None = Decimal("0")
        for currency in used:
            amount = by_currency[currency][account.id]
            rate = book.lookup(currency, reader, date.today()) if reader else None
            if amount and rate is None:
                total = None
                break
            total += amount * (rate or 0)
        out[account.id] = {
            "current_balance": total,
            "balance_currency": reader if total is not None else None,
            "balance_approx": total is not None,
            "balance_mixed": total is None,
        }
    return out


def _currencies_under(tree: list[Account], own: dict, account_id: uuid.UUID) -> set[str]:
    return {c for a in descendant_ids(tree, account_id) for c in own.get(a, {})}


async def _opening_amounts(ctx: RequestContext, accounts: list[Account]) -> dict[uuid.UUID, Decimal]:
    """Each account's opening balance from its current opening entry (one grouped query)."""
    equity = await find_opening_equity_account(ctx.db, household_id=ctx.household_id)
    return await compute_opening_amounts(
        ctx.db,
        household_id=ctx.household_id,
        accounts=accounts,
        equity_account_id=equity.id if equity is not None else None,
        view=await ctx.balance_view(),
    )


async def _read_account(ctx: RequestContext, account: Account) -> AccountRead:
    balances = await _visible_balances(ctx, [account])
    read = AccountRead.model_validate(account).model_copy(update=balances[account.id])
    read.opening_balance = (await _opening_amounts(ctx, [account])).get(account.id, Decimal("0"))
    read.is_heading = account.id in await heading_ids(ctx.db, household_id=ctx.household_id)
    read.code = ctx.shown_code(account.code)
    return read


@router.get("/accounts", response_model=list[AccountRead])
async def list_accounts(
    active_only: bool = True,
    ctx: RequestContext = Depends(require_household),
) -> list[AccountRead]:
    stmt = select(Account).where(Account.household_id == ctx.household_id)
    if active_only:
        stmt = stmt.where(Account.is_active.is_(True))
    stmt = stmt.order_by(Account.code)
    result = await ctx.db.execute(stmt)
    hidden = await hidden_account_ids(ctx)
    accounts = [a for a in result.scalars().all() if a.id not in hidden]
    if not ctx.sees_all_projects:
        # they see no codes, and code order would give hidden accounts away
        accounts.sort(key=lambda a: (a.name.casefold(), a.code))

    balances = await _visible_balances(ctx, accounts)
    openings = await _opening_amounts(ctx, accounts)
    headings = await heading_ids(ctx.db, household_id=ctx.household_id)
    out = []
    for a in accounts:
        read = AccountRead.model_validate(a).model_copy(update=balances[a.id])
        read.opening_balance = openings.get(a.id, Decimal("0"))
        read.is_heading = a.id in headings
        read.code = ctx.shown_code(a.code)
        out.append(read)
    return out


def _csv_money(value: Decimal, places: int) -> str:
    return f"{value:.{places}f}"


LEDGER_CSV_COLUMNS = [
    "Date", "Project", "Description", "Payee", "Reference", "Account", "Other accounts",
    "Debit", "Credit", "Balance",
]


@router.get("/accounts/{account_id}/ledger", response_model=LedgerResponse)
async def get_account_ledger(
    account_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    project_id: list[uuid.UUID] = Query(default=[]),
    include_children: bool = True,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    format: str | None = Query(default=None, pattern="^csv$"),
    ctx: RequestContext = Depends(require_household),
):
    account = await _get_owned_account(ctx, account_id)
    ids = {account.id}
    if include_children:
        tree = list(
            (await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id)))
            .scalars()
            .all()
        )
        ids = descendant_ids(tree, account.id)
    as_csv = format == "csv"
    if as_csv and ctx.support:
        # support reads a ledger on screen; a download is close to a copy of the books, refused like the export
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Support can't download an account's ledger")
    data = await account_ledger(
        ctx.db,
        household_id=ctx.household_id,
        account_ids=ids,
        view=await ctx.balance_view(),
        date_from=date_from,
        date_to=date_to,
        project_ids=project_id,
        limit=None if as_csv else limit,  # an export is the whole range, not one page
        offset=0 if as_csv else offset,
    )
    if as_csv:
        names = dict(
            (await ctx.db.execute(select(Project.id, Project.name).where(Project.household_id == ctx.household_id))).all()
        )
        decimals = dict((await ctx.db.execute(select(Currency.code, Currency.decimals))).all())
        out = io.StringIO()
        writer = csv.writer(out)
        extra = ["Currency"] if data.mixed_currencies else []
        writer.writerow(LEDGER_CSV_COLUMNS + extra)
        for e in data.entries:
            places = decimals.get(e.currency, 2)
            writer.writerow([
                e.date.isoformat(),
                *(safe_text(v) for v in (
                    names.get(e.project_id, ""), e.description or "", e.payee_name or "",
                    e.reference_no or "", e.account_name, e.other_accounts,
                )),
                _csv_money(e.debit, places),
                _csv_money(e.credit, places),
                "" if e.balance is None else _csv_money(e.balance, places),
                *([e.currency] if data.mixed_currencies else []),
            ])
        return StreamingResponse(
            iter([out.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{_ledger_file_name(ctx, account)}"'},
        )
    return LedgerResponse(
        account=await _read_account(ctx, account),
        opening_balance=data.opening_balance,
        closing_balance=data.closing_balance,
        total_debit=data.total_debit,
        total_credit=data.total_credit,
        currency=data.currency,
        mixed_currencies=data.mixed_currencies,
        total_entries=data.total_entries,
        entries=data.entries,
    )


async def _assert_no_other_currency(ctx: RequestContext, account: Account, currency: str) -> None:
    """An account cannot be fixed to a currency its posted entries don't use."""
    other = (
        await ctx.db.execute(
            select(Transaction.currency)
            .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
            .where(
                TransactionLine.account_id == account.id,
                Transaction.household_id == ctx.household_id,
                Transaction.status == TransactionStatus.posted,
                Transaction.deleted_at.is_(None),
                Transaction.currency != currency,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if other is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"this account has entries in {other}; it cannot be fixed to {currency}",
        )


def _assert_can_be_cash(type_: AccountType) -> None:
    """Assets: cash or bank. Liabilities: a card or overdraft, i.e. a payment account that
    auditors may not post to; only assets count as cash in reports."""
    if type_ not in (AccountType.asset, AccountType.liability):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="only an asset (cash or bank) or a liability (card or overdraft) can be a payment account",
        )


UNDER_CODES = {"loans": "2200", "loan_interest": "5700"}  # standard chart headings (db/seed.py)


async def _standard_heading(ctx: RequestContext, code: str) -> Account | None:
    """The standard heading with ``code``, if it is still there and the caller may use it."""
    found = (
        await ctx.db.execute(
            select(Account).where(Account.household_id == ctx.household_id, Account.code == code, Account.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if found is None or found.id in await hidden_account_ids(ctx) or found.system_key in (CURRENCY_EXCHANGE, EXCHANGE_GAIN_LOSS):
        return None
    return found


def _ledger_file_name(ctx: RequestContext, account: Account) -> str:
    code = ctx.shown_code(account.code)
    return f"ledger-{code}.csv" if code else "ledger.csv"


async def _household_codes(ctx: RequestContext) -> set[str]:
    """Every code in the household, inactive accounts included."""
    result = await ctx.db.execute(
        select(Account.code).where(Account.household_id == ctx.household_id)
    )
    return set(result.scalars().all())


def _suggest_code(parent: Account | None, type_: AccountType | None, used: set[str]) -> str:
    if parent is not None:
        return next_child_code(parent.code, used)
    assert type_ is not None
    return next_top_level_code(SERIES_BY_TYPE[type_], used)


class TemplateBody(BaseModel):
    template: Literal["personal", "family", "business"]


@router.post("/accounts/apply-template")
async def apply_chart_template(
    body: TemplateBody,
    ctx: RequestContext = Depends(require_permission("project.manage")),
) -> dict[str, int]:
    """Add a template's accounts to the chart (by code; what exists is left alone)."""
    if not ctx.sees_all_projects:
        # the created/skipped counts would show which template codes are taken
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="adding a chart template needs access to every project")
    wanted = COA_ADDONS.get(body.template, [])
    existing = {
        a.code: a
        for a in (await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id)))
        .scalars()
        .all()
    }
    created = skipped = 0
    for code, name, type_, normal, parent_code in wanted:
        parent = existing.get(parent_code) if parent_code else None
        if code in existing or (parent_code and parent is None):
            skipped += 1
            continue
        account = Account(
            household_id=ctx.household_id, code=code, name=name, type=type_,
            normal_balance=normal, currency=None, parent_account_id=parent.id if parent else None,
        )
        ctx.db.add(account)
        await ctx.db.flush()
        existing[code] = account
        created += 1
    return {"created": created, "skipped": skipped}


@router.get("/accounts/next-code")
async def preview_next_code(
    parent_account_id: uuid.UUID | None = None,
    type: AccountType | None = None,
    ctx: RequestContext = Depends(require_permission("account.manage")),
) -> dict[str, str]:
    parent = await _assert_valid_parent(ctx, parent_account_id=parent_account_id, self_id=None)
    if parent is None and type is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="parent_account_id or type is required",
        )
    if not ctx.sees_all_projects:
        return {"code": ""}  # chosen when the account is saved; see shown_code
    return {"code": _suggest_code(parent, type, await _household_codes(ctx))}


_MAX_CODE_ATTEMPTS = 3


@router.post("/accounts", response_model=AccountRead, status_code=status.HTTP_201_CREATED)
async def create_account(
    payload: AccountCreate,
    ctx: RequestContext = Depends(require_permission("account.manage")),
) -> AccountRead:
    parent = await _assert_valid_parent(ctx, parent_account_id=payload.parent_account_id, self_id=None)
    if payload.under is not None:
        parent = await _standard_heading(ctx, UNDER_CODES[payload.under])
    if parent is not None:
        type_, normal_balance = parent.type, parent.normal_balance
    else:
        type_ = payload.type
        assert type_ is not None  # enforced by AccountCreate
        normal_balance = payload.normal_balance or DEFAULT_NORMAL_BALANCE[type_]

    used = await _household_codes(ctx)
    user_code = payload.code
    if user_code is not None and not ctx.sees_all_projects:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="only people who can open every project can choose an account code; leave it out and one is chosen for you",
        )
    if user_code is not None and user_code in used:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"account code '{user_code}' already exists",
        )

    currency = (
        await assert_known_currency(ctx.db, payload.currency) if payload.currency else None
    )
    if payload.is_cash:
        _assert_can_be_cash(type_)
    for attempt in range(_MAX_CODE_ATTEMPTS):
        code = user_code or _suggest_code(parent, type_, used)
        account = Account(
            household_id=ctx.household_id,
            code=code,
            name=payload.name,
            type=type_,
            subtype=payload.subtype,
            details=details_json(payload.details),
            parent_account_id=parent.id if parent is not None else None,
            normal_balance=normal_balance,
            currency=currency,
            is_cash=payload.is_cash,
        )
        try:
            # Savepoint: a lost race must not poison the request transaction.
            async with ctx.db.begin_nested():
                ctx.db.add(account)
                await ctx.db.flush()
            break
        except IntegrityError:
            if user_code is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"account code '{user_code}' already exists",
                ) from None
            if attempt == _MAX_CODE_ATTEMPTS - 1:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="could not allocate an account code, please retry",
                ) from None
            used = await _household_codes(ctx)
    if payload.opening_balance != 0:
        await set_opening_balance(
            ctx,
            account,
            payload.opening_balance,
            as_of=payload.opening_as_of,
            project_id=payload.opening_project_id,
        )
    # A brand-new account's only entry is its opening entry: current_balance == opening_balance.
    return await _read_account(ctx, account)


_OPENING_FIELDS = ("opening_balance", "opening_as_of", "opening_project_id")


async def _apply_opening_change(ctx: RequestContext, account: Account, fields: dict) -> None:
    """Replace the opening entry only when the amount, date or project actually changes (the
    edit form re-sends an unchanged ``opening_balance`` on every save).

    The comparison uses the amount the caller can see: a member without access to the opening
    entry's project is shown 0 (spec 9.1) and re-sends 0 on a plain rename.
    """
    entries = live_opening_entries(
        await opening_entries(ctx.db, household_id=ctx.household_id, account_id=account.id)
    )
    old = entries[0] if len(entries) == 1 else None
    current = (await _opening_amounts(ctx, [account])).get(account.id, Decimal("0"))
    amount = fields.get("opening_balance")
    if amount is None:
        amount = current
    as_of = fields.get("opening_as_of")
    project_id = fields.get("opening_project_id")
    changed = amount != current or (
        old is not None
        and (
            (as_of is not None and as_of != old.date)
            or (project_id is not None and project_id != old.project_id)
        )
    )
    if changed:
        await set_opening_balance(ctx, account, amount, as_of=as_of, project_id=project_id)


async def _card_for_password(ctx: RequestContext, account_id: uuid.UUID) -> Account:
    account = await _get_owned_account(ctx, account_id)
    if not statement_password.is_card(account):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="a statement password can be saved only on a credit card account",
        )
    return account


@router.put("/accounts/{account_id}/statement-password", response_model=AccountRead)
async def save_statement_password(
    account_id: uuid.UUID,
    payload: StatementPasswordIn,
    ctx: RequestContext = Depends(require_permission("account.manage")),
) -> AccountRead:
    """Save (or replace) the password that opens this card's PDF statements. It is never shown again."""
    account = await _card_for_password(ctx, account_id)
    await statement_password.save(ctx, account, payload.password)
    await ctx.db.flush()
    return await _read_account(ctx, account)


@router.put("/accounts/{account_id}/statement-layout", response_model=AccountRead)
async def set_statement_layout(
    account_id: uuid.UUID,
    payload: CardLayoutIn,
    ctx: RequestContext = Depends(require_permission("account.manage")),
) -> AccountRead:
    """Choose the layout this card's PDF statements are checked with (own or shared), or none."""
    from app.api.v1.statement_layouts import find_usable

    account = await _get_owned_account(ctx, account_id)
    if not statement_password.is_card(account):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="a statement layout is set only on a credit card account"
        )
    if payload.layout_id is not None and await find_usable(ctx, payload.layout_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="layout not found")
    account.statement_layout_id = payload.layout_id
    await ctx.db.flush()
    return await _read_account(ctx, account)


@router.delete("/accounts/{account_id}/statement-password", response_model=AccountRead)
async def remove_statement_password(
    account_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("account.manage")),
) -> AccountRead:
    account = await _card_for_password(ctx, account_id)
    statement_password.remove(ctx, account)
    await ctx.db.flush()
    return await _read_account(ctx, account)


@router.patch("/accounts/{account_id}", response_model=AccountRead)
async def update_account(
    account_id: uuid.UUID,
    payload: AccountUpdate,
    ctx: RequestContext = Depends(require_permission("account.manage")),
) -> AccountRead:
    account = await _get_owned_account(ctx, account_id)
    data = payload.model_dump(exclude_unset=True)
    opening = {k: data.pop(k) for k in _OPENING_FIELDS if k in data}

    # The edit form re-sends every field, so only an actual change is refused.
    if account.system_locked:
        if "parent_account_id" in data and data["parent_account_id"] != account.parent_account_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="system accounts cannot be reparented",
            )
        if data.get("name") is not None and data["name"] != account.name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="system accounts cannot be renamed",
            )
        if data.get("is_active") is False and account.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="system accounts cannot be deactivated",
            )
    if (
        account.system_key in _APP_ACCOUNTS
        and data.get("currency") is not None
        and data["currency"] != account.currency
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="transfers between currencies use this account, so it must hold every currency",
        )
    if data.get("is_cash"):
        _assert_can_be_cash(account.type)
    elif "is_cash" in data and data["is_cash"] is None:
        data.pop("is_cash")
    if "parent_account_id" in data:
        await _assert_valid_parent(ctx, parent_account_id=data["parent_account_id"], self_id=account.id)
    if data.get("currency"):
        data["currency"] = await assert_known_currency(ctx.db, data["currency"])
        if data["currency"] != account.currency:
            await _assert_no_other_currency(ctx, account, data["currency"])

    if opening:
        await _apply_opening_change(ctx, account, opening)

    headings = await heading_ids(ctx.db, household_id=ctx.household_id)
    if data.get("is_active") is False and account.is_active:
        if account.id in headings:
            active_child = (
                await ctx.db.execute(
                    select(Account.id)
                    .where(
                        Account.parent_account_id == account.id,
                        Account.household_id == ctx.household_id,
                        Account.is_active.is_(True),
                    )
                    .limit(1)
                )
            ).first()
            if active_child is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="cannot deactivate an account with active sub-accounts",
                )
        current = await compute_balances_by_currency(
            ctx.db, household_id=ctx.household_id, accounts=[account]
        )
        if any(current.get(account.id, {}).values()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="cannot deactivate an account with a non-zero balance",
            )

    if "details" in data:
        data["details"] = details_json(payload.details)
    for field, value in data.items():
        setattr(account, field, value)
    await ctx.db.flush()

    # Reparenting may change heading status, so ``_read_account`` recomputes it.
    return await _read_account(ctx, account)
