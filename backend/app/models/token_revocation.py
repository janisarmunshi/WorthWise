"""Webhook-driven token revocations, keyed by (sub, authYantra org id).

Deliberately has no ``household_id`` and no RLS: it is consulted before any household context
exists.

Two wildcard markers reuse the same table (ruling R26):

* ``(sub, USER_WIDE_ORG)`` revokes the user's tokens for every org (``user.blocked``/``deleted``,
  whose payload names no org);
* ``(ORG_WIDE_SUB, org_id)`` revokes every user's tokens for that org (``org.deleted``).

authYantra subjects are UUID strings, so neither sentinel can collide with a real row.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# ``org_id`` of a user-wide marker: the token's ``sub`` is revoked in every org.
USER_WIDE_ORG = uuid.UUID(int=0)
# ``sub`` of an org-wide marker: every token for the org is revoked.
ORG_WIDE_SUB = "*"


class TokenRevocation(Base):
    __tablename__ = "token_revocation"

    sub: Mapped[str] = mapped_column(String(255), primary_key=True)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
