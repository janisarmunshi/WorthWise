"""A line's hidden part is stored encrypted (``hidden_enc``); the API still shows today's figures.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from tests.integration.helpers import API, TEST_DB_URL, make_org, make_project

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def split_book(client, sys_sessions, currency="USD") -> tuple[dict, dict]:
    """``(owner headers, book)`` for a fresh organisation. Account ids are read from the database,
    not through ``GET /accounts``, so these tests don't depend on the balance queries."""
    from app.models.account import Account
    from app.models.household import Household

    own, org = await make_org(client, currency=currency)
    project = await make_project(client, own, "Book")
    async with sys_sessions() as s:
        rows = await s.execute(
            select(Account.code, Account.id)
            .join(Household, Household.id == Account.household_id)
            .where(Household.auth_org_id == org)
        )
        codes = {code: str(aid) for code, aid in rows.all()}
    return own, {"project": project, "cash": codes["1120"], "expense": codes["5300"]}


def _split_body(b, *, amount="100", split=None, day="2026-03-01"):
    split = split if split is not None else {"split_mode": "percent", "split_percent": "70"}
    return {
        "project_id": b["project"], "date": day, "currency": "USD", "status": "posted",
        "description": "Split", "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": amount, **split},
            {"account_id": b["cash"], "direction": "credit", "amount": amount, **split},
        ],
    }


async def _post(client, headers, body, url=f"{API}/transactions"):
    r = await client.post(url, json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _raw_lines(sys_sessions, txn_id) -> list[dict]:
    async with sys_sessions() as s:
        rows = await s.execute(
            text("SELECT * FROM transaction_line WHERE transaction_id = :t ORDER BY sort_order"),
            {"t": uuid.UUID(str(txn_id))},
        )
        return [dict(r._mapping) for r in rows]


def _figures(line: dict) -> tuple[Decimal, Decimal, Decimal]:
    return tuple(Decimal(str(line[k])) for k in ("amount", "primary_amount", "shadow_amount"))


async def test_split_entry_round_trips(env):
    client, sys_sessions, _ = env
    own, b = await split_book(client, sys_sessions)
    made = await _post(client, own, _split_body(b))

    got = (await client.get(f"{API}/transactions/{made['id']}", headers=own)).json()
    for ln in got["lines"]:
        assert _figures(ln) == (Decimal("100"), Decimal("70"), Decimal("30"))

    raw = await _raw_lines(sys_sessions, made["id"])
    assert len(raw) == 2
    for row in raw:
        assert row["hidden_enc"].startswith("enc1:")
        assert "amount" not in row and "shadow_amount" not in row
        assert Decimal(row["primary_amount"]) == Decimal("70")
    assert raw[0]["hidden_enc"] != raw[1]["hidden_enc"]


async def test_reverse_and_correct_reseal_per_line(env):
    client, sys_sessions, _ = env
    own, b = await split_book(client, sys_sessions)
    orig = await _post(client, own, _split_body(b))
    orig_blobs = {r["hidden_enc"] for r in await _raw_lines(sys_sessions, orig["id"])}

    url = f"{API}/transactions/{orig['id']}/correct"
    corrected = await _post(client, own, _split_body(b), url=url)
    reversed_ = await _post(client, own, {}, url=f"{API}/transactions/{corrected['id']}/reverse")

    seen = set(orig_blobs)
    for made in (corrected, reversed_):
        blobs = {r["hidden_enc"] for r in await _raw_lines(sys_sessions, made["id"])}
        assert len(blobs) == 2 and all(x.startswith("enc1:") for x in blobs)
        assert not blobs & seen  # never a copied blob
        seen |= blobs
        got = (await client.get(f"{API}/transactions/{made['id']}", headers=own)).json()
        want = (Decimal("100"), Decimal("70"), Decimal("30"))
        assert [_figures(ln) for ln in got["lines"]] == [want, want]


async def test_zero_hidden_split_keeps_mode(env):
    client, sys_sessions, _ = env
    own, b = await split_book(client, sys_sessions)
    body = _split_body(b, split={"split_mode": "percent", "split_percent": "100"})
    made = await _post(client, own, body)
    for row in await _raw_lines(sys_sessions, made["id"]):
        assert row["split_mode"] == "percent" and row["hidden_enc"] is None
    for ln in made["lines"]:
        assert ln["split_mode"] == "percent"
        assert _figures(ln) == (Decimal("100"), Decimal("100"), Decimal("0"))

    rev = await _post(client, own, {}, url=f"{API}/transactions/{made['id']}/reverse")
    for row in await _raw_lines(sys_sessions, rev["id"]):
        assert row["hidden_enc"] is None and row["split_mode"] == "percent"

    other = await _post(client, own, body)
    fixed = await _post(client, own, body, url=f"{API}/transactions/{other['id']}/correct")
    for row in await _raw_lines(sys_sessions, fixed["id"]):
        assert row["hidden_enc"] is None and row["split_mode"] == "percent"


async def test_no_plain_hidden_value_in_any_table(env):
    client, sys_sessions, _ = env
    own, b = await split_book(client, sys_sessions)
    made = await _post(client, own, _split_body(
        b, amount="20000", split={"split_mode": "absolute", "split_primary": "7654.3211"}))
    assert made["lines"][0]["shadow_amount"] in ("12345.6789", 12345.6789)
    async with sys_sessions() as s:
        listed = text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        tables = (await s.execute(listed)).scalars().all()
        assert "transaction_line" in tables
        for t in tables:
            sql = f"SELECT count(*) FROM \"{t}\" x WHERE x::text LIKE '%12345.6789%'"
            n = (await s.execute(text(sql))).scalar_one()
            assert n == 0, t


async def test_reading_without_key_raises(env):
    from app.core.db import set_rls_context
    from app.models.household import Household
    from app.models.transaction import Transaction, TransactionLine
    from app.services.hidden_amounts import HiddenAmountError

    client, sys_sessions, app_sessions = env
    own, b = await split_book(client, sys_sessions)
    made = await _post(client, own, _split_body(b))
    async with sys_sessions() as s:
        hid, owner = (await s.execute(
            select(Household.id, Household.owner_user_id)
            .join(Transaction, Transaction.household_id == Household.id)
            .where(Transaction.id == uuid.UUID(made["id"]))
        )).one()

    async with app_sessions() as s:
        async with s.begin():
            await set_rls_context(s, household_id=str(hid), user_id=str(owner))
            line = (await s.execute(
                select(TransactionLine)
                .where(TransactionLine.transaction_id == uuid.UUID(made["id"]))
            )).scalars().first()
            assert line is not None and line.primary_amount == Decimal("70")
            with pytest.raises(HiddenAmountError):
                _ = line.amount
            with pytest.raises(HiddenAmountError) as exc:
                _ = line.shadow_amount
            assert "30" not in str(exc.value).replace(str(line.id), "")


async def test_acting_as_admin_reads_split_figures(env):
    """Row-level security hides the household row from an acting-as product admin (not a member);
    the line key is still found, so the split reads back in full instead of failing."""
    from tests.integration.helpers import auth, signed

    client, sys_sessions, _ = env
    own, b = await split_book(client, sys_sessions)
    made = await _post(client, own, _split_body(b))
    async with sys_sessions() as s:
        org = (await s.execute(text(
            'SELECT h.auth_org_id FROM household h JOIN "transaction" t ON t.household_id = h.id '
            "WHERE t.id = :t"), {"t": uuid.UUID(made["id"])})).scalar_one()
    admin = auth(signed(f"pa-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), product_admin=True),
                 **{"X-Act-As-Org": str(org)})
    r = await client.get(f"{API}/transactions/{made['id']}", headers=admin)
    assert r.status_code == 200, r.text
    want = (Decimal("100"), Decimal("70"), Decimal("30"))
    assert [_figures(ln) for ln in r.json()["lines"]] == [want, want]
