"""Vault: encrypted secrets. Lists show a mask; a secret is shown only on request, and every reveal
is written to the audit log."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_fresh_sign_in, require_permission
from app.models.vault import Vault
from app.schemas.vault import VaultCreate, VaultRead, VaultReveal, VaultUpdate
from app.services import vault_secrets as secrets

router = APIRouter(tags=["vaults"])


def _read(v: Vault) -> VaultRead:
    return VaultRead(
        id=v.id, household_id=v.household_id, project_id=v.project_id, name=v.name, kind=v.kind,
        value=secrets.MASK, details=v.details, notes=v.notes,
    )


async def _get(ctx: RequestContext, vault_id: uuid.UUID) -> Vault:
    vault = (
        await ctx.db.execute(select(Vault).where(Vault.id == vault_id, Vault.household_id == ctx.household_id))
    ).scalar_one_or_none()
    # an entry the caller cannot see does not exist for them
    if vault is None or not _visible(ctx, vault):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="vault entry not found")
    return vault


def _visible(ctx: RequestContext, v: Vault) -> bool:
    return ctx.sees_org_wide if v.project_id is None else ctx.can_access_project(v.project_id)


@router.get("/vaults", response_model=list[VaultRead])
async def list_vaults(ctx: RequestContext = Depends(require_permission("vault.read"))) -> list[VaultRead]:
    rows = (await ctx.db.execute(select(Vault).where(Vault.household_id == ctx.household_id))).scalars().all()
    return [_read(v) for v in rows if _visible(ctx, v)]


@router.post("/vaults", response_model=VaultRead, status_code=status.HTTP_201_CREATED)
async def create_vault(payload: VaultCreate, ctx: RequestContext = Depends(require_permission("vault.manage"))) -> VaultRead:
    if payload.project_id is not None:
        ctx.require_project_write(payload.project_id)
    vault_id = uuid.uuid4()
    vault = Vault(
        id=vault_id, household_id=ctx.household_id, project_id=payload.project_id, name=payload.name,
        kind=payload.kind, value=await secrets.seal(ctx, vault_id, payload.value), details=payload.details, notes=payload.notes,
    )
    ctx.db.add(vault)
    await ctx.db.flush()
    secrets.log(ctx, "vault.create", vault)
    return _read(vault)


@router.post("/vaults/{vault_id}/reveal", response_model=VaultReveal)
async def reveal_vault(vault_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("vault.read"))) -> VaultReveal:
    # a secret is shown only to someone who confirmed their password in the last 10 minutes
    require_fresh_sign_in(ctx)
    vault = await _get(ctx, vault_id)
    clear = await secrets.reveal(ctx, vault)
    secrets.log(ctx, "vault.reveal", vault)
    await ctx.db.flush()
    return VaultReveal(id=vault.id, value=clear)


@router.patch("/vaults/{vault_id}", response_model=VaultRead)
async def update_vault(vault_id: uuid.UUID, payload: VaultUpdate, ctx: RequestContext = Depends(require_permission("vault.manage"))) -> VaultRead:
    vault = await _get(ctx, vault_id)
    data = payload.model_dump(exclude_unset=True)
    if "value" in data and data["value"] is not None:
        vault.value = await secrets.seal(ctx, vault.id, data.pop("value"))
    else:
        data.pop("value", None)
    for key, value in data.items():
        if value is not None or key == "notes":
            setattr(vault, key, value)
    secrets.log(ctx, "vault.update", vault)
    await ctx.db.flush()
    return _read(vault)


@router.delete("/vaults/{vault_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vault(vault_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("vault.manage"))) -> Response:
    vault = await _get(ctx, vault_id)
    secrets.log(ctx, "vault.delete", vault)
    await ctx.db.delete(vault)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
