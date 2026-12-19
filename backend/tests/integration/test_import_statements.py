"""Bank statement files: OFX, QIF, debit/credit CSVs, and spotting what is already in the books."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.import_csv import ImportError_, parse_csv
from app.services.import_statements import detect_format, parse_ofx, parse_qif
from tests.integration.helpers import API, book, make_org

OFX = b"""OFXHEADER:100
DATA:OFXSGML
VERSION:102

<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261203120000[0:GMT]<TRNAMT>-45.50<FITID>F100<NAME>CORNER SHOP<MEMO>card 1234</STMTTRN>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261204<TRNAMT>3,000.00<FITID>F101<NAME>SALARY</STMTTRN>
</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>
"""

QIF = b"""!Type:Bank
D03/12/26
T-45.50
PCorner Shop
Mcard 1234
N77
^
D04/12/2026
T3,000.00
PSalary
^
"""


def test_ofx_rows_carry_date_amount_payee_and_bank_id():
    rows = parse_ofx(OFX)
    assert [(r.date, r.amount, r.payee_name, r.external_id) for r in rows] == [
        (date(2026, 12, 3), Decimal("-45.50"), "CORNER SHOP", "F100"),
        (date(2026, 12, 4), Decimal("3000.00"), "SALARY", "F101"),
    ]
    assert rows[0].notes == "card 1234" and rows[1].notes is None


def test_ofx_xml_and_empty_files():
    xml = b"<OFX><STMTTRN><DTPOSTED>20261201</DTPOSTED><TRNAMT>-5</TRNAMT><MEMO>tea</MEMO></STMTTRN></OFX>"
    [row] = parse_ofx(xml)
    assert (row.date, row.amount, row.payee_name) == (date(2026, 12, 1), Decimal("-5"), "tea")
    with pytest.raises(ImportError_):
        parse_ofx(b"<OFX></OFX>")


def test_qif_date_order_is_the_callers_choice():
    rows = parse_qif(QIF, date_order="dmy")
    assert [(r.date, r.amount, r.payee_name, r.external_id) for r in rows] == [
        (date(2026, 12, 3), Decimal("-45.50"), "Corner Shop", "77"),
        (date(2026, 12, 4), Decimal("3000.00"), "Salary", None),
    ]
    assert parse_qif(b"!Type:Bank\nD03/12/26\nT-1\nPx\n", date_order="mdy")[0].date == date(2026, 3, 12)
    assert parse_qif(b"!Type:Bank\nD12/31/26\nT-1\nPx\n", date_order="mdy")[0].date == date(2026, 12, 31)
    with pytest.raises(ImportError_, match="date order"):
        parse_qif(b"!Type:Bank\nD12/31/26\nT-1\nPx\n", date_order="dmy")


def test_format_is_detected_from_name_and_content():
    assert detect_format("statement.ofx", b"") == "ofx"
    assert detect_format("x.txt", OFX) == "ofx"
    assert detect_format("x.QIF", b"") == "qif"
    assert detect_format("x.txt", QIF) == "qif"
    assert detect_format("x.csv", b"a,b\n1,2\n") == "csv"


def test_csv_with_separate_debit_and_credit_columns_and_lines_above_the_header():
    data = (
        b"Account Statement,,,\nPeriod 01-12-2026 to 06-12-2026,,,\n"
        b"Date,Narration,Ref,Withdrawal Amt.,Deposit Amt.\n"
        b"03/12/26,CORNER SHOP,R1,\"1,045.50\",\n"
        b"04/12/26,SALARY,R2,,\"3,000.00\"\n,,,,\n"
    )
    rows = parse_csv(
        data, date_column="Date", payee_column="Narration", debit_column="Withdrawal Amt.",
        credit_column="Deposit Amt.", reference_column="Ref", date_format="%d/%m/%y", skip_rows=2,
    )
    assert [(r.date, r.amount, r.external_id) for r in rows] == [
        (date(2026, 12, 3), Decimal("-1045.50"), "R1"), (date(2026, 12, 4), Decimal("3000.00"), "R2"),
    ]
    with pytest.raises(ImportError_, match="amount column"):
        parse_csv(b"Date,Narration\n", date_column="Date", payee_column="Narration")


# --- through the API -----------------------------------------------------------------------------
async def _setup(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    return own, b


def _form(b, **extra):
    return {"project_id": b["project"], "source_account_id": b["cash"], "currency": "USD", **extra}


async def test_ofx_preview_and_confirm_keep_the_bank_id_and_flag_a_second_upload(env):
    client, _, _ = env
    own, b = await _setup(client)
    first = await client.post(f"{API}/transactions/import/preview", data=_form(b), files={"file": ("s.ofx", OFX, "application/x-ofx")}, headers=own)
    assert first.status_code == 200, first.text
    rows = first.json()["rows"]
    assert first.json()["format"] == "ofx" and [r["duplicate"] for r in rows] == [False, False]
    assert [r["reference_no"] for r in rows] == ["F100", "F101"]
    confirm = {
        "project_id": b["project"], "source_account_id": b["cash"], "currency": "USD",
        "rows": [{"date": r["date"], "amount": r["amount"], "payee_name": r["payee_name"], "reference_no": r["reference_no"], "account_id": b["expense"]} for r in rows],
    }
    done = await client.post(f"{API}/transactions/import/confirm", json=confirm, headers=own)
    assert done.status_code == 200 and done.json()["created_count"] == 2
    listed = (await client.get(f"{API}/transactions", headers=own)).json()
    assert sorted(t["reference_no"] for t in listed) == ["F100", "F101"]
    again = await client.post(f"{API}/transactions/import/preview", data=_form(b), files={"file": ("s.ofx", OFX, "application/x-ofx")}, headers=own)
    assert [r["duplicate"] for r in again.json()["rows"]] == [True, True]


async def test_rows_without_a_bank_id_match_on_date_side_and_amount_one_for_one(env):
    client, _, _ = env
    own, b = await _setup(client)
    qif = b"!Type:Bank\nD03/12/26\nT-4.00\nPCafe\n^\nD03/12/26\nT-4.00\nPCafe\n^\n"
    confirm = {
        "project_id": b["project"], "source_account_id": b["cash"], "currency": "USD",
        "rows": [{"date": "2026-12-03", "amount": "-4.00", "payee_name": "Cafe", "account_id": b["expense"]}],
    }
    assert (await client.post(f"{API}/transactions/import/confirm", json=confirm, headers=own)).status_code == 200
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files={"file": ("a.qif", qif, "text/plain")}, headers=own)
    assert r.status_code == 200, r.text
    # one coffee is already in the books, so only the first of the two identical lines is a duplicate
    assert [x["duplicate"] for x in r.json()["rows"]] == [True, False]


async def test_a_different_amount_or_side_is_not_a_duplicate(env):
    client, _, _ = env
    own, b = await _setup(client)
    confirm = {
        "project_id": b["project"], "source_account_id": b["cash"], "currency": "USD",
        "rows": [{"date": "2026-12-03", "amount": "-4.00", "payee_name": "Cafe", "account_id": b["expense"]}],
    }
    await client.post(f"{API}/transactions/import/confirm", json=confirm, headers=own)
    qif = b"!Type:Bank\nD03/12/26\nT4.00\nPRefund\n^\nD03/12/26\nT-4.50\nPCafe\n^\n"
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files={"file": ("a.qif", qif, "text/plain")}, headers=own)
    assert [x["duplicate"] for x in r.json()["rows"]] == [False, False]


async def test_csv_preview_with_debit_and_credit_columns(env):
    client, _, _ = env
    own, b = await _setup(client)
    data = b"Date,Narration,Debit,Credit\n2026-12-03,SHOP,10.00,\n2026-12-04,PAY,,50.00\n"
    form = _form(b, date_column="Date", payee_column="Narration", debit_column="Debit", credit_column="Credit")
    r = await client.post(f"{API}/transactions/import/preview", data=form, files={"file": ("a.csv", data, "text/csv")}, headers=own)
    assert r.status_code == 200, r.text
    assert [Decimal(x["amount"]) for x in r.json()["rows"]] == [Decimal("-10.00"), Decimal("50.00")]
    bad = await client.post(f"{API}/transactions/import/preview", data=_form(b, date_column="Date", payee_column="Narration"), files={"file": ("a.csv", data, "text/csv")}, headers=own)
    assert bad.status_code == 400 and "amount column" in bad.json()["detail"]


async def test_preview_checks_the_project_like_confirm(env):
    """Previewing an import into a project needs the same right as confirming it."""
    import uuid

    from tests.integration.helpers import auth, signed

    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    ed = auth(signed(f"imp-{uuid.uuid4().hex[:6]}", org_id=org, org_role="editor",
                     permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    ofx = {"file": ("s.ofx", OFX, "application/x-ofx")}
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=ofx, headers=ed)
    assert r.status_code == 403 and r.json()["detail"] == "no write access to this project", r.text
    gone = _form(b) | {"project_id": str(uuid.uuid4())}
    r = await client.post(f"{API}/transactions/import/preview", data=gone, files=ofx, headers=own)
    assert r.status_code == 400 and r.json()["detail"] == "invalid project", r.text
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=ofx, headers=own)
    assert r.status_code == 200, r.text
