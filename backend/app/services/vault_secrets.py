"""Vault secrets are encrypted with the household's own data key before they reach the database.

A stored value reads ``enc1:`` followed by the AES-GCM ciphertext, bound to the vault entry's id so
a ciphertext copied onto another row does not decrypt. A value without the prefix is a secret saved
before encryption existed; it is still readable and is sealed the first time it is revealed.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.api.deps import RequestContext
from app.core.crypto import decrypt_field, encrypt_field, unwrap_dek
from app.models.audit_log import AuditLog
from app.models.household import Household
from app.models.vault import Vault

PREFIX = "enc1:"
MASK = "••••••••"


async def _dek(ctx: RequestContext) -> bytes:
    wrapped = (await ctx.db.execute(select(Household.wrapped_dek).where(Household.id == ctx.household_id))).scalar_one()
    return unwrap_dek(wrapped)


def _aad(vault_id: uuid.UUID) -> str:
    return f"vault:{vault_id}"


async def seal(ctx: RequestContext, vault_id: uuid.UUID, plaintext: str) -> str:
    return PREFIX + encrypt_field(await _dek(ctx), plaintext, aad=_aad(vault_id))


def is_sealed(stored: str) -> bool:
    return stored.startswith(PREFIX)


async def reveal(ctx: RequestContext, vault: Vault) -> str:
    """The secret in clear. A legacy plaintext row is sealed on the way."""
    if not is_sealed(vault.value):
        clear = vault.value
        vault.value = await seal(ctx, vault.id, clear)
        return clear
    return decrypt_field(await _dek(ctx), vault.value[len(PREFIX):], aad=_aad(vault.id))


def log(ctx: RequestContext, action: str, vault: Vault) -> None:
    """One audit row per reveal, change or removal; it never holds the secret."""
    req = ctx.request
    ctx.db.add(
        AuditLog(
            household_id=ctx.household_id, actor_sub=ctx.user.auth_subject, action=action,
            method=(req.method if req is not None else "INTERNAL")[:10], path=(req.url.path if req is not None else "")[:500],
            details={"vault_id": str(vault.id), "name": vault.name, "kind": vault.kind},
        )
    )
