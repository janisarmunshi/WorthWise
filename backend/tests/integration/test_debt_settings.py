"""Reminder levels and the owner's wording for money owed to the account holder."""
from __future__ import annotations

from tests.integration.helpers import API, auth, dev, make_org

URL = f"{API}/debt-reminders/settings"


def _levels(**over):
    base = [
        {"start_days": 3, "every_days": 1, "max_count": 2, "subject": None, "body": None},
        {"start_days": 1, "every_days": 7, "max_count": None, "subject": None, "body": None},
        {"start_days": 15, "every_days": 5, "max_count": None, "subject": None, "body": None},
        {"start_days": 30, "every_days": 3, "max_count": 4, "subject": None, "body": None},
    ]
    for k, v in over.items():
        base[int(k[1:])].update(v)
    return base


async def test_settings_default_then_saved(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.get(URL, headers=h)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["heads_up"] is True and got["saved"] is False
    assert [(lv["start_days"], lv["every_days"], lv["max_count"]) for lv in got["levels"]] == [
        (3, None, 2), (1, 7, None), (15, 5, None), (30, 3, 4)]
    assert all(lv["subject"] and lv["body"] and lv["is_default_wording"] for lv in got["levels"])

    body = {"heads_up": False, "levels": _levels(l1={"start_days": 2, "subject": "Reminder", "body": "Hi {name}"})}
    r = await client.put(URL, headers=h, json=body)
    assert r.status_code == 200, r.text
    got = (await client.get(URL, headers=h)).json()
    assert got["heads_up"] is False and got["saved"] is True
    assert got["levels"][1]["start_days"] == 2
    assert (got["levels"][1]["subject"], got["levels"][1]["body"]) == ("Reminder", "Hi {name}")
    assert got["levels"][1]["is_default_wording"] is False
    assert got["levels"][2]["is_default_wording"] is True


async def test_settings_need_account_manage(env):
    client, _, _ = env
    _h, org = await make_org(client)
    viewer = auth(dev("v-dr", org, "viewer"))
    assert (await client.get(URL, headers=viewer)).status_code == 403
    r = await client.put(URL, headers=viewer, json={"heads_up": True, "levels": _levels()})
    assert r.status_code == 403


async def test_levels_must_climb(env):
    client, _, _ = env
    h, _org = await make_org(client)
    bad = {"heads_up": True, "levels": _levels(l2={"start_days": 1})}
    assert (await client.put(URL, headers=h, json=bad)).status_code == 422
    for over in ({"l1": {"every_days": 0}}, {"l1": {"every_days": 91}}, {"l3": {"max_count": 21}},
                 {"l0": {"start_days": 366}}, {"l1": {"subject": "x" * 151}}, {"l1": {"body": "x" * 4001}}):
        r = await client.put(URL, headers=h, json={"heads_up": True, "levels": _levels(**over)})
        assert r.status_code == 422, over
    r = await client.put(URL, headers=h, json={"heads_up": True, "levels": _levels()[:3]})
    assert r.status_code == 422


async def test_preview_uses_sample_values(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.post(f"{API}/debt-reminders/preview", headers=h, json={
        "level": 1, "subject": "For {name}", "body": "{name} owes {amount owed} since {oldest date}\n{interest rate}\nfrom {your name}"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["subject"] == "For Kofi"
    assert "Kofi owes GHS 1,200.00 since 1 Nov 2026" in out["body"]
    assert "Stop these reminders: https://countpanda.com/borrower/" in out["body"]
    assert out["body"].rstrip().endswith("Automated message from countpanda.com, sent for " + out["your_name"])
    assert "\n\n\n" not in out["body"].split("\n--\n")[0]


async def test_null_max_count_is_kept(env):
    from sqlalchemy import text

    from app.services.debt_wording import load_settings

    client, sys_sessions, _ = env
    h, org = await make_org(client)
    levels = _levels(l3={"max_count": None}, l0={"max_count": None})
    assert (await client.put(URL, headers=h, json={"heads_up": True, "levels": levels})).status_code == 200
    got = (await client.get(URL, headers=h)).json()
    assert got["levels"][3]["max_count"] is None and got["levels"][0]["max_count"] is None
    async with sys_sessions() as s:
        hh = (await s.execute(text("select id from household where auth_org_id = :o"), {"o": org})).scalar_one()
        schedule, _heads_up, _wording = await load_settings(s, hh)
    assert schedule[3].max_count is None and schedule[0].max_count is None
