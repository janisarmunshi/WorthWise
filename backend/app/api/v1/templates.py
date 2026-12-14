"""Reusable transaction templates (household-scoped named line sets)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_permission
from app.models.account import Account
from app.models.project import Project
from app.models.transaction_template import TransactionTemplate
from app.schemas.template import TemplateIn, TemplateLine, TemplateRead, TemplateUpdate
from app.services.headings import assert_posting_accounts
from app.services.txn_lifecycle import validate_payee

router = APIRouter(tags=["templates"])


async def _get(ctx: RequestContext, template_id: uuid.UUID) -> TransactionTemplate:
    tpl = (
        await ctx.db.execute(
            select(TransactionTemplate).where(
                TransactionTemplate.id == template_id,
                TransactionTemplate.household_id == ctx.household_id,
            )
        )
    ).scalar_one_or_none()
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="template not found")
    return tpl


async def _check_project(ctx: RequestContext, project_id: uuid.UUID | None) -> None:
    if project_id is None:
        return
    found = (
        await ctx.db.execute(
            select(Project.id).where(
                Project.id == project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if found is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    ctx.require_project_write(project_id)


async def _check_lines(ctx: RequestContext, lines: list[TemplateLine]) -> None:
    ids = {ln.account_id for ln in lines}
    found = set(
        (
            await ctx.db.execute(
                select(Account.id).where(
                    Account.id.in_(ids), Account.household_id == ctx.household_id
                )
            )
        )
        .scalars()
        .all()
    )
    if ids - found:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unknown account ids: {sorted(str(m) for m in ids - found)}",
        )
    await assert_posting_accounts(ctx.db, household_id=ctx.household_id, account_ids=ids)


def _dump_lines(lines: list[TemplateLine]) -> list[dict]:
    return [ln.model_dump(mode="json") for ln in lines]


AMOUNTS_REFUSED = "templates can store amounts only for projects where you see full amounts"
HIDDEN_TEMPLATE = (
    "this template has amounts you can't see; ask someone with full access to change it"
)


def _check_amounts(
    ctx: RequestContext, project_id: uuid.UUID | None, lines: list[TemplateLine]
) -> None:
    """A template amount may be a split's full amount, so only full-amount callers store one."""
    if any(ln.amount is not None for ln in lines) and not ctx.sees_full_amounts(project_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=AMOUNTS_REFUSED
        )


def _read(ctx: RequestContext, tpl: TransactionTemplate) -> TemplateRead:
    """Template DTO with amounts stripped for callers who don't see full amounts on its project."""
    out = TemplateRead.model_validate(tpl)
    if not ctx.sees_full_amounts(tpl.project_id):
        out.lines = [ln.model_copy(update={"amount": None}) for ln in out.lines]
    return out


@router.get("/templates", response_model=list[TemplateRead])
async def list_templates(
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> list[TemplateRead]:
    rows = (
        await ctx.db.execute(
            select(TransactionTemplate)
            .where(TransactionTemplate.household_id == ctx.household_id)
            .order_by(TransactionTemplate.name, TransactionTemplate.id)
        )
    ).scalars().all()
    # A project-bound template is only listed to members who can see that project.
    return [
        _read(ctx, t)
        for t in rows
        if (ctx.sees_org_wide if t.project_id is None else ctx.can_access_project(t.project_id))
    ]


@router.post("/templates", response_model=TemplateRead, status_code=status.HTTP_201_CREATED)
async def create_template(
    payload: TemplateIn,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> TemplateRead:
    await _check_project(ctx, payload.project_id)
    await validate_payee(ctx, payload.payee_id)
    await _check_lines(ctx, payload.lines)
    _check_amounts(ctx, payload.project_id, payload.lines)
    tpl = TransactionTemplate(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        name=payload.name,
        description=payload.description,
        payee_id=payload.payee_id,
        lines=_dump_lines(payload.lines),
    )
    ctx.db.add(tpl)
    await ctx.db.flush()
    return _read(ctx, tpl)


@router.patch("/templates/{template_id}", response_model=TemplateRead)
async def update_template(
    template_id: uuid.UUID,
    payload: TemplateUpdate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> TemplateRead:
    tpl = await _get(ctx, template_id)
    if tpl.project_id is not None:
        ctx.require_project_write(tpl.project_id)
    data = payload.model_dump(exclude_unset=True)
    # Ruling R15: stored amounts the caller can't see (judged on the template's current scope)
    # must not be moved to another project or replaced; renames and descriptions stay allowed.
    moving = "project_id" in data and payload.project_id != tpl.project_id
    relining = payload.lines is not None
    if (
        (moving or relining)
        and any(ln.get("amount") is not None for ln in tpl.lines)
        and not ctx.sees_full_amounts(tpl.project_id)
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=HIDDEN_TEMPLATE)
    if "project_id" in data:
        await _check_project(ctx, payload.project_id)
        tpl.project_id = payload.project_id
    if "payee_id" in data:
        await validate_payee(ctx, payload.payee_id)
        tpl.payee_id = payload.payee_id
    if payload.name is not None:
        tpl.name = payload.name
    if "description" in data:
        tpl.description = payload.description
    if payload.lines is not None:
        await _check_lines(ctx, payload.lines)
        _check_amounts(ctx, tpl.project_id, payload.lines)
        tpl.lines = _dump_lines(payload.lines)
    await ctx.db.flush()
    return _read(ctx, tpl)


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> Response:
    tpl = await _get(ctx, template_id)
    if tpl.project_id is not None:
        ctx.require_project_write(tpl.project_id)
    await ctx.db.delete(tpl)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
