"""A card's statement password, sealed with the household's own data key (as vault values are).

Stored as ``enc1:`` plus AES-GCM ciphertext bound to the account's id, so a ciphertext copied onto
another account does not open. It is opened only on the server, to read a locked PDF imported into
that card; no API returns it and it is never logged.
"""

from __future__ import annotations

from app.api.deps import RequestContext
from app.core.crypto import decrypt_field, encrypt_field
from app.models.account import Account
from app.models.enums import NormalBalance
from app.models.audit_log import AuditLog
from app.services import vault_secrets

PREFIX = vault_secrets.PREFIX


def is_card(account: Account) -> bool:
    """A credit card account: a liability marked as a card in its details."""
    return account.normal_balance is NormalBalance.credit and (account.details or {}).get("kind") == "card"


def _aad(account: Account) -> str:
    return f"account-statement:{account.id}"


async def save(ctx: RequestContext, account: Account, password: str) -> None:
    account.statement_password_enc = PREFIX + encrypt_field(await vault_secrets._dek(ctx), password, aad=_aad(account))
    log(ctx, "account.statement_password_saved", account)


def remove(ctx: RequestContext, account: Account) -> None:
    account.statement_password_enc = None
    log(ctx, "account.statement_password_removed", account)


async def opened(ctx: RequestContext, account: Account) -> str | None:
    """The saved password in clear, for opening a statement; None when none is saved."""
    stored = account.statement_password_enc
    if not stored or not stored.startswith(PREFIX):
        return None
    return decrypt_field(await vault_secrets._dek(ctx), stored[len(PREFIX):], aad=_aad(account))


def log(ctx: RequestContext, action: str, account: Account) -> None:
    """One audit row per save or removal; it never holds the password."""
    req = ctx.request
    ctx.db.add(
        AuditLog(
            household_id=ctx.household_id, actor_sub=ctx.user.auth_subject, action=action,
            method=(req.method if req is not None else "INTERNAL")[:10], path=(req.url.path if req is not None else "")[:500],
            details={"account_id": str(account.id), "name": account.name},
        )
    )
