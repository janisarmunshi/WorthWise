"""RequestContext permission logic, derived from token claims. Pure, no DB."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from app.api.deps import RequestContext

HH = uuid.uuid4()


def _member(*, can_view_shadow: bool, access: list | None = None, org_role: str = "admin"):
    return SimpleNamespace(
        can_view_shadow=can_view_shadow, project_access=access or [], org_role=org_role
    )


def _ctx(perms: set[str], *, member=None, acting_as: bool = False) -> RequestContext:
    return RequestContext(
        db=None,  # type: ignore[arg-type]
        user=None,  # type: ignore[arg-type]
        member=member,
        household_id=HH,
        permissions=frozenset(perms),
        acting_as=acting_as,
    )


def test_has_permission_reads_token_permissions():
    ctx = _ctx({"report.view", "transaction.create"}, member=_member(can_view_shadow=False))
    assert ctx.has_permission("report.view")
    assert ctx.has_permission("transaction.create")
    assert not ctx.has_permission("project.manage")


def test_no_permissions_means_nothing_allowed():
    ctx = _ctx(set(), member=_member(can_view_shadow=True))
    assert not ctx.has_permission("report.view")
    assert not ctx.can_view_shadow()


def test_acting_as_grants_everything():
    ctx = _ctx(set(), member=None, acting_as=True)
    assert ctx.has_permission("project.manage")
    assert ctx.has_permission("anything.at.all")
    assert ctx.can_view_shadow() is True
    assert ctx.can_view_shadow(uuid.uuid4()) is True


def test_can_view_shadow_requires_permission_and_member_flag():
    ctx = _ctx({"transaction.view_shadow"}, member=_member(can_view_shadow=True))
    assert ctx.can_view_shadow() is True
    ctx = _ctx({"transaction.view_shadow"}, member=_member(can_view_shadow=False))
    assert ctx.can_view_shadow() is False
    ctx = _ctx({"report.view"}, member=_member(can_view_shadow=True))
    assert ctx.can_view_shadow() is False


def test_can_view_shadow_project_override():
    pid = uuid.uuid4()
    access = [SimpleNamespace(project_id=pid, can_view_shadow=True)]
    ctx = _ctx({"transaction.view_shadow"}, member=_member(can_view_shadow=False, access=access))
    assert ctx.can_view_shadow(pid) is True
    assert ctx.can_view_shadow(uuid.uuid4()) is False


def test_member_none_not_acting_as_cannot_view_shadow():
    ctx = _ctx({"transaction.view_shadow"}, member=None)
    assert ctx.can_view_shadow() is False
