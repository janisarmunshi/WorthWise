"""Vault API scaffold for WorthWise encrypted credential and secret records."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.vault import Vault
from app.schemas.vault import VaultCreate, VaultRead

router = APIRouter(tags=["vaults"])


@router.get("/vaults", response_model=list[VaultRead])
async def list_vaults(
    ctx: RequestContext = Depends(require_household),
) -> list[VaultRead]:
    stmt = select(Vault).where(Vault.household_id == ctx.household_id)
    result = await ctx.db.execute(stmt)
    return [VaultRead.model_validate(item) for item in result.scalars().all()]


@router.post("/vaults", response_model=VaultRead, status_code=status.HTTP_201_CREATED)
async def create_vault(
    payload: VaultCreate,
    ctx: RequestContext = Depends(require_permission("vault.read")),
) -> VaultRead:
    vault = Vault(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        name=payload.name,
        kind=payload.kind,
        value=payload.value,
        details=payload.details,
        notes=payload.notes,
    )
    ctx.db.add(vault)
    await ctx.db.flush()
    return VaultRead.model_validate(vault)
