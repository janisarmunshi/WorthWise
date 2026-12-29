"""Activity log and data export."""

import json

from tests.integration.helpers import API, auth, book, dev, make_org, post_lines, signed


async def _entry(client, own, b, amount="25"):
    r = await post_lines(client, own, b["project"], [(b["cash"], "debit", amount), (b["income"], "credit", amount)], day="2026-03-02", description="Pay, =cmd")
    assert r.status_code == 201, r.text
    return r.json()


async def test_the_activity_log_lists_entry_changes_newest_first(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    t = await _entry(client, own, b)
    await client.post(f"{API}/transactions/{t['id']}/void", json={"reason": "typo"}, headers=own)
    rows = (await client.get(f"{API}/activity", headers=own)).json()
    assert [r["action"] for r in rows][:2] == ["txn.void", "txn.create"]
    assert rows[0]["transaction_id"] == t["id"] and rows[0]["actor"]
    only = (await client.get(f"{API}/activity", params={"action": "txn.create"}, headers=own)).json()
    assert [r["action"] for r in only] == ["txn.create"]
    assert len((await client.get(f"{API}/activity", params={"limit": 1}, headers=own)).json()) == 1


async def test_a_restricted_member_sees_only_their_projects_changes(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b)
    viewer = auth(dev("viewer-1", org, "viewer"))
    assert (await client.get(f"{API}/activity", headers=viewer)).json() == []


async def test_export_holds_the_books_and_never_the_secrets(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b)
    await client.post(f"{API}/vaults", json={"name": "Bank", "value": "hunter2"}, headers=own)
    r = await client.get(f"{API}/export/data", headers=own)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert 'filename="countpanda-backup-' in r.headers["content-disposition"]
    data = json.loads(r.text)
    assert data["format"] == "worthwise-backup-2" and data["household"]["base_currency"] == "USD"
    assert len(data["tables"]["transaction"]) == 1 and len(data["tables"]["transaction_line"]) == 2
    assert len(data["tables"]["account"]) >= 20
    assert "hunter2" not in r.text and "wrapped_dek" not in r.text and "vault" not in data["tables"]


async def test_csv_has_a_row_per_line_and_defuses_formulas(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "25")
    r = await client.get(f"{API}/export/transactions.csv", headers=own)
    assert r.status_code == 200
    assert 'filename="countpanda-transactions-' in r.headers["content-disposition"]
    lines = r.text.lstrip("﻿").strip().splitlines()
    assert lines[0].startswith("date,project,status") and len(lines) == 3
    assert "'Pay" not in r.text and "Pay, =cmd" in r.text  # a comma-quoted text is not a formula
    from tests.integration.helpers import post_lines as pl

    odd = await pl(client, own, b["project"], [(b["cash"], "debit", "1"), (b["income"], "credit", "1")], day="2026-03-03", description="=SUM(A1)")
    assert odd.status_code == 201
    assert "'=SUM(A1)" in (await client.get(f"{API}/export/transactions.csv", headers=own)).text


async def test_only_owners_and_admins_can_export(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    for role in ("viewer", "editor"):
        h = auth(dev(f"x-{role}", org, role))
        assert (await client.get(f"{API}/export/data", headers=h)).status_code == 403
        assert (await client.get(f"{API}/export/transactions.csv", headers=h)).status_code == 403
    adm = auth(signed("adm", org_id=org, org_role="admin",
                      permissions=["transaction.create", "report.view", "transaction.view_shadow"]))
    # an admin needs full amounts in every project: the export carries them
    assert (await client.get(f"{API}/me", headers=adm)).status_code == 200
    assert (await client.get(f"{API}/export/data", headers=adm)).status_code == 403
    r = await client.patch(f"{API}/members/adm/access", json={"can_view_shadow": True}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/export/data", headers=adm)).status_code == 200
