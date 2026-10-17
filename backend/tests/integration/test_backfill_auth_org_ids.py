"""``scripts.backfill_auth_org_ids``: replace placeholder ``household.auth_org_id`` values.

Runs against real Postgres; the script's write session is patched to the ``ww_app`` (RLS) engine.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

import scripts.backfill_auth_org_ids as script
from app.models.household import Household
from app.models.user import AppUser
from tests.integration.helpers import TEST_DB_URL

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def _seed(sys_sessions, n=1):
    """Create ``n`` households (each with its own owner) holding random placeholder org ids."""
    out = []
    async with sys_sessions() as s:
        async with s.begin():
            for i in range(n):
                user = AppUser(auth_subject=str(uuid.uuid4()), email=f"o{i}@example.com")
                s.add(user)
                await s.flush()
                hh = Household(
                    name=f"HH{i}", owner_user_id=user.id, base_currency="INR",
                    auth_org_id=uuid.uuid4(),
                )
                s.add(hh)
                await s.flush()
                out.append((str(hh.id), str(hh.auth_org_id)))
    return out


async def _org_of(sys_sessions, hid):
    async with sys_sessions() as s:
        return str((await s.execute(
            text("SELECT auth_org_id FROM household WHERE id = :i"), {"i": hid})).scalar_one())


@pytest.fixture
async def wired(env, monkeypatch):
    _, sys_sessions, app_sessions = env
    monkeypatch.setattr(script, "SessionFactory", app_sessions)
    return sys_sessions


async def test_placeholder_is_replaced(wired):
    (hid, placeholder), = await _seed(wired)
    real = str(uuid.uuid4())
    out = await script.backfill_auth_org_ids({hid: real})
    assert out[hid]["status"] == "updated"
    assert await _org_of(wired, hid) == real != placeholder


async def test_rerun_is_a_noop(wired):
    (hid, _), = await _seed(wired)
    real = str(uuid.uuid4())
    await script.backfill_auth_org_ids({hid: real})
    out = await script.backfill_auth_org_ids({hid: real})
    assert out[hid]["status"] == "unchanged"
    assert await _org_of(wired, hid) == real


async def test_unknown_household_is_reported_and_batch_continues(wired):
    (hid, _), = await _seed(wired)
    ghost, real = str(uuid.uuid4()), str(uuid.uuid4())
    out = await script.backfill_auth_org_ids({ghost: str(uuid.uuid4()), hid: real})
    assert out[ghost]["status"] == "error" and "not found" in out[ghost]["detail"]
    assert out[hid]["status"] == "updated"
    assert await _org_of(wired, hid) == real


async def test_duplicate_target_org_is_refused(wired):
    (h1, _), (h2, p2) = await _seed(wired, 2)
    shared = str(uuid.uuid4())
    out = await script.backfill_auth_org_ids({h1: shared, h2: shared})
    assert out[h1]["status"] == "updated"
    assert out[h2]["status"] == "error" and "already used" in out[h2]["detail"]
    assert await _org_of(wired, h1) == shared
    assert await _org_of(wired, h2) == p2


async def test_invalid_org_id_is_reported(wired):
    (hid, placeholder), = await _seed(wired)
    out = await script.backfill_auth_org_ids({hid: "not-a-uuid"})
    assert out[hid]["status"] == "error"
    assert await _org_of(wired, hid) == placeholder


def test_validate_map_rejects_non_dict():
    for bad in (["x"], "s", None, 3):
        with pytest.raises(ValueError):
            script.validate_map(bad)
    assert script.validate_map({}) == {}
