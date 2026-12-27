"""Card statement PDFs through the import preview (made-up statements in tests/fixtures)."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from tests.fixtures.make_statements import LOCKED_PASSWORD
from tests.integration.helpers import API, book, make_org

FIX = Path(__file__).parent.parent / "fixtures"


def _file(name: str):
    return {"file": (name, (FIX / name).read_bytes(), "application/pdf")}


async def _card_book(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.patch(f"{API}/accounts/{b['card']}", json={"details": {"kind": "card", "due_day": 5}}, headers=own)
    assert r.status_code == 200, r.text
    return own, b


def _form(b, account="card", **extra):
    return {"project_id": b["project"], "source_account_id": b[account], "currency": "USD", **extra}


async def _preview(client, own, b, name, **form):
    return await client.post(f"{API}/transactions/import/preview", data=_form(b, **form), files=_file(name), headers=own)


async def test_a_card_statement_previews_and_imports_as_card_spending(env):
    client, _, _ = env
    own, b = await _card_book(client)
    r = await _preview(client, own, b, "statement.pdf")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["format"] == "pdf" and len(body["rows"]) == 7
    assert len(body["unread_lines"]) == 1 and "EMI CONVERSION" in body["unread_lines"][0]
    first = body["rows"][0]
    assert (first["payee_name"], Decimal(first["amount"]), first["reference_no"]) == (
        "SUNRISE GROCERS PUNE", Decimal("1245.50"), "11223344551")
    confirm = {"project_id": b["project"], "source_account_id": b["card"], "currency": "USD",
               "rows": [{"date": first["date"], "amount": first["amount"], "payee_name": first["payee_name"],
                         "reference_no": first["reference_no"], "account_id": b["expense"]}]}
    done = await client.post(f"{API}/transactions/import/confirm", json=confirm, headers=own)
    assert done.status_code == 200, done.text
    [txn] = (await client.get(f"{API}/transactions", headers=own)).json()
    card_line = next(ln for ln in txn["lines"] if ln["account_id"] == b["card"])
    assert card_line["direction"] == "credit"  # a charge raises what is owed on the card


async def test_a_pdf_on_an_account_that_is_not_a_card_is_refused(env):
    client, _, _ = env
    own, b = await _card_book(client)
    r = await _preview(client, own, b, "statement.pdf", account="cash")
    assert r.status_code == 400
    assert "credit card" in r.json()["detail"] and "CSV" in r.json()["detail"]


async def test_a_locked_statement_asks_for_its_password(env):
    client, _, _ = env
    own, b = await _card_book(client)
    r = await _preview(client, own, b, "statement_locked.pdf")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "password_needed" and r.json()["detail"]["wrong"] is False
    wrong = await _preview(client, own, b, "statement_locked.pdf", password="nope")
    assert wrong.status_code == 409 and wrong.json()["detail"]["wrong"] is True
    ok = await _preview(client, own, b, "statement_locked.pdf", password=LOCKED_PASSWORD)
    assert ok.status_code == 200 and len(ok.json()["rows"]) == 7


async def test_scanned_and_oversized_statements_are_refused(env):
    client, _, _ = env
    own, b = await _card_book(client)
    scanned = await _preview(client, own, b, "scanned.pdf")
    assert scanned.status_code == 400 and "no text" in scanned.json()["detail"]
    pages = await _preview(client, own, b, "pages_51.pdf")
    assert pages.status_code == 400 and "50 pages" in pages.json()["detail"]
