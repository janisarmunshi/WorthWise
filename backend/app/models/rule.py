"""Transaction rules: condition -> action automation applied on transaction create/import.

``conditions``/``actions`` are JSONB lists rather than normalized tables — this mirrors Actual
Budget's own flexible shape and avoids a combinatorial schema for every field x operator pair.
See ``app.services.rules`` for the (pure) evaluation logic.

Shape (documented here since it's JSONB, not enforced by columns):
    conditions: [{"field": "payee_name", "op": "contains", "value": "Amazon"}, ...]
    actions:    [{"field": "account_id", "value": "<uuid>"}, ...]

Supported ``field``s: payee_name, account_id, category_account_id, date, amount, notes, cleared.
Supported ``op``s: is, is_not, contains, does_not_contain, one_of, not_one_of, regex.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Enum, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import RuleStage


class Rule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "rule"

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stage: Mapped[RuleStage] = mapped_column(
        Enum(RuleStage, name="rule_stage"),
        default=RuleStage.default,
        nullable=False,
    )
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False)
    actions: Mapped[list] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # who made it: a rule naming a payee or category hidden from someone stays visible to its maker
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
