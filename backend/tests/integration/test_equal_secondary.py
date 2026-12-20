"""The secondary part of an entry must be the same on both sides, on create, edit and correct."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency
from tests.integration.test_hidden_at_rest_figures import _line, _world

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

UNEVEN = "the secondary part must be the same on both sides"


async def _owner(client):
    own = auth(dev("own", uuid.uuid4(), "owner"))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "A"}, headers=own)).json()["id"]
    codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=own)).json()}
    return own, project, codes["1120"], codes["4100"]


def _body(project, status, lines):
    return {"project_id": project, "date": "2026-03-10", "currency": "INR", "status": status,
            "lines": lines}


@pytest.mark.parametrize("status", ["draft", "posted"])
async def test_one_sided_secondary_is_refused(env, status):
    client, _, _ = env
    own, project, bank, income = await _owner(client)
    lines = [_line(bank, "debit", "100", "70"), _line(income, "credit", "100")]
    r = await client.post(f"{API}/transactions", json=_body(project, status, lines), headers=own)
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN


async def test_uneven_secondary_is_refused(env):
    client, _, _ = env
    own, project, bank, income = await _owner(client)
    lines = [_line(bank, "debit", "100", "70"), _line(income, "credit", "100", "90")]
    r = await client.post(f"{API}/transactions", json=_body(project, "posted", lines), headers=own)
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN


async def test_equal_secondary_is_accepted(env):
    client, _, _ = env
    own, project, bank, income = await _owner(client)
    lines = [_line(bank, "debit", "100", "70"), _line(income, "credit", "100", "70")]
    r = await client.post(f"{API}/transactions", json=_body(project, "posted", lines), headers=own)
    assert r.status_code == 201, r.text


async def test_edit_and_correct_refuse_uneven_secondary(env):
    client, _, _ = env
    own, project, bank, income = await _owner(client)
    plain = [_line(bank, "debit", "100"), _line(income, "credit", "100")]
    one_sided = [_line(bank, "debit", "100", "70"), _line(income, "credit", "100")]
    draft = (await client.post(f"{API}/transactions", json=_body(project, "draft", plain),
                               headers=own)).json()["id"]
    posted = (await client.post(f"{API}/transactions", json=_body(project, "posted", plain),
                                headers=own)).json()["id"]
    r = await client.patch(f"{API}/transactions/{draft}", json={"lines": one_sided}, headers=own)
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN
    r = await client.post(f"{API}/transactions/{posted}/correct",
                          json=_body(project, "posted", one_sided), headers=own)
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN


async def test_locked_entries_comes_before_uneven(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    lines = [_line(w["bank"], "debit", "100", "70"), _line(w["income"], "credit", "100")]
    r = await client.post(f"{API}/transactions", json=_body(w["a"], "posted", lines),
                          headers=w["rm"])
    assert r.status_code == 403 and r.json()["detail"] == "locked entries"


async def test_projects_say_who_may_enter_secondary(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)

    async def flags(who):
        r = await client.get(f"{API}/projects", headers=w[who])
        assert r.status_code == 200, r.text
        return {p["id"]: p["full_amounts"] for p in r.json()}

    assert await flags("own") == {w["a"]: True, w["b"]: True}
    assert await flags("rm") == {w["a"]: False, w["b"]: False}
    assert await flags("mx") == {w["a"]: True, w["b"]: False}

    made = await client.post(f"{API}/projects", json={"name": "C"}, headers=w["own"])
    assert made.status_code == 201 and made.json()["full_amounts"] is True
    done = await client.patch(f"{API}/projects/{w['a']}", json={"name": "A2"}, headers=w["own"])
    assert done.json()["full_amounts"] is True


async def test_posting_an_uneven_legacy_draft_is_refused(env):
    """A draft saved before the rule (uneven secondary parts) cannot be posted."""
    from sqlalchemy import text

    client, sysdb, _ = env
    own, project, bank, income = await _owner(client)
    lines = [_line(bank, "debit", "100", "70"), _line(income, "credit", "100", "70")]
    r = await client.post(f"{API}/transactions", json=_body(project, "draft", lines), headers=own)
    assert r.status_code == 201, r.text
    draft = r.json()
    credit = next(ln["id"] for ln in draft["lines"] if ln["direction"] == "credit")
    # the credit line becomes all primary: totals still balance (100 = 100), secondary 30 vs 0
    async with sysdb() as s:
        await s.execute(
            text(
                "UPDATE transaction_line SET primary_amount = 100, hidden_enc = NULL, "
                "split_mode = 'none' WHERE id = :x"
            ),
            {"x": credit},
        )
        await s.commit()
    r = await client.post(f"{API}/transactions/{draft['id']}/post", headers=own)
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN
    got = (await client.get(f"{API}/transactions/{draft['id']}", headers=own)).json()
    assert got["status"] == "draft"
