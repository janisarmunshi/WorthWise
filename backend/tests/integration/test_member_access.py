"""R22: ``member_project_access`` is enforced on projects and transactions.

Owners/admins (and acting-as product admins) see every project. Anyone else sees only projects
granted to them (access level above ``none``) and may write transactions only where they are
``editor`` or ``manager``. Shadow amounts stay redacted until the owner grants shadow visibility.
Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

# authYantra's editor permissions plus shadow visibility, so the per-member flag is what decides.
EDITOR_PERMS = ["transaction.create", "instrument.manage", "report.view", "transaction.view_shadow"]


async def _setup(client, org=None):
    org = org or uuid.uuid4()
    own = dev("own", org, "owner")
    ed = signed("ed", org_id=org, org_role="editor", permissions=EDITOR_PERMS)
    await set_org_currency(client, auth(own))
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=auth(own))).json()["id"]
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=auth(own))).json()["id"]
    accounts = (await client.get(f"{API}/accounts", headers=auth(own))).json()
    assert len(accounts) >= 2
    by_code = {a["code"]: a["id"] for a in accounts}
    acct1, acct2 = by_code["1120"], by_code["5300"]  # leaf accounts; headings refuse postings
    # The editor's first request creates their (grant-less) membership row.
    assert (await client.get(f"{API}/me", headers=auth(ed))).status_code == 200
    return own, ed, a, b, acct1, acct2


def _txn(project_id, acct1, acct2, *, status="draft"):
    return {
        "project_id": project_id,
        "date": date(2026, 10, 1).isoformat(),
        "currency": "INR",
        "status": status,
        "lines": [
            {
                "account_id": acct1,
                "direction": "debit",
                "amount": "100",
                "split_mode": "percent",
                "split_percent": "60",
            },
            {
                "account_id": acct2,
                "direction": "credit",
                "amount": "100",
                "split_mode": "percent",
                "split_percent": "60",
            },
        ],
    }


async def _grant(client, own, sub, project_id, level, **extra):
    r = await client.patch(
        f"{API}/members/{sub}/access",
        json={"project_access": [{"project_id": project_id, "access_level": level}], **extra},
        headers=auth(own),
    )
    assert r.status_code == 200, r.text


async def _names(client, token):
    r = await client.get(f"{API}/projects", headers=auth(token))
    assert r.status_code == 200, r.text
    return [p["name"] for p in r.json()]


async def test_editor_without_grants_sees_no_projects(env):
    client, _, _ = env
    _own, ed, *_ = await _setup(client)
    assert await _names(client, ed) == []


async def test_viewer_grant_shows_only_that_project(env):
    client, _, _ = env
    own, ed, a, _b, *_ = await _setup(client)
    assert await _names(client, ed) == []  # first sign-in creates the member row
    await _grant(client, own, "ed", a, "viewer")
    assert await _names(client, ed) == ["A"]


async def test_owner_sees_everything(env):
    client, _, _ = env
    own, _ed, a, b, acct1, acct2 = await _setup(client)
    assert await _names(client, own) == ["A", "B"]
    for p in (a, b):
        r = await client.post(f"{API}/transactions", json=_txn(p, acct1, acct2), headers=auth(own))
        assert r.status_code == 201, r.text
    r = await client.get(f"{API}/transactions", headers=auth(own))
    assert {t["project_id"] for t in r.json()} == {a, b}


async def test_editor_needs_editor_grant_to_write(env):
    client, _, _ = env
    own, ed, a, _b, acct1, acct2 = await _setup(client)
    assert await _names(client, ed) == []

    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(ed))
    assert r.status_code == 403
    assert r.json()["detail"] == "no write access to this project"

    await _grant(client, own, "ed", a, "viewer")
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(ed))
    assert r.status_code == 403

    # A txn the owner drafted in A: the viewer can read it but not post or void it.
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(own))
    txn_id = r.json()["id"]
    assert (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).status_code == 200
    for action in ("post", "void"):
        r = await client.post(
            f"{API}/transactions/{txn_id}/{action}", json={"reason": "x"}, headers=auth(ed)
        )
        assert r.status_code == 403, action

    await _grant(client, own, "ed", a, "editor")
    # an editor who can't see hidden amounts can't enter a split, only a plain entry
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(ed))
    assert r.status_code == 403 and r.json()["detail"] == "locked entries", r.text
    plain = _txn(a, acct1, acct2)
    for ln in plain["lines"]:
        ln.pop("split_mode"), ln.pop("split_percent")
    r = await client.post(f"{API}/transactions", json=plain, headers=auth(ed))
    assert r.status_code == 201, r.text
    # The entry has a shadow part the editor cannot see: post, void and reverse are refused
    # (spec 9.2, ruling R16; posting since the hidden-amount-leaks fix).
    r = await client.post(f"{API}/transactions/{txn_id}/post", headers=auth(ed))
    assert r.status_code == 403 and r.json()["detail"] == "locked entries", r.text
    r = await client.post(f"{API}/transactions/{txn_id}/post", headers=auth(own))
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/transactions/{txn_id}/void", json={"reason": "x"}, headers=auth(ed)
    )
    assert r.status_code == 403, r.text
    r = await client.post(f"{API}/transactions/{txn_id}/reverse", json={}, headers=auth(ed))
    assert r.status_code == 403, r.text


async def test_editor_cannot_see_transactions_in_ungranted_project(env):
    client, _, _ = env
    own, ed, a, b, acct1, acct2 = await _setup(client)
    ta = (await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(own)))
    tb = (await client.post(f"{API}/transactions", json=_txn(b, acct1, acct2), headers=auth(own)))
    ta_id, tb_id = ta.json()["id"], tb.json()["id"]
    await _grant(client, own, "ed", a, "viewer")

    assert (await client.get(f"{API}/transactions/{tb_id}", headers=auth(ed))).status_code == 404
    assert (await client.get(f"{API}/transactions/{ta_id}", headers=auth(ed))).status_code == 200

    r = await client.get(f"{API}/transactions", headers=auth(ed))
    assert [t["id"] for t in r.json()] == [ta_id]
    r = await client.get(f"{API}/transactions", params={"project_id": b}, headers=auth(ed))
    assert r.status_code == 200 and r.json() == []

    # post/void on an invisible txn: 404, not a hint that it exists
    r = await client.post(
        f"{API}/transactions/{tb_id}/void", json={"reason": "x"}, headers=auth(ed)
    )
    assert r.status_code == 404


async def test_shadow_redacted_until_granted(env):
    client, _, _ = env
    own, ed, a, _b, acct1, acct2 = await _setup(client)
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(own))
    txn_id = r.json()["id"]
    await _grant(client, own, "ed", a, "viewer")

    lines = (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).json()["lines"]
    assert all(ln["restricted"] and ln["shadow_amount"] is None for ln in lines)
    assert {ln["amount"] for ln in lines} == {"60.0000"}

    r = await client.patch(
        f"{API}/members/ed/access", json={"can_view_shadow": True}, headers=auth(own)
    )
    assert r.status_code == 200, r.text
    lines = (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).json()["lines"]
    assert not any(ln["restricted"] for ln in lines)
    assert {ln["shadow_amount"] for ln in lines} == {"40.0000"}

    # A per-project override beats the member-wide flag.
    await _grant(client, own, "ed", a, "viewer")  # no override: still visible
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": a, "access_level": "viewer",
                                  "can_view_shadow": False}]},
        headers=auth(own),
    )
    assert r.status_code == 200
    lines = (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).json()["lines"]
    assert all(ln["restricted"] for ln in lines)


# --- CSV import confirm honours project write access ------------------------------------------


def _import_body(project_id, source, category):
    return {
        "project_id": project_id,
        "source_account_id": source,
        "currency": "INR",
        "rows": [
            {"date": "2026-10-02", "amount": "-25", "payee_name": "Shop", "account_id": category},
            {"date": "2026-10-03", "amount": "-5", "payee_name": "Cafe", "account_id": category},
        ],
    }


async def _typed_accounts(client, own):
    accounts = (await client.get(f"{API}/accounts", headers=auth(own))).json()
    asset = next(a["id"] for a in accounts if a["code"] == "1120")  # leaf; headings refuse postings
    expense = next(a["id"] for a in accounts if a["code"] == "5300")
    return asset, expense


async def _txn_count(client, own):
    return len((await client.get(f"{API}/transactions", headers=auth(own))).json())


async def test_import_confirm_requires_project_write(env):
    client, _, _ = env
    org = uuid.uuid4()
    own, ed, a, b, *_ = await _setup(client, org)
    ed2 = signed("ed2", org_id=org, org_role="editor", permissions=EDITOR_PERMS)
    assert (await client.get(f"{API}/me", headers=auth(ed2))).status_code == 200
    asset, expense = await _typed_accounts(client, own)
    url = f"{API}/transactions/import/confirm"

    await _grant(client, own, "ed", a, "viewer")
    r = await client.post(url, json=_import_body(a, asset, expense), headers=auth(ed))
    assert r.status_code == 403 and r.json()["detail"] == "no write access to this project"
    r = await client.post(url, json=_import_body(b, asset, expense), headers=auth(ed2))
    assert r.status_code == 403
    assert await _txn_count(client, own) == 0

    await _grant(client, own, "ed", a, "editor")
    r = await client.post(url, json=_import_body(a, asset, expense), headers=auth(ed))
    assert r.status_code == 200, r.text
    assert r.json()["created_count"] == 2
    assert await _txn_count(client, own) == 2


# --- R23: reports are clamped to accessible projects ------------------------------------------


async def _post_expense(client, own, project_id, asset, expense, amount):
    body = {
        "project_id": project_id,
        "date": "2026-10-05",
        "currency": "INR",
        "status": "posted",
        "lines": [
            {"account_id": expense, "direction": "debit", "amount": amount},
            {"account_id": asset, "direction": "credit", "amount": amount},
        ],
    }
    r = await client.post(f"{API}/transactions", json=body, headers=auth(own))
    assert r.status_code == 201, r.text


async def _reports(client, token, project_ids=None):
    params: dict = {"date_from": "2026-10-01", "date_to": "2026-10-31"}
    if project_ids is not None:
        params["project_ids"] = project_ids
    pl = await client.get(f"{API}/reports/profit-loss", params=params, headers=auth(token))
    sp = await client.get(f"{API}/reports/analysis", params=params, headers=auth(token))
    cal_params = {"month": "2026-10"}
    if project_ids is not None:
        cal_params["project_ids"] = project_ids
    cal = await client.get(f"{API}/reports/calendar", params=cal_params, headers=auth(token))
    for r in (pl, sp, cal):
        assert r.status_code == 200, r.text

    def total(report) -> Decimal:
        rows = [row for row in report["rows"] if row["key"] == "total:expense"]
        return Decimal(rows[0]["values"][0]) if rows else Decimal("0")

    cal_expense = sum(Decimal(d["expense"]) for d in cal.json()["days"])
    assert len(cal.json()["days"]) == 31
    return total(pl.json()), total(sp.json()), cal_expense, pl.json(), sp.json()


async def _report_setup(client):
    own, ed, a, b, *_ = await _setup(client)
    asset, expense = await _typed_accounts(client, own)
    await _post_expense(client, own, a, asset, expense, "100")
    await _post_expense(client, own, b, asset, expense, "30")
    return own, ed, a, b


async def test_reports_clamped_to_granted_projects(env):
    client, _, _ = env
    own, ed, a, b = await _report_setup(client)
    await _grant(client, own, "ed", a, "viewer")

    exp, total, cal, *_ = await _reports(client, ed)
    assert (exp, total, cal) == (Decimal("100"), Decimal("100"), Decimal("100"))
    # Asking for B (not granted) does not widen access; the intersection is empty.
    exp, total, cal, cf, sp = await _reports(client, ed, [b])
    assert (exp, total, cal) == (0, 0, 0)
    # no account row at all: only zero totals
    assert [r["key"] for r in cf["rows"] if r["kind"] == "account"] == []
    assert [r["key"] for r in sp["rows"] if r["kind"] == "account"] == []
    exp, total, cal, *_ = await _reports(client, ed, [a, b])
    assert (exp, total, cal) == (Decimal("100"), Decimal("100"), Decimal("100"))


async def test_reports_empty_for_ungranted_member(env):
    client, _, _ = env
    _own, ed, _a, _b = await _report_setup(client)
    exp, total, cal, cf, sp = await _reports(client, ed)
    assert (exp, total, cal) == (0, 0, 0)
    # no account row at all: only zero totals
    assert [r["key"] for r in cf["rows"] if r["kind"] == "account"] == []
    assert [r["key"] for r in sp["rows"] if r["kind"] == "account"] == []


async def test_net_worth_requires_all_projects(env):
    client, _, _ = env
    own, ed, a, _b = await _report_setup(client)
    params = {"date_from": "2026-10-01", "date_to": "2026-10-02"}
    for _ in range(2):  # ungranted, then granted A only
        r = await client.get(f"{API}/reports/net-worth", params=params, headers=auth(ed))
        assert r.status_code == 403
        assert r.json()["detail"] == "net worth requires access to all projects"
        await _grant(client, own, "ed", a, "manager")
    r = await client.get(f"{API}/reports/net-worth", params=params, headers=auth(own))
    assert r.status_code == 200, r.text


async def test_owner_reports_unchanged(env):
    client, _, _ = env
    own, _ed, a, b = await _report_setup(client)
    exp, total, cal, *_ = await _reports(client, own)
    assert (exp, total, cal) == (Decimal("130"), Decimal("130"), Decimal("130"))
    exp, total, cal, *_ = await _reports(client, own, [b])
    assert (exp, total, cal) == (Decimal("30"), Decimal("30"), Decimal("30"))


# --- budgets and instruments follow the same project access --------------------------------------
async def test_budgets_and_instruments_are_limited_to_granted_projects(env):
    client, _, _ = env
    own, ed, a, b, *_ = await _setup(client)
    for pid, name in ((a, "A budget"), (b, "B budget")):
        r = await client.post(f"{API}/budgets", json={"project_id": pid, "name": name, "kind": "project", "period": "2026-10", "limit_amount": 100}, headers=auth(own))
        assert r.status_code == 201, r.text
    for pid, name in ((a, "A policy"), (b, "B policy")):
        r = await client.post(f"{API}/instruments", json={"project_id": pid, "name": name, "kind": "insurance", "currency": "INR", "amount": 10}, headers=auth(own))
        assert r.status_code == 201, r.text
    await _grant(client, own, "ed", a, "viewer")
    assert [x["name"] for x in (await client.get(f"{API}/budgets", headers=auth(ed))).json()] == ["A budget"]
    assert [x["name"] for x in (await client.get(f"{API}/instruments", headers=auth(ed))).json()] == ["A policy"]
    assert len((await client.get(f"{API}/budgets", headers=auth(own))).json()) == 2
    # a viewer cannot add to the project either
    r = await client.post(f"{API}/instruments", json={"project_id": a, "name": "X", "kind": "insurance", "currency": "INR", "amount": 1}, headers=auth(ed))
    assert r.status_code == 403
