"""Global search: one box over entries, loans, money lent, recurring, deposits and more.

Every group must follow the visibility rule of the record's own screen; nothing a person cannot
open may show up as a result, a count or a ``more`` flag.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.integration.helpers import API, TEST_DB_URL, accounts_by_code, auth, book, make_account, make_org, signed
from tests.integration.test_nominees import _open_nominee, _project_world, mails  # noqa: F401  (fixture)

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


async def _ama_records(client, own):
    """A loan, money lent, a recurring entry and a deposit, all about Ama and near 300."""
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
    return b


async def test_loans_lendings_recurring_holdings(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    await _ama_records(client, own)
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


# --- accounts, payees, to-dos and nominee mode -------------------------------------------------------
async def test_name_only_kinds_ignore_amount(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    await book(client, own)
    assert (await client.post(f"{API}/payees", json={"name": "Kofi"}, headers=own)).status_code == 201
    await make_account(client, own, "Kofi savings", "asset")
    found = await _search(client, own, "kofi 500")
    assert _titles(found, "payees") == ["Kofi"] and _titles(found, "accounts") == ["Kofi savings"]
    only_amount = await _search(client, own, "500")
    assert only_amount["payees"]["hits"] == [] and only_amount["accounts"]["hits"] == []


async def test_hidden_payee_and_private_account_not_found(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    a = await book(client, own, "A")
    b = await book(client, own, "B")
    payee = (await client.post(f"{API}/payees", json={"name": "Mensah"}, headers=own)).json()["id"]
    fund = await make_account(client, own, "Mensah fund", "expense")
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": "2026-03-01", "currency": "USD", "status": "posted", "payee_id": payee,
        "lines": [{"account_id": fund["id"], "direction": "debit", "amount": "10"},
                  {"account_id": b["cash"], "direction": "credit", "amount": "10"}]})
    assert r.status_code == 201, r.text
    ed = await _member(client, own, org, "ed", EDITOR_PERMS, "editor", a["project"], "editor")
    theirs = await _search(client, ed, "mensah")
    assert theirs["payees"]["hits"] == [] and theirs["accounts"]["hits"] == []
    mine = await _search(client, own, "mensah")
    assert _titles(mine, "payees") == ["Mensah"] and _titles(mine, "accounts") == ["Mensah fund"]


async def test_codes_hidden_from_limited_member(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    a = await book(client, own, "A")
    savings = await make_account(client, own, "Kofi savings", "asset")
    ed = await _member(client, own, org, "ed", EDITOR_PERMS, "editor", a["project"], "editor")
    assert (await _search(client, ed, savings["code"]))["accounts"]["hits"] == []
    for hit in (await _search(client, ed, "kofi"))["accounts"]["hits"]:
        assert savings["code"] not in hit["subtitle"] and savings["code"] not in hit["title"]
    assert _titles(await _search(client, own, savings["code"]), "accounts") == ["Kofi savings"]


async def test_only_me_todo_private(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    folder = (await client.post(f"{API}/todo-folders", json={"name": "Mine", "project_id": None}, headers=own)).json()["id"]
    r = await client.post(f"{API}/todos", json={"title": "Call Kofi", "folder_id": folder}, headers=own)
    assert r.status_code == 201, r.text
    admin = auth(signed("adm", org_id=org, org_role="admin", permissions=EDITOR_PERMS))
    assert (await client.get(f"{API}/me", headers=admin)).status_code == 200
    assert (await _search(client, admin, "kofi"))["todos"]["hits"] == []
    mine = (await _search(client, own, "kofi"))["todos"]["hits"]
    assert [h["title"] for h in mine] == ["Call Kofi"] and mine[0]["folder_id"] == folder  # opens that folder


async def _nominee_world(client, mails, **nomination):
    w = await _project_world(client)
    own, india = w["own"], w["India"]["project"]
    folder = (await client.post(f"{API}/todo-folders", json={"name": "India jobs", "project_id": india}, headers=own)).json()["id"]
    assert (await client.post(f"{API}/todos", json={"title": "India call", "folder_id": folder}, headers=own)).status_code == 201
    codes = w["codes"]
    r = await client.post(f"{API}/recurring", headers=own, json={
        "name": "India rent", "project_id": india, "currency": "INR", "mode": "draft", "frequency": "monthly",
        "interval": 1, "start_date": "2027-01-31", "lines": [
            {"account_id": codes["5300"], "direction": "debit", "amount": "290"},
            {"account_id": codes["1120"], "direction": "credit", "amount": "290"}]})
    assert r.status_code == 201, r.text
    view = await _open_nominee(client, own, w["nom"], w["nom_sub"], mails, **nomination)
    return w, view


async def test_nominee_view(env, mails):
    client, _, _ = env
    w, view = await _nominee_world(client, mails)
    assert _titles(await _search(client, w["own"], "india"), "todos") == ["India call"]
    seen = await _search(client, view, "india")
    assert seen["loans"]["hits"] and seen["todos"]["hits"] == [] and seen["recurring"]["hits"] == []
    assert sorted(_titles(await _search(client, view, "car"), "loans")) == ["India car", "UAE car"]


async def test_project_nominee_limited(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails,
                               all_projects=False, project_ids=[w["India"]["project"]])
    assert _titles(await _search(client, view, "car"), "loans") == ["India car"]
    assert _titles(await _search(client, view, "friend"), "lendings") == ["India friend"]


async def test_role_without_loan_screens_finds_no_loans_lendings_or_deposits(env):
    # the Loans and Investments screens need transaction.create or report.view; search follows them
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await _ama_records(client, own)
    bare = await _member(client, own, org, f"cr-{uuid.uuid4().hex[:6]}", ["transaction.view_shadow"], "viewer", b["project"], "viewer", shadow=True)
    assert (await client.get(f"{API}/loans", headers=bare)).status_code == 403
    found = await _search(client, bare, "ama")
    assert all(found[k]["hits"] == [] for k in ("loans", "lendings", "holdings"))
    reader = await _member(client, own, org, f"rv-{uuid.uuid4().hex[:6]}", ["report.view", "transaction.view_shadow"], "viewer", b["project"], "viewer", shadow=True)
    seen = await _search(client, reader, "ama")
    assert all(len(seen[k]["hits"]) == 1 for k in ("loans", "lendings", "holdings"))


async def test_answer_carries_the_words_and_amount_range_it_used(env):
    # "See all in Transactions" hands these to the Transactions screen, so both lists agree
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    r = await client.get(f"{API}/search", params={"q": "Kofi INV12 500"}, headers=own)
    body = r.json()
    assert body["words"] == ["kofi", "inv12"]
    assert Decimal(body["amount_min"]) == Decimal("450")
    assert Decimal(body["amount_max"]) == Decimal("550")
    words_only = (await client.get(f"{API}/search", params={"q": "kofi"}, headers=own)).json()
    assert words_only["amount_min"] is None and words_only["amount_max"] is None


async def test_transactions_list_search_matches_every_word_in_any_order(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await _entry(client, own, b, "Kofi rent for March")
    await _entry(client, own, b, "Kofi school fees")
    r = await client.get(f"{API}/transactions", params={"q": "rent kofi"}, headers=own)
    assert r.status_code == 200, r.text
    assert [t["description"] for t in r.json()] == ["Kofi rent for March"]
