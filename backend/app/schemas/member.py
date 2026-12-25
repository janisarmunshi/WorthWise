"""Members page DTOs: the authYantra roster merged with CountPanda's per-member grants."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.enums import ProjectAccessLevel


class ProjectAccessRead(BaseModel):
    project_id: uuid.UUID
    access_level: ProjectAccessLevel
    can_view_shadow: bool | None


class MemberRead(BaseModel):
    """One roster entry. Identity/role come from authYantra; grants are CountPanda-local."""

    sub: str
    email: str | None
    display_name: str | None
    org_role: str | None
    is_active: bool
    # False until the member's first CountPanda request creates their local membership row.
    has_signed_in: bool
    can_view_shadow: bool
    project_access: list[ProjectAccessRead]
    manage_url: str


class ProjectAccessInput(BaseModel):
    project_id: uuid.UUID
    access_level: ProjectAccessLevel
    # Per-project shadow override; None falls back to the member-wide flag.
    can_view_shadow: bool | None = None


class MemberAccessUpdate(BaseModel):
    """``can_view_shadow`` None = unchanged. ``project_access`` replaces listed projects only."""

    can_view_shadow: bool | None = None
    project_access: list[ProjectAccessInput] | None = None


class MemberInvite(BaseModel):
    """Invite someone from CountPanda: authYantra sends the email; the access applies on their first visit."""

    email: str = Field(min_length=3, max_length=320)
    role: str = Field(min_length=1, max_length=50)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        local, _, domain = v.partition("@")
        if not local or "." not in domain or " " in v:
            raise ValueError("enter a valid email address")
        return v
    can_view_shadow: bool = False
    project_access: list[ProjectAccessInput] = []


class RoleChoice(BaseModel):
    role: str
    builtin: bool
