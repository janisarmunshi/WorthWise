"""Reading card statement PDFs (made-up statements made by tests/fixtures/make_statements.py)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.services import import_pdf
from app.services.import_csv import ImportError_
from app.services.import_pdf import PasswordNeeded, parse_lines, read_statement
from app.services.import_statements import detect_format
from tests.fixtures.make_statements import LOCKED_PASSWORD

FIX = Path(__file__).parent / "fixtures"


def _bytes(name: str) -> bytes:
    return (FIX / name).read_bytes()


def test_a_pdf_is_recognised_by_name_or_content():
    assert detect_format("statement.PDF", b"anything") == "pdf"
    assert detect_format("download", b"%PDF-1.7\n...") == "pdf"


def test_the_statement_gives_every_transaction_with_charges_positive():
    got = read_statement(_bytes("statement.pdf"))
    assert [(r.date, r.payee_name, r.amount, r.external_id) for r in got.rows] == [
        (date(2026, 11, 2), "SUNRISE GROCERS PUNE", Decimal("1245.50"), "11223344551"),
        (date(2026, 11, 3), "METRO FUEL STATION", Decimal("2000.00"), "11223344552"),
        (date(2026, 11, 5), "PAYMENT RECEIVED THANK YOU", Decimal("-15000.00"), "11223344553"),
        (date(2026, 11, 7), "CLOUDNOTE SUBSCRIPTION", Decimal("1020.35"), "11223344554"),
        (date(2026, 11, 9), "BOOKWORM ONLINE REFUND", Decimal("-499.00"), "11223344555"),
        (date(2026, 11, 12), "CITY PHARMACY", Decimal("386.20"), "11223344556"),  # page 2
        (date(2026, 11, 14), "ANNUAL FEE REVERSAL", Decimal("-500.00"), "11223344557"),
    ]
    assert [r.row_number for r in got.rows] == list(range(1, 8))


def test_a_dated_line_without_an_amount_is_listed_not_dropped():
    got = read_statement(_bytes("statement.pdf"))
    assert len(got.unread) == 1
    assert got.unread[0].startswith("13/11/2026") and "EMI CONVERSION" in got.unread[0]


def test_summary_and_advert_text_give_no_rows():
    got = read_statement(_bytes("statement.pdf"))
    names = " ".join(r.payee_name for r in got.rows)
    assert "Statement" not in names and "points" not in names.lower() and "due" not in names.lower()


def test_a_locked_statement_needs_its_password():
    with pytest.raises(PasswordNeeded) as missing:
        read_statement(_bytes("statement_locked.pdf"))
    assert missing.value.wrong is False
    with pytest.raises(PasswordNeeded) as wrong:
        read_statement(_bytes("statement_locked.pdf"), password="not-it")
    assert wrong.value.wrong is True
    assert "not-it" not in str(wrong.value)
    opened = read_statement(_bytes("statement_locked.pdf"), password=LOCKED_PASSWORD)
    assert len(opened.rows) == 7


def test_a_scanned_statement_is_refused():
    with pytest.raises(ImportError_, match="no text"):
        read_statement(_bytes("scanned.pdf"))


def test_a_statement_with_no_transaction_lines_says_why():
    with pytest.raises(ImportError_, match="No card transactions were found"):
        read_statement(_bytes("no_table.pdf"))


def test_too_many_pages_or_too_big_is_refused():
    with pytest.raises(ImportError_, match="50 pages"):
        read_statement(_bytes("pages_51.pdf"))
    with pytest.raises(ImportError_, match="10 MB"):
        read_statement(b"%PDF-1.4\n" + b"0" * (import_pdf.MAX_PDF_BYTES + 1))


def test_something_that_is_not_a_pdf_is_refused():
    with pytest.raises(ImportError_, match="PDF"):
        read_statement(b"%PDF-1.4 this is not really a pdf")


@pytest.mark.parametrize("line, want", [
    ("03-11-2026 COFFEE HOUSE 120.00", (date(2026, 11, 3), "COFFEE HOUSE", Decimal("120.00"), None)),
    ("03/11/26 COFFEE HOUSE 1,120.00 Dr", (date(2026, 11, 3), "COFFEE HOUSE", Decimal("1120.00"), None)),
    ("3 Nov 2026 REFUND SHOP 75.10 Cr", (date(2026, 11, 3), "REFUND SHOP", Decimal("-75.10"), None)),
    ("03/11/2026 998877665544 ONLINE STORE 7 12.00 1,000.00",
     (date(2026, 11, 3), "ONLINE STORE", Decimal("1000.00"), "998877665544")),
])
def test_the_line_rule(line, want):
    rows, unread = parse_lines([line])
    assert unread == []
    assert [(r.date, r.payee_name, r.amount, r.external_id) for r in rows] == [want]


def test_a_dated_line_with_a_bad_date_is_unread():
    rows, unread = parse_lines(["31/02/2026 NOT A DAY 10.00", "Statement date 15/11/2026"])
    assert rows == [] and unread == ["31/02/2026 NOT A DAY 10.00"]
