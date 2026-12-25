"""Household (tenant), membership, and roles.

A household is the top-level ownership boundary: projects, accounts, instruments, vault and
budgets all belong to one. The first user to sign up becomes its owner.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import (
    ARRAY,
    Boolean,
    Date,
    Enum,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    MemberRelationship,
    MemberStatus,
    ProjectAccessLevel,
)


class Household(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "household"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Empty until the owner picks one: there is no system-wide default currency.
    base_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # Month the financial year starts (1-12); empty until set, which means January.
    fiscal_year_start_month: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    # The authYantra organization this household is bound to (exactly one).
    auth_org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)

    # False once authYantra reports the organization deleted (``org.deleted`` webhook); requests
    # for an inactive household are refused in ``app.api.deps.get_context``.
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    # Entries dated on or before this day are closed to posting and editing (owner-set).
    lock_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Wrapped per-household data key (DEK) for envelope encryption of sensitive fields.
    wrapped_dek: Mapped[str | None] = mapped_column(Text, nullable=True)

    members: Mapped[list[HouseholdMember]] = relationship(
        back_populates="household",
        cascade="all, delete-orphan",
    )


class Role(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Legacy household-scoped role (unused: permissions now come from the authYantra token).

    The table is kept for migration safety; nothing creates rows any more.

    Permission catalog (examples): ``transaction.create``, ``transaction.view_shadow``,
    ``project.manage``, ``vault.read``, ``report.view``, ``instrument.manage``, ``budget.manage``.
    """

    __tablename__ = "role"
    __table_args__ = (UniqueConstraint("household_id", "name"),)

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    permissions: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        default=list,
        nullable=False,
    )


class HouseholdMember(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "household_member"
    __table_args__ = (UniqueConstraint("household_id", "user_id"),)

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Legacy per-household role; no longer written (authorization comes from the token's
    # permissions). Kept nullable for migration safety.
    role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("role.id", ondelete="SET NULL"),
        nullable=True,
    )
    # The authYantra org role from the caller's latest token (owner/admin/editor/viewer...).
    org_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    relationship_type: Mapped[MemberRelationship] = mapped_column(
        Enum(MemberRelationship, name="member_relationship"),
        default=MemberRelationship.owner,
        nullable=False,
    )
    status: Mapped[MemberStatus] = mapped_column(
        Enum(MemberStatus, name="member_status"),
        default=MemberStatus.active,
        nullable=False,
    )
    # The currency this member reads reports in; empty means the household base currency.
    report_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # Household-wide default for shadow visibility; can be overridden per project below.
    can_view_shadow: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # The permissions authYantra last gave this member (from their token), for work done without a
    # token such as the morning email. None until they next use CountPanda.
    token_permissions: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="SET NULL"),
        nullable=True,
    )

    household: Mapped[Household] = relationship(back_populates="members")
    role: Mapped[Role | None] = relationship()
    project_access: Mapped[list[MemberProjectAccess]] = relationship(
        back_populates="member",
        cascade="all, delete-orphan",
    )


class MemberProjectAccess(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Per-project override of a member's access level and shadow visibility."""

    __tablename__ = "member_project_access"
    __table_args__ = (UniqueConstraint("member_id", "project_id"),)

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household_member.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    access_level: Mapped[ProjectAccessLevel] = mapped_column(
        Enum(ProjectAccessLevel, name="project_access_level"),
        default=ProjectAccessLevel.viewer,
        nullable=False,
    )
    can_view_shadow: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    member: Mapped[HouseholdMember] = relationship(back_populates="project_access")
