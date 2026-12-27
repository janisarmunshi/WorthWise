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


# --- hostile files and harder layouts (final review) ----------------------------------------------

def _bomb(expanded_mb: int) -> bytes:
    """A small PDF whose one page's content expands to ``expanded_mb`` MB when read."""
    import zlib

    z = zlib.compressobj(9)
    chunk = b" " * (1024 * 1024)
    packed = b"".join(z.compress(chunk) for _ in range(expanded_mb)) + z.flush()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed + b"\nendstream",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def test_a_file_that_expands_hugely_is_refused_without_using_the_memory():
    import time

    bomb = _bomb(600)
    assert len(bomb) < 2 * 1024 * 1024
    started = time.monotonic()
    with pytest.raises(ImportError_, match="too large"):
        read_statement(bomb)
    assert time.monotonic() - started < 10


def test_any_reader_failure_is_a_plain_refusal(monkeypatch):
    def broken(*_a, **_k):
        raise AssertionError("pdfminer internal")

    monkeypatch.setattr(import_pdf.PDFPage, "create_pages", broken)
    with pytest.raises(ImportError_, match="could not be read as a PDF"):
        read_statement(_bytes("statement.pdf"))


@pytest.mark.parametrize("line, day", [
    ("05-Dec-2026 COFFEE HOUSE 120.00", date(2026, 12, 5)),
    ("05-Dec-26 COFFEE HOUSE 120.00", date(2026, 12, 5)),
    ("05 Dec 26 COFFEE HOUSE 120.00", date(2026, 12, 5)),
    ("Dec 05, 2026 COFFEE HOUSE 120.00", date(2026, 12, 5)),
])
def test_more_date_styles(line, day):
    rows, unread = parse_lines([line])
    assert unread == [] and [(r.date, r.payee_name) for r in rows] == [(day, "COFFEE HOUSE")]


def test_a_summary_line_of_dates_and_a_total_is_not_a_charge():
    rows, unread = parse_lines(["05/12/2026 25/12/2026 45,320.00", "05/12/2026 9876543 12 45,320.00"])
    assert rows == [] and len(unread) == 2


def test_a_side_box_on_the_same_line_does_not_take_over_the_amount():
    rows, _ = parse_lines(["05/12/2026 SWIGGY 450.00  Total Amount Due 45,320.00",
                           "06/12/2026 REFUND SHOP 75.00 CR  Minimum Amount Due 2,266.00"])
    assert [(r.payee_name, r.amount) for r in rows] == [("SWIGGY", Decimal("450.00")), ("REFUND SHOP", Decimal("-75.00"))]


def test_text_printed_twice_in_the_same_spot_is_read_once():
    """Some banks print each value twice on top of itself, one copy in a font whose digits read as letters."""
    pieces = [  # (y, x0, x1, text): made-up values in the shape of a real statement row
        (430.2, 207.8, 240.0, "20/11/2026"), (430.2, 207.8, 240.0, "20/11/2026"),
        (430.2, 250.0, 290.0, "12345678901"), (430.2, 250.1, 290.1, "12345678901"),
        (430.2, 300.0, 400.0, "COFFEE HOUSE PUNE IN"), (430.2, 300.0, 400.0, "COFFEE HOUSE PUNE IN"),
        (430.2, 450.0, 455.0, "10"), (430.2, 450.0, 455.0, "10"),
        (430.2, 534.6, 560.0, "1250.00"), (430.2, 533.4, 560.0, "b,cfa.aa"),
    ]
    assert import_pdf._join_line(pieces) == "20/11/2026  12345678901  COFFEE HOUSE PUNE IN  10  1250.00"
    rows, unread = parse_lines([import_pdf._join_line(pieces)])
    assert unread == [] and [(r.payee_name, r.amount, r.external_id) for r in rows] == [
        ("COFFEE HOUSE PUNE IN", Decimal("1250.00"), "12345678901")]


def test_side_by_side_pieces_are_all_kept():
    pieces = [(10.0, 0.0, 40.0, "05/12/2026"), (10.0, 45.0, 90.0, "SHOP"), (10.0, 95.0, 120.0, "450.00")]
    assert import_pdf._join_line(pieces) == "05/12/2026  SHOP  450.00"


def test_a_side_panel_to_the_left_of_a_row_does_not_hide_it():
    rows, unread = parse_lines([
        "9%  21/11/2026  12345678901  COFFEE HOUSE PUNE IN  12  450.00",
        "Grocery-63%  Fuel-9%  26/11/2026  12345678902  FUEL SURCHARGE  0  2.03 CR",
        "Pay by  05/01/2027  1,630.00",  # a notice with a date in it: not a purchase, and not listed
    ])
    assert [(r.date, r.payee_name, r.amount) for r in rows] == [
        (date(2026, 11, 21), "COFFEE HOUSE PUNE IN", Decimal("450.00")),
        (date(2026, 11, 26), "FUEL SURCHARGE", Decimal("-2.03")),
    ]
    assert unread == []


def test_amounts_in_a_disguised_font_are_read_from_their_shapes_and_the_hidden_decoy_is_ignored():
    st = read_statement(_bytes("disguised.pdf"))
    assert [(r.date, r.payee_name, r.amount, r.external_id) for r in st.rows] == [
        (date(2026, 12, 5), "COFFEE HOUSE PUNE IN", Decimal("1240.00"), "12345678901"),
        (date(2026, 12, 6), "REFUND SHOP", Decimal("-60.50"), "12345678902"),
    ]
    assert st.unread == []


@pytest.mark.parametrize("line, want", [
    ("03/11/2026 400001 MUMBAI STORE 120.00", (date(2026, 11, 3), "400001 MUMBAI STORE", Decimal("120.00"), None)),
    ("03/11/2026 12345678 ONLINE STORE 120.00", (date(2026, 11, 3), "ONLINE STORE", Decimal("120.00"), "12345678")),
])
def test_a_pincode_at_the_start_stays_in_the_description(line, want):
    rows, unread = parse_lines([line])
    assert unread == []
    assert [(r.date, r.payee_name, r.amount, r.external_id) for r in rows] == [want]


@pytest.mark.parametrize("line", [
    "03/11/2026 REFUND SHOP -450.00",
    "03/11/2026 REFUND SHOP (450.00)",
    "03/11/2026 REFUND SHOP 450.00-",
    "03/11/2026 REFUND SHOP -450.00 CR",
])
def test_a_minus_or_bracketed_amount_is_a_credit(line):
    rows, unread = parse_lines([line])
    assert unread == []
    assert [(r.payee_name, r.amount) for r in rows] == [("REFUND SHOP", Decimal("-450.00"))]


def test_a_bracketed_credit_beside_a_side_box_keeps_its_own_amount():
    rows, _ = parse_lines(["03/11/2026 REFUND SHOP (450.00) Total Amount Due 9,999.00"])
    assert [(r.payee_name, r.amount) for r in rows] == [("REFUND SHOP", Decimal("-450.00"))]


@pytest.mark.parametrize("line", [
    "03/11/2026 Previous balance (1,234.00)",
    "03/11/2026 Opening Balance 1,234.00",
    "03/11/2026 CLOSING BALANCE 1,234.00 CR",
    "03/11/2026 Total Amount Due -1,234.00",
    "03/11/2026 Minimum Amount Due 99.00",
])
def test_a_dated_summary_line_is_not_a_transaction(line):
    rows, unread = parse_lines([line])
    assert rows == [] and unread == [line]


def test_a_shop_with_balance_in_its_name_is_still_a_transaction():
    rows, _ = parse_lines(["03/11/2026 BALANCE FITNESS STUDIO 999.00"])
    assert [(r.payee_name, r.amount) for r in rows] == [("BALANCE FITNESS STUDIO", Decimal("999.00"))]


# --- the statement's other lines (summary figures), kept with where each word sits ---

from app.services.import_pdf import Piece, PrintedLine, other_lines  # noqa: E402


def test_other_lines_keep_summary_lines_with_positions_and_the_line_above():
    head = PrintedLine("Total Amount Due  Minimum Amount Due", (Piece(10, 90, "Total"),))
    values = PrintedLine("7,660.50  383.00", (Piece(12, 60, "7,660.50"), Piece(125, 160, "383.00")))
    txn = PrintedLine("03/11/2026 SHOP 10.00", (Piece(5, 200, "03/11/2026"),))
    notice = PrintedLine("Thank you for banking with us", (Piece(5, 200, "Thank"),))
    got = other_lines([head, values, txn, notice])
    assert [l.text for l in got] == ["7,660.50  383.00"]
    assert got[0].above is not None and got[0].above.text == head.text


def test_other_lines_stop_at_two_hundred():
    lines = [PrintedLine(f"Line {i} 1.00", (Piece(0, 10, "1.00"),)) for i in range(250)]
    assert len(other_lines(lines)) == 200


def test_the_statement_gives_its_other_lines_word_by_word():
    st = read_statement(_bytes("statement.pdf"))
    summary = [l for l in st.other if "Total amount due" in l.text]
    assert len(summary) == 1
    words = [p.text for p in summary[0].pieces]
    assert words[:4] == ["Total", "amount", "due", "4,152.05"]
    xs = [p.x0 for p in summary[0].pieces]
    assert xs == sorted(xs) and all(p.x0 <= p.x1 for p in summary[0].pieces)
    assert not any(import_pdf._START.match(l.text) for l in st.other)
