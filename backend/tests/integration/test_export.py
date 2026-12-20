"""Acceptance checks 13 (exports) and 8 (hidden amounts in exports)."""

import csv
import io

from openpyxl import load_workbook

from tests.integration.helpers import (
    API,
    auth,
    book,
    make_account,
    make_org,
    post_txn,
    signed,
)
from tests.integration.test_statements import ok

EVIL = "=HYPERLINK(1)"


async def _export(client, headers, name, fmt, **params):
    r = await client.get(
        f"{API}/reports/{name}", headers=headers,
        params={"date_to": "2026-12-31", "format": fmt, **params},
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"].startswith("attachment")
    return r


async def _setup(client):
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    evil = await make_account(client, own, EVIL, parent_account_id=b["codes"]["5000"])
    await ok(post_txn(client, own, b, "12.5", debit=evil["id"]))
    split = {"split_mode": "absolute", "split_primary": "300"}
    await ok(client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": "2026-03-05", "currency": "USD", "status": "posted",
        "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "500", **split},
            {"account_id": b["cash"], "direction": "credit", "amount": "500", **split},
        ],
    }))
    return own, org


def _sheet(response):
    return list(load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True))


async def test_csv_and_excel_have_header_numbers_and_escaped_text(env):
    client, _, _ = env
    own, _ = await _setup(client)
    for name, title, total in (
        ("profit-loss", "Income and expenses", 512.5),
        ("balance-sheet", "Balance sheet", -512.5),
    ):
        text = (await _export(client, own, name, "csv")).text
        rows = list(csv.reader(io.StringIO(text)))
        header = {r[0]: r[1] for r in rows[:6]}
        assert header["Report"] == title and header["Currency"] == "USD"
        assert header["Projects"] == "Book" and header["Generated"].endswith("UTC")
        assert "Period" in header and "Organization" in header

        cells = _sheet(await _export(client, own, name, "xlsx"))
        assert cells[1][:2] == ("Report", title)
        wanted = "Total expenses" if name == "profit-loss" else "Total assets"
        row = next(r for r in cells if r[0] == wanted)
        # Primary, Secondary, then Total
        assert isinstance(row[3], float) and row[3] == total
        if name == "profit-loss":
            assert f"'{EVIL}" in [r[0] for r in cells]
            assert any(r and r[0].strip() == f"'{EVIL}" for r in rows if r)


async def test_csv_and_xlsx_heads_name_each_part(env):
    client, _, _ = env
    own, _ = await _setup(client)
    wanted = ["Total (USD): Primary", "Total (USD): Secondary", "Total (USD): Total"]
    rows = list(csv.reader(io.StringIO((await _export(client, own, "profit-loss", "csv")).text)))
    head = next(r for r in rows if r and r[0] == "Item")
    assert head[1:] == wanted
    cells = _sheet(await _export(client, own, "profit-loss", "xlsx"))
    head = next(r for r in cells if r[0] == "Item")
    assert list(head[1:4]) == wanted


async def test_restricted_export_shows_primary_amounts_only(env):
    client, _, _ = env
    own, org = await _setup(client)
    admin = auth(signed("adm", org_id=org, org_role="admin", permissions=("transaction.create",)))
    for name in ("trial-balance", "profit-loss", "balance-sheet", "cash-flow-statement",
                 "net-worth", "analysis"):
        text = (await _export(client, admin, name, "csv")).text
        assert "hidden from you" not in text and "Note," not in text, name
        assert "500.00" not in text and "512.50" not in text, name
        assert "312.50" in text, name
        cells = _sheet(await _export(client, admin, name, "xlsx"))
        numbers = {abs(v) for r in cells for v in r if isinstance(v, float)}
        assert 312.5 in numbers and not numbers & {500.0, 512.5}, name


async def test_incomplete_report_exports_no_figures(env):
    client, _, _ = env
    own, _ = await _setup(client)
    r = await _export(client, own, "profit-loss", "csv", currency_view="other", currency="INR")
    assert "Missing exchange rate,USD to INR from 2026-03-05" in r.text
    assert "Total expenses" not in r.text
