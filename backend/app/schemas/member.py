"""Members page DTOs: the authYantra roster merged with WorthWise's per-member grants."""

from __future__ import annotations

import uuid

from pydantic import BaseModel

from app.models.enums import ProjectAccessLevel


class ProjectAccessRead(BaseModel):
    project_id: uuid.UUID
    access_level: ProjectAccessLevel
    can_view_shadow: bool | None


class MemberRead(BaseModel):
    """One roster entry. Identity/role come from authYantra; grants are WorthWise-local."""

    sub: str
    email: str | None
    display_name: str | None
    org_role: str | None
    is_active: bool
    # False until the member's first WorthWise request creates their local membership row.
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
