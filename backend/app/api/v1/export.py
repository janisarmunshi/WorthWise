"""Your data: everything in the books as one JSON file, and the transactions as a CSV for a spreadsheet.

Only owners and admins can export, because it holds every project's full amounts. Vault secrets are
never included, and the household's encryption key is not part of the data.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext, require_household
from app.models.account import Account
from app.models.project import Project
from app.models.transaction import Transaction
from app.services.csv_safe import safe_text

from app.services import rate_limit

router = APIRouter(tags=["export"])


def _gate(ctx: RequestContext) -> None:
    rate_limit.hit("export", ctx.user.id)
    if ctx.support:
        # a full copy of an organisation's books never leaves through support access
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Support can't export an organisation's data")
    if not (ctx.acting_as or (ctx.member is not None and ctx.member.org_role in ("owner", "admin"))):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only owners and admins can export the data")
    # the export carries full amounts for every project
    if not ctx.sees_full_amounts(None):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="exporting needs full amounts in every project",
        )


def _plain(value: Any) -> Any:
    """JSON-friendly: dates and decimals as text."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _row(obj: Any, *skip: str) -> dict[str, Any]:
    return {c.key: _plain(getattr(obj, c.key)) for c in obj.__mapper__.column_attrs if c.key not in skip}


async def _all(ctx: RequestContext, model: Any, *where: Any):
    return (await ctx.db.execute(select(model).where(model.household_id == ctx.household_id, *where))).scalars().all()


@router.get("/export/data")
async def export_json(ctx: RequestContext = Depends(require_household)) -> Response:
    """A full backup of the books (everything except vault secrets), restorable into a new organization."""
    import json

    from app.services.backup import dump

    _gate(ctx)
    body = await dump(ctx)
    name = f"countpanda-backup-{datetime.now(UTC):%Y%m%d}.json"
    return Response(json.dumps(body, indent=1), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}"'})


MAX_BACKUP_BYTES = 50 * 1024 * 1024


@router.post("/restore")
async def restore_backup(file: UploadFile = File(...), ctx: RequestContext = Depends(require_household)) -> dict:
    """Restore a backup file into this organization, which must be new and empty (owners only)."""
    import json

    from app.services.backup import RestoreError, restore

    if ctx.nominee or ctx.member is None or ctx.member.org_role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only the owner can restore a backup")
    rate_limit.hit("export", ctx.user.id)
    raw = await file.read(MAX_BACKUP_BYTES + 1)
    if len(raw) > MAX_BACKUP_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="the backup file is too large")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="this is not a CountPanda backup file") from exc
    try:
        counts = await restore(ctx, data)
    except RestoreError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    from app.services.backup import RESTORE_NOTES

    return {"restored": counts, "notes": RESTORE_NOTES}


@router.get("/restore/possible")
async def restore_possible(ctx: RequestContext = Depends(require_household)) -> dict:
    """Whether this organization can take a restore: new and empty, and you are its owner."""
    from app.services.backup import is_empty

    owner = ctx.member is not None and ctx.member.org_role == "owner" and not ctx.nominee
    return {"possible": owner and await is_empty(ctx)}


@router.get("/export/transactions.csv")
async def export_transactions_csv(ctx: RequestContext = Depends(require_household)) -> Response:
    """One row per entry line, so the file adds up in a spreadsheet."""
    _gate(ctx)
    accounts = {a.id: a for a in await _all(ctx, Account)}
    projects = {p.id: p.name for p in await _all(ctx, Project)}
    txns = (
        await ctx.db.execute(
            select(Transaction).options(selectinload(Transaction.lines)).where(Transaction.household_id == ctx.household_id, Transaction.deleted_at.is_(None)).order_by(Transaction.date, Transaction.created_at)
        )
    ).scalars().all()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["date", "project", "status", "currency", "description", "reference", "account_code", "account", "debit", "credit", "memo"])
    for t in txns:
        for ln in t.lines:
            a = accounts.get(ln.account_id)
            w.writerow([
                t.date.isoformat(), safe_text(projects.get(t.project_id, "")), t.status.value, t.currency,
                safe_text(t.description or ""), safe_text(t.reference_no or ""), a.code if a else "", safe_text(a.name if a else ""),
                ln.amount if ln.direction.value == "debit" else "", ln.amount if ln.direction.value == "credit" else "", safe_text(ln.memo or ""),
            ])
    name = f"countpanda-transactions-{datetime.now(UTC):%Y%m%d}.csv"
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})
