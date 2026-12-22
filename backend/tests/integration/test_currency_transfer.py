"""Money sent in one currency and received in another: one save, two linked entries.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from tests.integration.helpers import (
    API, EDITOR_PERMS, TEST_DB_URL, accounts_by_code, add_rate, auth, make_account, make_org,
    make_project, post_lines, signed,
)
from tests.integration.test_statements import report, value

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

DAY = "2026-03-05"
DRAWER = "part of a transfer between currencies"


async def world(client):
    """Personal (GBP) pays from Barclays; House (GHS) receives into an Accra account."""
    own, org = await make_org(client, currency="GBP")
    personal = await make_project(client, own, "Personal", "GBP")
    house = await make_project(client, own, "House in Accra", "GHS")
    bank = await make_account(client, own, "Barclays", "asset", currency="GBP", is_cash=True)
    accra = await make_account(client, own, "House account", "asset", currency="GHS", is_cash=True)
    await add_rate(client, own, "GBP", "GHS", "19.6", "2026-01-01")
    return {"own": own, "org": org, "personal": personal, "house": house,
            "bank": bank["id"], "accra": accra["id"]}


def body(w, **over):
    b = {
        "date": DAY, "fee": "4",
        "sent": {"project_id": w["personal"], "account_id": w["bank"], "currency": "GBP", "amount": "2000"},
        "arrived": {"project_id": w["house"], "account_id": w["accra"], "currency": "GHS", "amount": "39000"},
    }
    for key in ("sent", "arrived"):
        b[key] = b[key] | over.pop(key, {})
    return b | over


async def send(client, w, headers=None, **over):
    r = await client.post(f"{API}/currency-transfers", json=body(w, **over), headers=headers or w["own"])
    assert r.status_code == 201, r.text
    return r.json()


async def balances(client, headers):
    return {a["name"]: D(a["current_balance"] or 0) for a in (await client.get(f"{API}/accounts", headers=headers)).json()}


async def entries(client, headers, **params):
    return (await client.get(f"{API}/transactions", params=params, headers=headers)).json()


async def get(client, headers, txn_id):
    r = await client.get(f"{API}/transactions/{txn_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def member(client, sysdb, w, access: dict[str, str]):
    """An editor who can open only the projects in ``access``."""
    sub = f"m-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=w["org"], org_role="member", permissions=EDITOR_PERMS))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sysdb() as s:
        for project, level in access.items():
            await s.execute(text(
                "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
                "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), CAST(:lv AS project_access_level) "
                "FROM household_member m JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"),
                {"p": project, "s": sub, "lv": level})
        await s.commit()
    return h


# --- booking --------------------------------------------------------------------------------------


async def test_the_worked_example(env):
    client, _, _ = env
    w = await world(client)
    t = await send(client, w)
    sent, arrived = t["sent"], t["arrived"]
    assert (sent["currency"], arrived["currency"]) == ("GBP", "GHS")
    assert sent["date"] == arrived["date"] == DAY and sent["status"] == arrived["status"] == "posted"
    assert sent["is_transfer"] and sent["transfer_other_id"] == arrived["id"]
    assert arrived["is_transfer"] and arrived["transfer_other_id"] == sent["id"]
    assert sent["description"] == "Currency transfer sent"
    assert arrived["description"] == "Currency transfer received"
    bal = await balances(client, w["own"])
    assert bal["Barclays"] == -2004 and bal["House account"] == 39000
    assert bal["Exchange loss and gain"] == 4

    pl = await report(client, w["own"], "profit-loss", currency_view="other", currency="GBP")
    assert value(pl, "total:expense") == 4 and value(pl, "total:income") == 0
    names = {a["name"]: a for a in (await client.get(f"{API}/accounts", headers=w["own"])).json()}
    assert names["Exchange loss and gain"]["type"] == "expense"
    assert names["Currency exchange"]["type"] == "equity" and names["Currency exchange"]["system_locked"]


@pytest.mark.parametrize("currency", ["GBP", "GHS"])
async def test_reports_stay_balanced(env, currency):
    client, _, _ = env
    w = await world(client)
    await send(client, w)
    for params in ({}, {"project_ids": w["personal"]}, {"project_ids": w["house"]}):
        bs = await report(client, w["own"], "balance-sheet", currency_view="other", currency=currency, **params)
        assert bs["balanced"] is True and bs["complete"], params
        tb = await report(client, w["own"], "trial-balance", currency_view="other", currency=currency, **params)
        assert tb["balanced"] is True, params
        cf = await report(client, w["own"], "cash-flow-statement", currency_view="other", currency=currency, **params)
        assert cf["complete"], params
        assert value(cf, "cash_opening", "total:net") + value(cf, "net_movement", "total:net") + value(
            cf, "fx_difference", "total:net") == value(cf, "cash_closing", "total:net"), params


async def test_the_rate_cost_is_equity_not_spending(env):
    client, _, _ = env
    w = await world(client)
    await send(client, w, fee="0")
    bs = await report(client, w["own"], "balance-sheet", currency_view="other", currency="GHS")
    pl = await report(client, w["own"], "profit-loss", currency_view="other", currency="GHS")
    exchange = next(a["id"] for a in (await client.get(f"{API}/accounts", headers=w["own"])).json() if a["name"] == "Currency exchange")
    assert value(bs, f"equity:{exchange}") == -200  # 39,000 for 2,000 at 19.60
    assert value(pl, "total:expense") == 0
    assert "Exchange loss and gain" not in await balances(client, w["own"])  # only made when a fee needs it


async def test_a_typed_description_is_on_both_and_other_details_on_the_sending_half(env):
    client, _, _ = env
    w = await world(client)
    t = await send(client, w, description="For the roof", notes="via Barclays app", reference_no="TX9")
    assert t["sent"]["description"] == t["arrived"]["description"] == "For the roof"
    assert (t["sent"]["notes"], t["sent"]["reference_no"]) == ("via Barclays app", "TX9")
    assert t["arrived"]["notes"] is None and t["arrived"]["reference_no"] is None


async def test_refused_transfers_save_nothing(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    expense = (await accounts_by_code(client, own))["5300"]["id"]

    async def refused(expected, **over):
        r = await client.post(f"{API}/currency-transfers", json=body(w, **over), headers=own)
        assert r.status_code == expected, r.text
        return r.json()

    await refused(422, sent={"amount": "0"})
    await refused(422, arrived={"amount": "0.00001"})
    await refused(422, fee="-1")
    await refused(422, sent={"amount": "NaN"})
    await refused(422, arrived={"currency": "GBP"})  # the same currency twice
    await refused(422, arrived={"currency": "USD"})  # the account holds only GHS
    await refused(422, sent={"account_id": expense})
    await refused(422, sent={"account_id": w["accra"], "currency": "GHS"}, arrived={"currency": "GBP"})
    await refused(422, sent={"split_mode": "percent", "split_percent": "50"})
    await refused(422, status="draft")
    await refused(400, arrived={"project_id": str(uuid.uuid4())})
    # no rate from USD to the project's cedis: refused although the sending half was fine
    usd = await make_account(client, own, "Dollar account", "asset", currency="USD")
    r = await refused(422, arrived={"account_id": usd["id"], "currency": "USD"})
    assert "USD to GHS" in r["detail"]
    assert await entries(client, own) == []


async def test_nobody_posts_to_the_exchange_account_by_hand(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    await send(client, w)
    accounts = (await client.get(f"{API}/accounts", headers=own)).json()
    exchange = next(a for a in accounts if a["name"] == "Currency exchange")
    fee = next(a for a in accounts if a["name"] == "Exchange loss and gain")
    for status in ("posted", "draft"):
        r = await post_lines(client, own, w["personal"], [(exchange["id"], "debit", "5"), (w["bank"], "credit", "5")], currency="GBP", status=status)
        assert r.status_code == 400 and "transfers between currencies" in r.json()["detail"]
    r = await client.post(f"{API}/accounts", json={"name": "Sub", "parent_account_id": exchange["id"]}, headers=own)
    assert r.status_code == 400
    r = await client.patch(f"{API}/accounts/{exchange['id']}", json={"opening_balance": "10"}, headers=own)
    assert r.status_code == 400
    r = await client.patch(f"{API}/accounts/{exchange['id']}", json={"currency": "GBP"}, headers=own)
    assert r.status_code == 400
    r = await client.patch(f"{API}/accounts/{w['bank']}", json={"parent_account_id": exchange["id"]}, headers=own)
    assert r.status_code == 400
    # the fee account is an ordinary one
    r = await post_lines(client, own, w["personal"], [(fee["id"], "debit", "5"), (w["bank"], "credit", "5")], currency="GBP")
    assert r.status_code == 201, r.text


async def test_the_fee_account_is_found_again_after_a_rename_and_an_existing_one_is_used(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    mine = await make_account(client, own, "exchange Loss and gain", "expense")
    await send(client, w)
    assert (await balances(client, own))["exchange Loss and gain"] == 4
    r = await client.patch(f"{API}/accounts/{mine['id']}", json={"name": "FX fees"}, headers=own)
    assert r.status_code == 200, r.text
    await send(client, w)
    bal = await balances(client, own)
    assert bal["FX fees"] == 8 and "Exchange loss and gain" not in bal


async def test_the_new_accounts_leave_room_for_the_templates(env):
    client, _, _ = env
    w = await world(client)
    await send(client, w)
    r = await client.post(f"{API}/accounts/apply-template", json={"template": "family"}, headers=w["own"])
    if r.status_code == 422:
        r = await client.post(f"{API}/accounts/apply-template", params={"template": "family"}, headers=w["own"])
    assert r.status_code == 200, r.text
    assert (await accounts_by_code(client, w["own"]))["5800"]["name"] == "Family"


async def test_two_first_transfers_at_once_make_one_of_each_account(env):
    client, _, _ = env
    w = await world(client)
    got = await asyncio.gather(*[client.post(f"{API}/currency-transfers", json=body(w), headers=w["own"]) for _ in range(4)])
    assert [r.status_code for r in got] == [201] * 4, [r.text for r in got]
    names = [a["name"] for a in (await client.get(f"{API}/accounts", headers=w["own"])).json()]
    assert names.count("Currency exchange") == 1 and names.count("Exchange loss and gain") == 1


# --- changing -------------------------------------------------------------------------------------


@pytest.mark.parametrize("half", ["sent", "arrived"])
async def test_void_cancels_both(env, half):
    client, _, _ = env
    w = await world(client)
    t = await send(client, w)
    other = "arrived" if half == "sent" else "sent"
    r = await client.post(f"{API}/transactions/{t[half]['id']}/void", json={"reason": "typed twice"}, headers=w["own"])
    assert r.status_code == 200, r.text
    a, b = await get(client, w["own"], t[half]["id"]), await get(client, w["own"], t[other]["id"])
    assert (a["status"], a["void_reason"]) == ("void", "typed twice")
    # the reason typed on one half is not shown in the other project
    assert (b["status"], b["void_reason"]) == ("void", "currency transfer cancelled")
    bal = await balances(client, w["own"])
    assert bal["Barclays"] == bal["House account"] == bal["Exchange loss and gain"] == 0


@pytest.mark.parametrize("half", ["sent", "arrived"])
async def test_reverse_mirrors_both_and_the_reversal_is_a_pair(env, half):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    r = await client.post(f"{API}/transactions/{t[half]['id']}/reverse", json={"date": "2026-04-01"}, headers=own)
    assert r.status_code == 201, r.text
    rev = r.json()
    assert rev["reversal_of_id"] == t[half]["id"] and rev["is_transfer"]
    twin = await get(client, own, rev["transfer_other_id"])
    assert twin["reversal_of_id"] == t["arrived" if half == "sent" else "sent"]["id"] and twin["date"] == "2026-04-01"
    bal = await balances(client, own)
    assert bal["Barclays"] == bal["House account"] == 0
    for one in t.values():
        assert (await client.post(f"{API}/transactions/{one['id']}/reverse", json={}, headers=own)).status_code == 409
        assert (await client.post(f"{API}/transactions/{one['id']}/void", json={"reason": "x"}, headers=own)).status_code == 409
    # cancelling the reversal brings both halves back
    assert (await client.post(f"{API}/transactions/{twin['id']}/void", json={"reason": "x"}, headers=own)).status_code == 200
    bal = await balances(client, own)
    assert bal["Barclays"] == -2004 and bal["House account"] == 39000


@pytest.mark.parametrize("half", ["sent", "arrived"])
async def test_correct_replaces_both(env, half):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    # the ordinary correction would change one half only
    single = {"project_id": w["personal"], "date": DAY, "currency": "GBP", "status": "posted", "lines": [
        {"account_id": w["bank"], "direction": "credit", "amount": "1"}, {"account_id": w["bank"], "direction": "debit", "amount": "1"}]}
    assert (await client.post(f"{API}/transactions/{t[half]['id']}/correct", json=single, headers=own)).status_code == 409
    r = await client.post(f"{API}/transactions/{t[half]['id']}/correct-transfer", json=body(w, arrived={"amount": "39200"}, fee="5"), headers=own)
    assert r.status_code == 201, r.text
    new = r.json()
    for side in ("sent", "arrived"):
        assert new[side]["replaces_id"] == t[side]["id"]
        old = await get(client, own, t[side]["id"])
        assert old["status"] == "void" and old["replaced_by_id"] == new[side]["id"]
    bal = await balances(client, own)
    assert bal["Barclays"] == -2005 and bal["House account"] == 39200 and bal["Exchange loss and gain"] == 5
    # a refused correction leaves the pair as it was
    r = await client.post(f"{API}/transactions/{new[half]['id']}/correct-transfer", json=body(w, arrived={"currency": "USD"}), headers=own)
    assert r.status_code == 422
    assert (await get(client, own, new["sent"]["id"]))["status"] == "posted"


async def test_an_ordinary_entry_is_not_corrected_as_a_transfer(env):
    client, _, _ = env
    w = await world(client)
    codes = await accounts_by_code(client, w["own"])
    e = (await post_lines(client, w["own"], w["personal"], [(codes["5300"]["id"], "debit", "5"), (w["bank"], "credit", "5")], currency="GBP")).json()
    assert e["is_transfer"] is False and e["transfer_other_id"] is None
    r = await client.post(f"{API}/transactions/{e['id']}/correct-transfer", json=body(w), headers=w["own"])
    assert r.status_code == 409


async def test_locked_books_block_void_and_correct_but_not_reverse(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    r = await client.put(f"{API}/households/current/lock-date", json={"lock_date": "2026-03-31"}, headers=own)
    assert r.status_code == 200, r.text
    one = t["arrived"]["id"]
    assert (await client.post(f"{API}/transactions/{one}/void", json={"reason": "x"}, headers=own)).status_code == 409
    assert (await client.post(f"{API}/transactions/{one}/correct-transfer", json=body(w, date="2026-04-02"), headers=own)).status_code == 409
    assert (await client.post(f"{API}/currency-transfers", json=body(w), headers=own)).status_code == 409
    assert (await client.post(f"{API}/transactions/{one}/reverse", json={"date": "2026-04-02"}, headers=own)).status_code == 201


async def test_a_reconciled_half_holds_the_other(env):
    client, sysdb, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    line = next(ln["id"] for ln in t["sent"]["lines"] if ln["account_id"] == w["bank"])
    async with sysdb() as s:
        cols = (await s.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name='reconciliation' "
            "AND is_nullable='NO' AND column_default IS NULL"))).scalars().all()
        known = {"id": "gen_random_uuid()", "household_id": "a.household_id", "account_id": "a.id", "currency": "'GBP'",
                 "statement_date": "DATE '2026-03-31'", "created_at": "now()", "updated_at": "now()"}
        names = [*cols, "completed_at"]
        values = [known.get(c, "0") for c in cols] + ["now()"]
        rid = (await s.execute(text(
            f"INSERT INTO reconciliation ({','.join(names)}) SELECT {','.join(values)} FROM account a WHERE a.id = CAST(:a AS uuid) RETURNING id"),
            {"a": w["bank"]})).scalar_one()
        await s.execute(text("UPDATE transaction_line SET reconciliation_id = :r WHERE id = CAST(:l AS uuid)"), {"r": rid, "l": line})
        await s.commit()
    one = t["arrived"]["id"]
    assert (await client.post(f"{API}/transactions/{one}/void", json={"reason": "x"}, headers=own)).status_code == 409
    assert (await client.post(f"{API}/transactions/{one}/correct-transfer", json=body(w), headers=own)).status_code == 409
    assert (await get(client, own, one))["status"] == "posted"


# --- who may, and who sees what -------------------------------------------------------------------


async def test_rights_are_needed_on_both_projects(env):
    client, sysdb, _ = env
    w = await world(client)
    t = await send(client, w)
    for access in ({w["house"]: "editor"}, {w["house"]: "editor", w["personal"]: "viewer"}):
        h = await member(client, sysdb, w, access)
        r = await client.post(f"{API}/currency-transfers", json=body(w), headers=h)
        assert r.status_code == 403, r.text
        one = t["arrived"]["id"]
        for path, payload in (("void", {"reason": "x"}), ("reverse", {}), ("correct-transfer", body(w))):
            r = await client.post(f"{API}/transactions/{one}/{path}", json=payload, headers=h)
            assert r.status_code == 403 and DRAWER in r.json()["detail"], (path, r.text)
    assert len(await entries(client, w["own"])) == 2
    both = await member(client, sysdb, w, {w["house"]: "editor", w["personal"]: "editor"})
    await send(client, w, headers=both)
    assert (await client.post(f"{API}/transactions/{t['arrived']['id']}/void", json={"reason": "x"}, headers=both)).status_code == 200


async def test_the_other_side_leaves_no_trace(env):
    client, sysdb, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w, notes="from Barclays")
    fixed = (await client.post(f"{API}/transactions/{t['sent']['id']}/correct-transfer", json=body(w, arrived={"amount": "39100"}), headers=own)).json()
    r = await client.post(f"{API}/transactions/{fixed['sent']['id']}/void", json={"reason": "Barclays recalled it"}, headers=own)
    assert r.status_code == 200
    last = await send(client, w, sent={"amount": "1777"}, fee="3")
    rev = (await client.post(f"{API}/transactions/{last['sent']['id']}/reverse", json={}, headers=own)).json()
    h = await member(client, sysdb, w, {w["house"]: "editor"})
    mine = await entries(client, h)
    assert len(mine) == 4 and all(e["is_transfer"] and e["transfer_other_id"] is None for e in mine)
    seen = [json.dumps(mine)]
    for e in mine:
        seen.append((await client.get(f"{API}/transactions/{e['id']}", headers=h)).text)
        seen.append((await client.get(f"{API}/transactions/{e['id']}/history", headers=h)).text)
        seen.append((await client.post(f"{API}/transactions/{e['id']}/void", json={"reason": "x"}, headers=h)).text)
    seen.append((await client.get(f"{API}/activity", headers=h)).text)
    exchange = next(a["id"] for a in (await client.get(f"{API}/accounts", headers=own)).json() if a["name"] == "Currency exchange")
    for account in (w["accra"], exchange):
        r = await client.get(f"{API}/accounts/{account}/ledger", headers=h)
        assert r.status_code == 200, r.text
        seen.append(r.text)
    # the balance reports need every project, so only this one opens for them
    seen.append(json.dumps(await report(client, h, "profit-loss", currency_view="project")))
    secrets = [w["personal"], "GBP", "2000", "2004", "1777", "1780", rev["id"], "recalled",
               *[x["sent"]["id"] for x in (t, fixed, last)]]
    for i, blob in enumerate(seen):
        for s in secrets:
            assert s not in blob, (i, s, blob[:600])


async def test_someone_with_both_projects_gets_the_link(env):
    client, sysdb, _ = env
    w = await world(client)
    t = await send(client, w)
    h = await member(client, sysdb, w, {w["house"]: "viewer", w["personal"]: "viewer"})
    assert (await get(client, h, t["arrived"]["id"]))["transfer_other_id"] == t["sent"]["id"]


# --- backup ---------------------------------------------------------------------------------------


async def test_a_backup_keeps_the_pair_beside_the_original(env):
    client, _, _ = env
    w = await world(client)
    t = await send(client, w)
    data = await client.get(f"{API}/export/data", headers=w["own"])
    assert data.status_code == 200, data.text
    new, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=new, files={"file": ("b.json", data.content, "application/json")})
    assert r.status_code == 200, r.text
    got = {e["currency"]: e for e in await entries(client, new)}
    assert got["GBP"]["transfer_other_id"] == got["GHS"]["id"] and got["GHS"]["transfer_other_id"] == got["GBP"]["id"]
    assert got["GBP"]["id"] != t["sent"]["id"]
    assert (await client.post(f"{API}/transactions/{got['GHS']['id']}/void", json={"reason": "x"}, headers=new)).status_code == 200
    bal = await balances(client, new)
    assert bal["Barclays"] == bal["House account"] == 0
    assert (await balances(client, w["own"]))["Barclays"] == -2004


@pytest.mark.parametrize("damage", ["lone half", "three halves", "same currency"])
async def test_a_backup_with_a_broken_pair_is_refused(env, damage):
    client, _, _ = env
    w = await world(client)
    await send(client, w)
    data = json.loads((await client.get(f"{API}/export/data", headers=w["own"])).content)
    rows = data["tables"]["transaction"]
    if damage == "lone half":
        rows[0]["transfer_id"] = None
    elif damage == "three halves":
        rows.append(rows[0] | {"id": str(uuid.uuid4()), "currency": "USD"})
    else:
        rows[0]["currency"] = rows[1]["currency"]
    new, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=new, files={"file": ("b.json", json.dumps(data), "application/json")})
    assert r.status_code == 400 and "transfer between currencies" in r.json()["detail"], r.text


# --- from the review ------------------------------------------------------------------------------


async def test_turning_a_transfer_round_keeps_the_receipt_and_links_in_their_projects(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    r = await client.post(f"{API}/transactions/{t['sent']['id']}/attachment", headers=own,
                          files={"file": ("barclays.pdf", b"%PDF-1.4 receipt", "application/pdf")})
    assert r.status_code == 200, r.text
    turned = {"date": DAY, "sent": body(w)["arrived"], "arrived": body(w)["sent"]}
    r = await client.post(f"{API}/transactions/{t['sent']['id']}/correct-transfer", json=turned, headers=own)
    assert r.status_code == 201, r.text
    house, personal = r.json()["sent"], r.json()["arrived"]
    assert (house["project_id"], house["has_attachment"], house["replaces_id"]) == (w["house"], False, t["arrived"]["id"])
    assert (personal["project_id"], personal["has_attachment"], personal["replaces_id"]) == (w["personal"], True, t["sent"]["id"])


async def test_an_ordinary_correction_keeps_the_receipt(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    await client.post(f"{API}/transactions/{t['sent']['id']}/attachment", headers=own,
                      files={"file": ("barclays.pdf", b"%PDF-1.4 receipt", "application/pdf")})
    r = await client.post(f"{API}/transactions/{t['arrived']['id']}/correct-transfer", json=body(w, fee="5"), headers=own)
    assert (r.json()["sent"]["has_attachment"], r.json()["arrived"]["has_attachment"]) == (True, False)


async def test_an_import_cannot_post_to_the_exchange_account(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    await send(client, w)
    exchange = next(a["id"] for a in (await client.get(f"{API}/accounts", headers=own)).json() if a["name"] == "Currency exchange")
    row = {"date": DAY, "payee_name": "X", "amount": "5", "account_id": exchange}
    r = await client.post(f"{API}/transactions/import/confirm", headers=own, json={
        "project_id": w["personal"], "source_account_id": w["bank"], "currency": "GBP", "rows": [row]})
    assert r.status_code == 400 and "transfers between currencies" in r.text, r.text
    assert len(await entries(client, own)) == 2


@pytest.mark.parametrize("path", ["void", "reverse", "correct-transfer"])
async def test_changes_from_both_sides_at_once_happen_once(env, path):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    payload = {"void": {"reason": "x"}, "reverse": {"date": "2026-04-01"}, "correct-transfer": body(w, arrived={"amount": "39200"})}[path]
    for _ in range(3):
        t = await send(client, w)
        got = await asyncio.gather(*[
            client.post(f"{API}/transactions/{t[half]['id']}/{path}", json=payload, headers=own)
            for half in ("sent", "arrived", "sent", "arrived")])
        codes = sorted(r.status_code for r in got)
        assert codes == [201 if path != "void" else 200, 409, 409, 409], [r.text[:200] for r in got]


async def test_the_fee_account_stays_usable(env):
    client, _, _ = env
    w = await world(client)
    own = w["own"]
    t = await send(client, w)
    fee = next(a for a in (await client.get(f"{API}/accounts", headers=own)).json() if a["name"] == "Exchange loss and gain")
    r = await client.post(f"{API}/accounts", json={"name": "Wise fees", "parent_account_id": fee["id"]}, headers=own)
    assert r.status_code == 400
    r = await client.patch(f"{API}/accounts/{fee['id']}", json={"currency": "GBP"}, headers=own)
    assert r.status_code == 400
    await client.post(f"{API}/transactions/{t['sent']['id']}/void", json={"reason": "x"}, headers=own)
    r = await client.patch(f"{API}/accounts/{fee['id']}", json={"is_active": False}, headers=own)
    assert r.status_code == 200, r.text
    await send(client, w)
    listed = {a["name"]: a["is_active"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert listed["Exchange loss and gain"] is True


async def test_the_reader_is_told_whether_they_may_change_the_pair(env):
    client, sysdb, _ = env
    w = await world(client)
    t = await send(client, w)
    one = t["arrived"]["id"]
    assert t["arrived"]["transfer_can_change"] is True
    look = await member(client, sysdb, w, {w["house"]: "editor", w["personal"]: "viewer"})
    assert (await get(client, look, one))["transfer_can_change"] is False
    alone = await member(client, sysdb, w, {w["house"]: "editor"})
    assert (await get(client, alone, one))["transfer_can_change"] is False
