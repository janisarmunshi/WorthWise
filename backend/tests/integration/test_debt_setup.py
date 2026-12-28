"""Reminder setup on a receivable account: who owes it, the switch, hold/raise/pause, the level."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import text

from app.api.v1 import debt_reminders as api
from tests.integration.helpers import API, accounts_by_code, add_rate, auth, book, make_org, signed


def _url(account_id: str) -> str:
    return f"{API}/accounts/{account_id}/reminders"


def _setup(**over) -> dict:
    body = {
        "name": "Kofi",
        "email": "kofi@example.com",
        "phone": None,
        "enabled": True,
        "term_days": 5,
        "owed_since": None,
        "hold": False,
        "raised_level": None,
        "paused_until": None,
    }
    return body | over


async def _rent(client, own, b, *, primary: str | None = "70", **extra) -> str:
    """A tenant's account under Receivables; rent of 100 posted on 1 Nov, part of it hidden."""
    codes = await accounts_by_code(client, own)
    body = {"name": "Rent: Kofi", "parent_account_id": codes["1300"]["id"], **extra}
    r = await client.post(f"{API}/accounts", json=body, headers=own)
    assert r.status_code == 201, r.text
    acc = r.json()["id"]
    line = {"account_id": acc, "direction": "debit", "amount": "100"}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
    other = {"account_id": b["income"], "direction": "credit", "amount": "100"}
    if primary is not None:
        other |= {"split_mode": "absolute", "split_primary": primary}
    r = await client.post(
        f"{API}/transactions",
        headers=own,
        json={
            "project_id": b["project"],
            "date": "2026-11-01",
            "currency": "USD",
            "status": "posted",
            "lines": [line, other],
        },
    )
    assert r.status_code == 201, r.text
    return acc


def _today(monkeypatch, day: date) -> None:
    monkeypatch.setattr(api, "_today", lambda: day)


async def test_setup_on_a_rent_account_shows_level_and_next_date(env, monkeypatch):
    client, _, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b)
    _today(monkeypatch, date(2026, 12, 3))

    r = await client.get(_url(acc), headers=own)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["enabled"] is False and got["name"] == "" and got["history"] == []  # never the account's name

    r = await client.put(_url(acc), headers=own, json=_setup())
    assert r.status_code == 200, r.text
    got = (await client.get(_url(acc), headers=own)).json()
    assert got["enabled"] is True and got["term_days"] == 5 and got["email"] == "kofi@example.com"
    assert got["level"] == 2
    assert got["why"] == "oldest unpaid: 6 Nov 2026, 27 days late"
    assert Decimal(got["owed"]) == 100  # the hidden part counts in full
    assert got["currency"] == "USD"
    assert got["next_on"] == "2026-12-03"
    assert got["ended"] is False and got["stopped"] is False and got["hold"] is False

    # before anything is late: level 0 and the next due date
    _today(monkeypatch, date(2026, 11, 2))
    got = (await client.get(_url(acc), headers=own)).json()
    assert got["level"] == 0 and got["why"] == "next due: 6 Nov 2026"
    assert got["next_on"] == "2026-11-03"  # the heads-up, 3 days before


async def test_not_a_receivable_is_404(env):
    client, _, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    assert (await client.get(_url(b["cash"]), headers=own)).status_code == 404
    assert (await client.put(_url(b["cash"]), headers=own, json=_setup())).status_code == 404
    assert (await client.get(_url(str(uuid.uuid4())), headers=own)).status_code == 404
    # the Receivables heading itself is not an account under it
    codes = await accounts_by_code(client, own)
    assert (await client.get(_url(codes["1300"]["id"]), headers=own)).status_code == 404


async def test_a_heading_under_receivables_is_404(env):
    client, _, _ = env
    own, _org = await make_org(client)
    codes = await accounts_by_code(client, own)
    r = await client.post(
        f"{API}/accounts",
        headers=own,
        json={"name": "Tenants", "parent_account_id": codes["1300"]["id"]},
    )
    assert r.status_code == 201, r.text
    heading = r.json()["id"]
    r = await client.post(
        f"{API}/accounts", headers=own, json={"name": "Tenant: Esi", "parent_account_id": heading}
    )
    assert r.status_code == 201, r.text
    assert (await client.get(_url(heading), headers=own)).status_code == 404
    r2 = await client.put(_url(heading), headers=own, json=_setup(name="Esi"))
    assert r2.status_code == 404
    assert (await client.get(_url(r.json()["id"]), headers=own)).status_code == 200


async def test_switching_on_needs_a_name(env, monkeypatch):
    client, _, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b)
    _today(monkeypatch, date(2026, 12, 3))

    for blank in ("", "   "):
        r = await client.put(_url(acc), headers=own, json=_setup(name=blank))
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == "add the person's name before switching reminders on"
    # switched off, the contacts can be kept without a name yet
    r = await client.put(_url(acc), headers=own, json=_setup(name="", enabled=False))
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "" and r.json()["email"] == "kofi@example.com"


async def test_needs_account_manage_and_full_amounts(env, monkeypatch):
    client, _, _ = env
    own, org = await make_org(client)
    b = await book(client, own)
    other = (await client.post(f"{API}/projects", json={"name": "B"}, headers=own)).json()["id"]
    acc = await _rent(client, own, b)
    _today(monkeypatch, date(2026, 12, 3))

    mx = auth(
        signed(
            "mx",
            org_id=org,
            org_role="editor",
            permissions=[
                "transaction.create",
                "account.manage",
                "transaction.view_shadow",
                "report.view",
            ],
        )
    )
    assert (await client.get(f"{API}/me", headers=mx)).status_code == 200
    r = await client.patch(
        f"{API}/members/mx/access",
        headers=own,
        json={
            "can_view_shadow": True,
            "project_access": [
                {"project_id": b["project"], "access_level": "editor"},
                {"project_id": other, "access_level": "editor", "can_view_shadow": False},
            ],
        },
    )
    assert r.status_code == 200, r.text
    assert (await client.get(_url(acc), headers=mx)).status_code == 403
    assert (await client.put(_url(acc), headers=mx, json=_setup())).status_code == 403

    # without account.manage
    ed = auth(
        signed(
            "ed",
            org_id=org,
            org_role="editor",
            permissions=["transaction.create", "transaction.view_shadow", "report.view"],
        )
    )
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    r = await client.patch(
        f"{API}/members/ed/access",
        headers=own,
        json={
            "can_view_shadow": True,
            "project_access": [
                {"project_id": b["project"], "access_level": "editor"},
                {"project_id": other, "access_level": "editor"},
            ],
        },
    )
    assert r.status_code == 200, r.text
    assert (await client.put(_url(acc), headers=ed, json=_setup())).status_code == 403

    # full amounts in every project: allowed
    r = await client.patch(
        f"{API}/members/mx/access",
        headers=own,
        json={
            "can_view_shadow": True,
            "project_access": [
                {"project_id": b["project"], "access_level": "editor"},
                {"project_id": other, "access_level": "editor"},
            ],
        },
    )
    assert r.status_code == 200, r.text
    r = await client.put(_url(acc), headers=mx, json=_setup())
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["owed"]) == 100


async def _debtor(sysdb, acc: str) -> dict:
    async with sysdb() as s:
        row = (
            (await s.execute(text("SELECT * FROM debtor WHERE account_id = :a"), {"a": acc}))
            .mappings()
            .one()
        )
        return dict(row)


async def test_new_email_raises_link_new_phone_resets_whatsapp(env, monkeypatch):
    client, sysdb, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b)
    _today(monkeypatch, date(2026, 12, 3))
    r = await client.put(_url(acc), headers=own, json=_setup(phone="+233 24 123 4567"))
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == "+233241234567"
    async with sysdb() as s:
        await s.execute(
            text("UPDATE debtor SET whatsapp_consent_at = now() WHERE account_id = :a"), {"a": acc}
        )
        await s.commit()
    before = await _debtor(sysdb, acc)
    assert (await client.get(_url(acc), headers=own)).json()["whatsapp_agreed"] is True

    # the same contacts again change nothing
    r = await client.put(
        _url(acc), headers=own, json=_setup(phone="+233241234567", email="KOFI@example.com")
    )
    assert r.status_code == 200, r.text
    assert r.json()["whatsapp_agreed"] is True
    assert (await _debtor(sysdb, acc))["link_version"] == before["link_version"]

    # a new email only: stop links issued so far retire; the WhatsApp agreement stays
    r = await client.put(
        _url(acc), headers=own, json=_setup(phone="+233241234567", email="kofi2@example.com")
    )
    assert r.status_code == 200, r.text
    assert r.json()["whatsapp_agreed"] is True and r.json()["email"] == "kofi2@example.com"
    assert (await _debtor(sysdb, acc))["link_version"] == before["link_version"] + 1

    # a new phone only: the agreement is asked again; stop links stay
    r = await client.put(
        _url(acc), headers=own, json=_setup(phone="+233241234568", email="kofi2@example.com")
    )
    assert r.status_code == 200, r.text
    assert r.json()["whatsapp_agreed"] is False
    assert (await _debtor(sysdb, acc))["link_version"] == before["link_version"] + 1

    bad = await client.put(_url(acc), headers=own, json=_setup(phone="0241234567"))
    assert bad.status_code == 422
    bad = await client.put(_url(acc), headers=own, json=_setup(email="not an email"))
    assert bad.status_code == 422
    # switching on needs an email to send to
    bad = await client.put(_url(acc), headers=own, json=_setup(email=None))
    assert bad.status_code == 422


async def test_hold_stores_the_level(env, monkeypatch):
    client, sysdb, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b)
    _today(monkeypatch, date(2026, 12, 3))
    r = await client.put(_url(acc), headers=own, json=_setup(hold=True))
    assert r.status_code == 200, r.text
    assert r.json()["hold"] is True and r.json()["level"] == 2
    row = await _debtor(sysdb, acc)
    assert row["hold_level"] == 2
    assert row["set_up_by"] is not None

    # 37 days late would be Final; held at 2
    _today(monkeypatch, date(2026, 12, 13))
    got = (await client.get(_url(acc), headers=own)).json()
    assert got["level"] == 2
    # saving again with hold still on keeps the level it was held at
    assert (await client.put(_url(acc), headers=own, json=_setup(hold=True))).status_code == 200
    assert (await _debtor(sysdb, acc))["hold_level"] == 2

    r = await client.put(_url(acc), headers=own, json=_setup(hold=False))
    assert r.json()["level"] == 3 and r.json()["hold"] is False
    assert (await _debtor(sysdb, acc))["hold_level"] is None

    # raised above the climbed level
    _today(monkeypatch, date(2026, 11, 10))
    r = await client.put(_url(acc), headers=own, json=_setup(raised_level=3))
    assert r.status_code == 200, r.text
    assert r.json()["level"] == 3 and r.json()["raised_level"] == 3
    assert (
        await client.put(_url(acc), headers=own, json=_setup(raised_level=4))
    ).status_code == 422


async def test_opening_balance_uses_owed_since(env, monkeypatch):
    client, sysdb, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    r = await client.post(
        f"{API}/accounts",
        headers=own,
        json={
            "name": "Customer: Ama",
            "parent_account_id": codes["1300"]["id"],
            "opening_balance": "300",
            "opening_as_of": "2026-11-30",
            "opening_project_id": b["project"],
        },
    )
    assert r.status_code == 201, r.text
    acc = r.json()["id"]
    _today(monkeypatch, date(2026, 12, 3))

    r = await client.put(_url(acc), headers=own, json=_setup(term_days=0, owed_since="2026-10-01"))
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["owed_since"] == "2026-10-01"
    assert Decimal(got["owed"]) == 300
    assert got["why"] == "oldest unpaid: 1 Oct 2026, 63 days late" and got["level"] == 3

    # no owed-since: the day the account was created
    async with sysdb() as s:
        await s.execute(
            text("UPDATE account SET created_at = '2026-09-01T12:00:00Z' WHERE id = :a"), {"a": acc}
        )
        await s.commit()
    r = await client.put(_url(acc), headers=own, json=_setup(term_days=0, owed_since=None))
    assert r.json()["why"] == "oldest unpaid: 1 Sep 2026, 93 days late"

    # a payment clears the oldest charge first; paid in full means nothing owed
    r = await client.post(
        f"{API}/transactions",
        headers=own,
        json={
            "project_id": b["project"],
            "date": "2026-12-01",
            "currency": "USD",
            "status": "posted",
            "lines": [
                {"account_id": b["cash"], "direction": "debit", "amount": "300"},
                {"account_id": acc, "direction": "credit", "amount": "300"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    got = (await client.get(_url(acc), headers=own)).json()
    assert Decimal(got["owed"]) == 0 and got["level"] is None and got["why"] == "nothing owed"
    assert got["next_on"] is None


async def test_loan_account_uses_the_loan(env, monkeypatch):
    client, sysdb, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    r = await client.post(
        f"{API}/accounts",
        headers=own,
        json={"name": "Loan to Yaw", "parent_account_id": codes["1300"]["id"]},
    )
    assert r.status_code == 201, r.text
    acc = r.json()["id"]
    loan_id = uuid.uuid4()
    async with sysdb() as s:
        hh = (
            await s.execute(text("SELECT household_id FROM account WHERE id = :a"), {"a": acc})
        ).scalar_one()
        await s.execute(
            text(
                "INSERT INTO lending (id, household_id, project_id, account_id, person, currency,"
                " lent_on, due_on, reminder_mode, created_at, updated_at)"
                " VALUES (:id, :hh, :p, :a, 'Yaw', 'USD', '2026-10-01', '2026-11-20', 'manual',"
                " now(), now())"
            ),
            {"id": loan_id, "hh": hh, "p": b["project"], "a": acc},
        )
        await s.execute(
            text(
                "INSERT INTO lending_entry (id, household_id, lending_id, entry_date, kind,"
                " principal, interest, created_at, updated_at)"
                " VALUES (:id, :hh, :l, '2026-10-01', 'lend', 500, 0, now(), now()),"
                " (:id2, :hh, :l, '2026-11-01', 'repay', 120, 0, now(), now())"
            ),
            {"id": uuid.uuid4(), "id2": uuid.uuid4(), "hh": hh, "l": loan_id},
        )
        for i, (stage, n, status, at) in enumerate(
            [
                ("due", None, "sent", datetime(2026, 11, 20, 9, tzinfo=UTC)),
                ("overdue", 1, "sent", datetime(2026, 11, 27, 9, tzinfo=UTC)),
                ("overdue", 2, "cancelled", datetime(2026, 12, 4, 9, tzinfo=UTC)),
            ]
        ):
            await s.execute(
                text(
                    "INSERT INTO notification (id, household_id, kind, subject_id, channel,"
                    " dedupe_key, for_date, stage, stage_number, send_at, status, attempts,"
                    " created_at, updated_at) VALUES (:id, :hh, 'lending_reminder', :l, 'email',"
                    " :k, '2026-11-20', :st, :n, :at, :status, 0, now(), now())"
                ),
                {
                    "id": uuid.uuid4(),
                    "hh": hh,
                    "l": loan_id,
                    "k": f"t-{loan_id}-{i}",
                    "st": stage,
                    "n": n,
                    "at": at,
                    "status": status,
                },
            )
        await s.commit()
    _today(monkeypatch, date(2026, 12, 3))

    r = await client.put(_url(acc), headers=own, json=_setup(name="Yaw", term_days=0))
    assert r.status_code == 200, r.text
    got = r.json()
    assert Decimal(got["owed"]) == 380 and got["currency"] == "USD"
    assert got["why"] == "oldest unpaid: 20 Nov 2026, 13 days late" and got["level"] == 1
    # the overdue reminder of 27 Nov counts as Friendly: the next one is 7 days on
    assert got["next_on"] == "2026-12-04"
    hist = got["history"]
    assert [h["status"] for h in hist] == ["sent", "sent"]
    assert [h["level"] for h in hist] == [1, 0]
    assert hist[0]["at"].startswith("2026-11-27")

    # a viewer of the loan's project sees the setup but cannot change it
    mem = auth(
        signed(
            "mem",
            org_id=_org,
            org_role="member",
            permissions=["report.view", "transaction.view_shadow"],
        )
    )
    assert (await client.get(f"{API}/me", headers=mem)).status_code == 200
    assert (await client.get(_url(acc), headers=mem)).status_code == 404  # no access to the project
    r = await client.patch(
        f"{API}/members/mem/access",
        headers=own,
        json={
            "can_view_shadow": True,
            "project_access": [{"project_id": b["project"], "access_level": "viewer"}],
        },
    )
    assert r.status_code == 200, r.text
    assert (await client.get(_url(acc), headers=mem)).status_code == 200
    assert (await client.put(_url(acc), headers=mem, json=_setup())).status_code == 403


async def test_hold_freezes_the_climbed_level_not_the_raise(env, monkeypatch):
    client, sysdb, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b)
    _today(monkeypatch, date(2026, 11, 16))  # 10 days late: climbed level 1
    r = await client.put(_url(acc), headers=own, json=_setup(raised_level=3, hold=True))
    assert r.status_code == 200, r.text
    assert r.json()["level"] == 3
    assert (await _debtor(sysdb, acc))["hold_level"] == 1

    _today(monkeypatch, date(2026, 12, 16))  # 40 days late
    r = await client.put(_url(acc), headers=own, json=_setup(raised_level=None, hold=True))
    assert r.status_code == 200, r.text
    assert r.json()["level"] == 1


async def test_mixed_currencies_cannot_be_reminded(env, monkeypatch):
    client, _, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b, primary=None)
    await add_rate(client, own, "EUR", "USD", "1.1", "2026-11-15")
    r = await client.post(
        f"{API}/transactions",
        headers=own,
        json={
            "project_id": b["project"],
            "date": "2026-11-15",
            "currency": "EUR",
            "status": "posted",
            "lines": [
                {"account_id": acc, "direction": "debit", "amount": "40"},
                {"account_id": b["income"], "direction": "credit", "amount": "40"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    _today(monkeypatch, date(2026, 12, 3))

    got = (await client.get(_url(acc), headers=own)).json()
    assert got["owed"] is None and got["level"] is None
    assert got["why"] == "entries in more than one currency" and got["next_on"] is None

    r = await client.put(_url(acc), headers=own, json=_setup())
    assert r.status_code == 422
    assert "reminders need an account kept in one currency" in r.text
    # saving the rest while switched off is fine
    r = await client.put(_url(acc), headers=own, json=_setup(enabled=False, term_days=3))
    assert r.status_code == 200, r.text
    assert r.json()["term_days"] == 3 and r.json()["owed"] is None


async def test_one_foreign_currency_is_used(env, monkeypatch):
    client, _, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    codes = await accounts_by_code(client, own)
    r = await client.post(
        f"{API}/accounts",
        headers=own,
        json={"name": "Customer: Ana", "parent_account_id": codes["1300"]["id"]},
    )
    acc = r.json()["id"]
    await add_rate(client, own, "EUR", "USD", "1.1", "2026-11-15")
    r = await client.post(
        f"{API}/transactions",
        headers=own,
        json={
            "project_id": b["project"],
            "date": "2026-11-15",
            "currency": "EUR",
            "status": "posted",
            "lines": [
                {"account_id": acc, "direction": "debit", "amount": "40"},
                {"account_id": b["income"], "direction": "credit", "amount": "40"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    _today(monkeypatch, date(2026, 12, 3))
    got = (await client.get(_url(acc), headers=own)).json()
    assert got["currency"] == "EUR" and Decimal(got["owed"]) == 40
