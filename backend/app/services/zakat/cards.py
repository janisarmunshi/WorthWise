"""Private Zakat cards: what one person says about one holding, account or Money lent record.

A card is shown only to its own person, and only while they can still see what it points at: the same
visibility the holdings, accounts and Money lent pages use. A card whose asset they can no longer see is
left out (it is kept, so it comes back if their access does), and its asset's name is never sent.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext
from app.api.v1.holdings import _visible as holding_visible
from app.models.account import Account
from app.models.enums import AccountType
from app.models.holding import Holding
from app.models.lending import Lending
from app.models.zakat import ZakatCard
from app.schemas.zakat import CardTarget, ZakatCardIn, ZakatCardRead

KARAT_FRACTIONS = {"24K": Decimal(1), "22K": Decimal(22) / 24, "21K": Decimal(21) / 24, "18K": Decimal(18) / 24}
UTENSIL_SILVER = Decimal("0.9")
OWNABLE_ACCOUNTS = (AccountType.asset, AccountType.liability)
METAL_KINDS = {"gold": ("gold",), "other": ("gold", "silver")}
CARD_FIELDS = ("metal", "usage", "detail", "form", "share_pct", "weight_g", "purity", "purity_fraction",
               "weight_allowance_pct", "treatment_override", "not_mine", "note")

_2 = Decimal("0.01")
_4 = Decimal("0.0001")


@dataclass
class Target:
    type: str  # holding | account | lending
    obj: Holding | Account | Lending

    @property
    def id(self) -> uuid.UUID:
        return self.obj.id

    @property
    def name(self) -> str:
        return self.obj.person if isinstance(self.obj, Lending) else self.obj.name

    def column(self) -> str:
        return f"{self.type}_id"


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "not found")


def _422(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail)


async def _hidden_accounts(ctx: RequestContext) -> set[uuid.UUID]:
    from app.services.account_visibility import hidden_account_ids

    return await hidden_account_ids(ctx)


def _sees(ctx: RequestContext, t: Target, hidden_accounts: set[uuid.UUID]) -> bool:
    if t.type == "holding":
        return holding_visible(ctx, t.obj)
    if t.type == "lending":
        return ctx.sees_item_in(t.obj.project_id)
    return t.obj.id not in hidden_accounts


async def resolve(ctx: RequestContext, holding_id=None, account_id=None, lending_id=None) -> Target:
    """The one target named, or 404 when it does not exist here or the caller cannot see it."""
    model, type_, ident = (
        (Holding, "holding", holding_id) if holding_id else
        (Account, "account", account_id) if account_id else
        (Lending, "lending", lending_id)
    )
    obj = (await ctx.db.execute(select(model).where(model.id == ident, model.household_id == ctx.household_id))).scalar_one_or_none()
    if obj is None:
        raise _not_found()
    t = Target(type_, obj)
    hidden = await _hidden_accounts(ctx) if type_ == "account" else set()
    if not _sees(ctx, t, hidden):
        raise _not_found()
    return t


async def own_card(ctx: RequestContext, t: Target) -> ZakatCard | None:
    return (await ctx.db.execute(select(ZakatCard).where(
        ZakatCard.household_id == ctx.household_id, ZakatCard.user_id == ctx.user.id,
        getattr(ZakatCard, t.column()) == t.id,
    ))).scalar_one_or_none()


async def visible_cards(ctx: RequestContext) -> list[tuple[ZakatCard, Target]]:
    cards = list((await ctx.db.execute(select(ZakatCard).where(
        ZakatCard.household_id == ctx.household_id, ZakatCard.user_id == ctx.user.id,
    ).order_by(ZakatCard.created_at))).scalars())
    if not cards:
        return []
    found: dict[uuid.UUID, Target] = {}
    for model, type_, col in ((Holding, "holding", "holding_id"), (Account, "account", "account_id"), (Lending, "lending", "lending_id")):
        ids = {getattr(c, col) for c in cards if getattr(c, col)}
        if ids:
            for obj in (await ctx.db.execute(select(model).where(model.id.in_(ids)))).scalars():
                found[obj.id] = Target(type_, obj)
    hidden = await _hidden_accounts(ctx) if any(c.account_id for c in cards) else set()
    out = []
    for c in cards:
        t = found.get(c.holding_id or c.account_id or c.lending_id)
        if t is not None and _sees(ctx, t, hidden):
            out.append((c, t))
    return out


def checked_values(body: ZakatCardIn, t: Target) -> dict:
    """The card's stored values from what was sent, or 422 naming what does not fit this asset."""
    metal = body.metal
    if t.type == "holding" and t.obj.kind in METAL_KINDS:
        allowed = METAL_KINDS[t.obj.kind]
        if t.obj.kind == "gold" and metal is None:
            metal = "gold"
        if metal is not None and metal not in allowed:
            raise _422(f"a {t.obj.kind} holding can be {' or '.join(allowed)} here")
    elif metal is not None:
        raise _422("only gold and 'other' holdings can be gold or silver")
    if t.type == "account" and t.obj.type not in OWNABLE_ACCOUNTS:
        raise _422("choose a bank, cash, asset or debt account")

    weight, purity, fraction, form = body.weight_g, body.purity, body.purity_fraction, body.form
    if metal is None:
        if weight is not None or purity is not None or fraction is not None or form is not None or body.weight_allowance_pct:
            raise _422("weight, purity, form and weight allowance are only for gold or silver")
    elif purity == "other":
        if fraction is None:
            raise _422("give the purity as a fraction, for example 0.585")
    elif purity is not None:
        fraction = KARAT_FRACTIONS[purity]
    elif form == "utensil" and metal == "silver":
        fraction = UTENSIL_SILVER
    elif fraction is not None:
        raise _422("choose purity 'other' to give your own fraction")

    return {
        "metal": metal, "usage": body.usage, "detail": body.detail, "form": form,
        "share_pct": body.share_pct.quantize(_2),
        "weight_g": weight.quantize(_4) if weight is not None else None,
        "purity": purity,
        "purity_fraction": fraction.quantize(_4) if fraction is not None else None,
        "weight_allowance_pct": body.weight_allowance_pct.quantize(_2),
        "treatment_override": body.treatment_override, "not_mine": body.not_mine,
        "note": body.note.strip() if body.note and body.note.strip() else None,
    }


def snapshot(card: ZakatCard) -> dict:
    """A JSON-safe copy for the person's audit trail (numbers as text at their stored scale)."""
    out: dict = {}
    for f in CARD_FIELDS:
        v = getattr(card, f)
        out[f] = str(v) if isinstance(v, Decimal) else v
    for col in ("holding_id", "account_id", "lending_id"):
        v = getattr(card, col)
        if v is not None:
            out[col] = str(v)
    return out


def to_read(card: ZakatCard, t: Target) -> ZakatCardRead:
    return ZakatCardRead(
        id=card.id, target=CardTarget(type=t.type, id=t.id, name=t.name),
        **{f: getattr(card, f) for f in CARD_FIELDS},
        confirmed_at=card.confirmed_at, updated_at=card.updated_at,
    )


def now() -> datetime:
    return datetime.now(UTC)
