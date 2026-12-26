"""Global search: one box over entries, loans, money lent, recurring, deposits and more.

Every group must follow the visibility rule of the record's own screen; nothing a person cannot
open may show up as a result, a count or a ``more`` flag.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.integration.helpers import API, TEST_DB_URL, accounts_by_code, auth, book, make_account, make_org, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

KINDS = ["transactions", "loans", "lendings", "recurring", "holdings", "accounts", "payees", "todos"]
EDITOR_PERMS = ["transaction.create", "instrument.manage", "report.view", "transaction.view_shadow"]
VIEWER_PERMS = ["report.view", "transaction.view_shadow"]


async def _search(client, headers, q: str) -> dict[str, dict]:
    r = await client.get(f"{API}/search", params={"q": q}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [g["kind"] for g in body["groups"]] == KINDS
    return {g["kind"]: g for g in body["groups"]}


def _titles(groups: dict, kind: str) -> list[str]:
    return [h["title"] for h in groups[kind]["hits"]]


async def _entry(client, headers, b, desc, amount="100", day="2026-03-01", primary=None, **extra):
    line = {"amount": amount}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
    body = {
        "project_id": b["project"], "date": day, "currency": "USD", "status": "posted", "description": desc,
        "lines": [
            {"account_id": b["expense"], "direction": "debit", **line},
            {"account_id": b["cash"], "direction": "credit", **line},
        ],
    } | extra
    r = await client.post(f"{API}/transactions", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _member(client, own, org, sub, perms, role, project, level, *, shadow=False):
    headers = auth(signed(sub, org_id=org, org_role=role, permissions=perms))
    assert (await client.get(f"{API}/me", headers=headers)).status_code == 200
    r = await client.patch(
        f"{API}/members/{sub}/access",
        json={"can_view_shadow": shadow, "project_access": [{"project_id": project, "access_level": level}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    return headers


async def test_groups_always_present_in_order(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    await _search(client, own, "anything")


async def test_empty_query_returns_empty_groups(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "a")
    groups = await _search(client, own, "a")
    assert all(g["hits"] == [] and g["more"] is False for g in groups.values())


async def test_finds_entry_by_person_and_rough_amount(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "Paid Kofi", "520")
    await _entry(client, own, b, "Paid Ama", "520")
    found = await _search(client, own, "kofi 500")
    assert _titles(found, "transactions") == ["Paid Kofi"]
    hit = found["transactions"]["hits"][0]
    assert hit["amount"] == "520.0000" and hit["currency"] == "USD" and hit["project_name"] == "Book"
    assert (await _search(client, own, "kofi 700"))["transactions"]["hits"] == []


async def test_words_must_all_match(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "Kofi rent")
    assert _titles(await _search(client, own, "kofi rent"), "transactions") == ["Kofi rent"]
    assert _titles(await _search(client, own, "kofi school"), "transactions") == []


async def test_eight_and_more(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    for i in range(8):
        await _entry(client, own, b, f"Kofi {i}", day=f"2026-03-{i + 1:02d}")
    full = await _search(client, own, "kofi")
    assert len(full["transactions"]["hits"]) == 8 and full["transactions"]["more"] is False
    assert _titles(full, "transactions")[0] == "Kofi 7"  # newest first
    await _entry(client, own, b, "Kofi 8", day="2026-03-09")
    over = await _search(client, own, "kofi")
    assert len(over["transactions"]["hits"]) == 8 and over["transactions"]["more"] is True


async def test_member_without_project_finds_nothing(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    a = await book(client, own, "A")
    b = await book(client, own, "B")
    await _entry(client, own, b, "Kofi school fees")
    codes = await accounts_by_code(client, own)
    loan_acc = await make_account(client, own, "Kofi loan", parent_account_id=codes["2200"]["id"])
    interest = await make_account(client, own, "Kofi loan interest", parent_account_id=codes["5700"]["id"])
    r = await client.post(f"{API}/loans", headers=own, json={
        "name": "Kofi loan", "lender": "Kofi", "project_id": b["project"], "currency": "USD", "principal": "300",
        "annual_rate": "0", "tenure_months": 3, "first_due": "2027-01-05", "loan_account_id": loan_acc["id"],
        "interest_account_id": interest["id"], "pay_account_id": b["cash"]})
    assert r.status_code == 201, r.text
    ed = await _member(client, own, org, "ed", EDITOR_PERMS, "editor", a["project"], "editor")
    groups = await _search(client, ed, "kofi")
    for kind in ("transactions", "loans", "lendings", "recurring", "holdings"):
        assert groups[kind]["hits"] == [] and groups[kind]["more"] is False, kind
    assert _titles(await _search(client, own, "kofi"), "loans") == ["Kofi loan"]


async def test_hidden_part_never_matches(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "Gift for Kofi", "1000", primary="100")
    viewer = await _member(client, own, org, "vw", VIEWER_PERMS, "viewer", b["project"], "viewer")
    assert (await _search(client, viewer, "1000"))["transactions"]["hits"] == []
    assert _titles(await _search(client, own, "1000"), "transactions") == ["Gift for Kofi"]
    seen = (await _search(client, viewer, "kofi 100"))["transactions"]["hits"]
    assert [h["amount"] for h in seen] == ["100.0000"]


async def test_literal_wildcards(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "100%_fun")
    await _entry(client, own, b, "Gift shop")  # would match "%_" and "_f" if they were wildcards
    assert _titles(await _search(client, own, "%_"), "transactions") == ["100%_fun"]
    assert _titles(await _search(client, own, "_f"), "transactions") == ["100%_fun"]


async def test_voided_shown_deleted_hidden(env):
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    voided = await _entry(client, own, b, "Kofi voided")
    r = await client.post(f"{API}/transactions/{voided['id']}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 200, r.text
    gone = await _entry(client, own, b, "Kofi deleted")
    async with sys_sessions() as s:  # entries are only soft-deleted with their project; mark one directly
        await s.execute(text("UPDATE transaction SET deleted_at = now() WHERE id = CAST(:i AS uuid)"), {"i": gone["id"]})
        await s.commit()
    hits = (await _search(client, own, "kofi"))["transactions"]["hits"]
    assert [(h["title"], h["status"]) for h in hits] == [("Kofi voided", "void")]


async def test_loans_lendings_recurring_holdings(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    loan_acc = await make_account(client, own, "Ama car loan", parent_account_id=codes["2200"]["id"])
    interest = await make_account(client, own, "Ama car interest", parent_account_id=codes["5700"]["id"])
    r = await client.post(f"{API}/loans", headers=own, json={
        "name": "Ama car", "lender": "Bank", "project_id": b["project"], "currency": "USD", "principal": "300",
        "annual_rate": "0", "tenure_months": 3, "first_due": "2027-01-05", "loan_account_id": loan_acc["id"],
        "interest_account_id": interest["id"], "pay_account_id": b["cash"]})
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/lendings", headers=own, json={
        "person": "Ama", "project_id": b["project"], "currency": "USD", "lent_on": "2026-06-01", "amount": "310",
        "pay_account_id": b["cash"]})
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/recurring", headers=own, json={
        "name": "Ama rent", "project_id": b["project"], "currency": "USD", "mode": "draft", "frequency": "monthly",
        "interval": 1, "start_date": "2027-01-31", "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "290"},
            {"account_id": b["cash"], "direction": "credit", "amount": "290"}]})
    assert r.status_code == 201, r.text
    h = await client.post(f"{API}/holdings", headers=own, json={
        "name": "Ama shares", "kind": "stock", "project_id": b["project"], "currency": "USD", "symbol": "AMA"})
    assert h.status_code == 201, h.text
    r = await client.post(f"{API}/holdings/{h.json()['id']}/trades", headers=own, json={
        "kind": "buy", "on": "2026-02-01", "units": "1", "amount": "305", "pay_account_id": b["cash"]})
    assert r.status_code == 201, r.text
    found = await _search(client, own, "ama 300")
    assert _titles(found, "loans") == ["Ama car"]
    assert _titles(found, "lendings") == ["Ama"]
    assert _titles(found, "recurring") == ["Ama rent"]
    assert _titles(found, "holdings") == ["Ama shares"]
    far = await _search(client, own, "ama 900")
    assert all(far[k]["hits"] == [] for k in ("loans", "lendings", "recurring", "holdings"))


async def test_viewer_gets_no_recurring(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.post(f"{API}/recurring", headers=own, json={
        "name": "Kofi rent", "project_id": b["project"], "currency": "USD", "mode": "draft", "frequency": "monthly",
        "interval": 1, "start_date": "2027-01-31", "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "290"},
            {"account_id": b["cash"], "direction": "credit", "amount": "290"}]})
    assert r.status_code == 201, r.text
    viewer = await _member(client, own, org, f"vw-{uuid.uuid4().hex[:6]}", VIEWER_PERMS, "viewer", b["project"], "viewer")
    assert (await _search(client, viewer, "kofi"))["recurring"]["hits"] == []
    assert _titles(await _search(client, own, "kofi"), "recurring") == ["Kofi rent"]
