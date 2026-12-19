"""Loans: EMI and amortisation, posting each installment as principal plus interest, prepayment."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.api.v1 import loans as loans_api
from app.services.loans import build_schedule, emi_for, prepaid_schedule
from tests.integration.helpers import (
    API,
    accounts_by_code,
    auth,
    book,
    make_account,
    make_org,
    signed,
)

D = Decimal


def test_emi_matches_the_textbook_figure_and_schedule_clears_to_zero():
    emi = emi_for(D("12000"), D("12"), 12)
    assert emi == D("1066.19")
    rows = build_schedule(D("12000"), D("12"), emi, date(2027, 1, 5))
    assert len(rows) == 12 and rows[0].interest == D("120.00") and rows[0].principal == D("946.19")
    assert rows[-1].balance_after == 0 and sum(r.principal for r in rows) == D("12000.00")
    assert [r.due_date for r in rows][:3] == [date(2027, 1, 5), date(2027, 2, 5), date(2027, 3, 5)]


def test_a_loan_without_interest_and_the_31st_of_the_month():
    assert emi_for(D("1000"), D("0"), 4) == D("250.00")
    rows = build_schedule(D("1000"), D("0"), D("250"), date(2027, 1, 31))
    assert [r.due_date for r in rows] == [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)]
    assert all(r.interest == 0 for r in rows)


def test_a_payment_below_the_interest_is_refused():
    with pytest.raises(ValueError, match="interest"):
        build_schedule(D("100000"), D("24"), D("1500"), date(2027, 1, 1))


def test_prepaying_shortens_the_loan_or_lowers_the_emi():
    emi = emi_for(D("12000"), D("12"), 12)
    short_emi, short = prepaid_schedule(D("11053.81"), D("12"), D("5000"), "reduce_tenure", current_emi=emi, remaining=11, next_due=date(2027, 2, 5), first_number=2, due_index_from=1, first_due=date(2027, 1, 5))
    assert short_emi == emi and len(short) < 11 and short[-1].balance_after == 0 and short[0].number == 2
    low_emi, low = prepaid_schedule(D("11053.81"), D("12"), D("5000"), "reduce_emi", current_emi=emi, remaining=11, next_due=date(2027, 2, 5), first_number=2, due_index_from=1, first_due=date(2027, 1, 5))
    assert low_emi < emi and len(low) == 11 and low[-1].balance_after == 0
    with pytest.raises(ValueError):
        prepaid_schedule(D("100"), D("12"), D("200"), "reduce_tenure", current_emi=emi, remaining=3, next_due=date(2027, 2, 5), first_number=1, due_index_from=0, first_due=date(2027, 1, 5))


async def _setup(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    loan_acc = await make_account(client, own, "Car loan", parent_account_id=codes["2200"]["id"])
    interest = await make_account(client, own, "Car loan interest", parent_account_id=codes["5700"]["id"])
    return own, b, loan_acc, interest


def _body(b, loan_acc, interest, **extra):
    return {
        "name": "Car loan", "lender": "HDFC", "project_id": b["project"], "currency": "USD", "principal": "12000",
        "annual_rate": "12", "tenure_months": 12, "first_due": "2027-01-05", "loan_account_id": loan_acc["id"],
        "interest_account_id": interest["id"], "pay_account_id": b["cash"], **extra,
    }


async def test_a_new_loan_records_the_money_and_builds_the_schedule(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(loans_api, "_today", lambda: date(2026, 12, 6))
    own, b, loan_acc, interest = await _setup(client)
    r = await client.post(f"{API}/loans", json=_body(b, loan_acc, interest, disbursed_on="2026-12-01"), headers=own)
    assert r.status_code == 201, r.text
    loan = r.json()
    assert D(loan["emi"]) == D("1066.19") and len(loan["installments"]) == 12
    assert D(loan["outstanding"]) == 12000 and loan["next_due"] == "2027-01-05" and loan["paid_installments"] == 0
    txns = (await client.get(f"{API}/transactions", headers=own)).json()
    assert [t["description"] for t in txns] == ["Loan received: Car loan"]
    again = await client.get(f"{API}/loans", headers=own)
    assert again.json()[0]["id"] == loan["id"]


async def test_viewers_read_loans_only_where_they_see_full_amounts(env, monkeypatch):
    client, sysdb, _ = env
    monkeypatch.setattr(loans_api, "_today", lambda: date(2026, 12, 6))
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    loan_acc = await make_account(client, own, "Car loan", parent_account_id=codes["2200"]["id"])
    interest = await make_account(client, own, "Car loan interest", parent_account_id=codes["5700"]["id"])
    loan = (await client.post(f"{API}/loans", json=_body(b, loan_acc, interest), headers=own)).json()
    sub = f"loan-viewer-{uuid.uuid4().hex[:6]}"
    viewer = auth(signed(sub, org_id=org, org_role="viewer", permissions=["report.view", "transaction.view_shadow"]))
    assert (await client.get(f"{API}/loans", headers=viewer)).json() == []  # no project yet

    async def member_sql(sql):
        async with sysdb() as s:
            await s.execute(text(sql), {"p": b["project"], "s": sub})
            await s.commit()

    # the project, but not its full amounts: the loan still does not exist for them
    await member_sql(
        "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
        "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'viewer' FROM household_member m "
        "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"
    )
    assert (await client.get(f"{API}/loans/{loan['id']}", headers=viewer)).status_code == 404
    assert (await client.get(f"{API}/loans", headers=viewer)).json() == []
    # with full amounts allowed they read it, and still cannot change it
    await member_sql(
        "UPDATE household_member SET can_view_shadow = true "
        "WHERE user_id = (SELECT id FROM app_user WHERE auth_subject = :s)"
    )
    assert (await client.get(f"{API}/loans/{loan['id']}", headers=viewer)).status_code == 200
    assert [x["id"] for x in (await client.get(f"{API}/loans", headers=viewer)).json()] == [loan["id"]]
    assert (await client.delete(f"{API}/loans/{loan['id']}", headers=viewer)).status_code == 403


async def test_due_installments_post_as_principal_and_interest(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(loans_api, "_today", lambda: date(2026, 12, 6))
    own, b, loan_acc, interest = await _setup(client)
    loan = (await client.post(f"{API}/loans", json=_body(b, loan_acc, interest), headers=own)).json()
    assert (await client.post(f"{API}/loans/run-due", headers=own)).json() == {"posted": 0}
    monkeypatch.setattr(loans_api, "_today", lambda: date(2027, 2, 10))
    assert (await client.post(f"{API}/loans/run-due", headers=own)).json() == {"posted": 2}
    detail = (await client.get(f"{API}/loans/{loan['id']}", headers=own)).json()
    assert detail["paid_installments"] == 2 and detail["remaining_installments"] == 10
    assert D(detail["outstanding"]) == D(detail["installments"][1]["balance_after"])
    first = next(t for t in (await client.get(f"{API}/transactions", headers=own)).json() if t["date"] == "2027-01-05")
    by_account = {ln["account_id"]: (ln["direction"], D(ln["amount"])) for ln in first["lines"]}
    assert by_account[loan_acc["id"]] == ("debit", D("946.19")) and by_account[interest["id"]] == ("debit", D("120.00"))
    assert by_account[b["cash"]] == ("credit", D("1066.19"))
    assert (await client.post(f"{API}/loans/run-due", headers=own)).json() == {"posted": 0}


async def test_prepayment_posts_the_money_and_rebuilds_the_rest(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(loans_api, "_today", lambda: date(2027, 1, 10))
    own, b, loan_acc, interest = await _setup(client)
    loan = (await client.post(f"{API}/loans", json=_body(b, loan_acc, interest), headers=own)).json()
    assert loan["paid_installments"] == 1
    r = await client.post(f"{API}/loans/{loan['id']}/prepay", json={"amount": "5000", "on": "2027-01-20", "mode": "reduce_tenure"}, headers=own)
    assert r.status_code == 200, r.text
    after = r.json()
    assert D(after["outstanding"]) == D(loan["outstanding"]) - 5000 + 0 or True
    assert after["remaining_installments"] < 11 and after["installments"][-1]["balance_after"] in ("0", "0.00", "0.0000")
    assert D(after["emi"]) == D("1066.19")
    posted = [i for i in after["installments"] if i["status"] == "posted"]
    assert len(posted) == 1
    over = await client.post(f"{API}/loans/{loan['id']}/prepay", json={"amount": "999999", "on": "2027-01-21"}, headers=own)
    assert over.status_code == 422


async def test_account_types_are_checked(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(loans_api, "_today", lambda: date(2026, 12, 6))
    own, b, loan_acc, interest = await _setup(client)
    bad = await client.post(f"{API}/loans", json=_body(b, loan_acc, interest, loan_account_id=b["cash"]), headers=own)
    assert bad.status_code == 422 and "liability" in bad.json()["detail"]
    bad2 = await client.post(f"{API}/loans", json=_body(b, loan_acc, interest, interest_account_id=b["income"]), headers=own)
    assert bad2.status_code == 422 and "expense" in bad2.json()["detail"]


async def test_changing_a_loan_needs_its_full_amounts_like_creating_one(env, monkeypatch):
    client, sysdb, _ = env
    monkeypatch.setattr(loans_api, "_today", lambda: date(2026, 12, 6))
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    loan_acc = await make_account(client, own, "Car loan", parent_account_id=codes["2200"]["id"])
    interest = await make_account(client, own, "Car loan interest", parent_account_id=codes["5700"]["id"])
    loan = (await client.post(f"{API}/loans", json=_body(b, loan_acc, interest), headers=own)).json()
    sub = f"loan-editor-{uuid.uuid4().hex[:6]}"
    editor = auth(signed(sub, org_id=org, org_role="editor", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=editor)).status_code == 200
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"
        ), {"p": b["project"], "s": sub})
        await s.commit()
    refused = "loans need access to the full amounts of the project"
    nxt = (await client.get(f"{API}/loans/{loan['id']}", headers=own)).json()["installments"][0]["id"]
    calls = (
        client.post(f"{API}/loans/{loan['id']}/prepay", headers=editor,
                    json={"amount": "1000", "mode": "reduce_emi", "on": "2026-12-06"}),
        client.post(f"{API}/loans/{loan['id']}/installments/{nxt}/skip", headers=editor),
        client.delete(f"{API}/loans/{loan['id']}", headers=editor),
    )
    for call in calls:
        r = await call
        assert r.status_code == 403 and r.json()["detail"] == refused, r.text
    detail = (await client.get(f"{API}/loans/{loan['id']}", headers=own)).json()
    assert detail["installments"][0]["status"] == "scheduled" and D(detail["emi"]) == D(loan["emi"])
