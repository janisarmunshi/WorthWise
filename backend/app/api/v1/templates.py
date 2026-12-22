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
from app.services.account_visibility import assert_visible_accounts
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
    # before the heading check, whose message names the account: a template line counts as a use, so
    # a hidden account here would show its name to everyone who can open the template's projects
    await assert_visible_accounts(ctx, ids)
    await assert_posting_accounts(ctx.db, household_id=ctx.household_id, account_ids=ids)


def _dump_lines(lines: list[TemplateLine]) -> list[dict]:
    return [ln.model_dump(mode="json") for ln in lines]


def _read(tpl: TransactionTemplate) -> TemplateRead:
    """A template can't hold a split: the entries it fills are plain, so its amounts are shown
    to everyone who may use it."""
    return TemplateRead.model_validate(tpl)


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
        _read(t)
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
    return _read(tpl)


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
        tpl.lines = _dump_lines(payload.lines)
    await ctx.db.flush()
    return _read(tpl)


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
