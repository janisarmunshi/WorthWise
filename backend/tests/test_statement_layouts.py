"""Statement layouts: where a statement prints its totals, and the checks against the rows read."""
from __future__ import annotations

import uuid
from decimal import Decimal

from app.services.import_pdf import Piece, PrintedLine, other_lines
from app.services.statement_layouts import (
    Anchor, checks, clean_label, find_figures, parse_figure, propose_anchor, suggest,
)


def line(*words: tuple[float, float, str], above: PrintedLine | None = None) -> PrintedLine:
    return PrintedLine("  ".join(w[2] for w in words), tuple(Piece(*w) for w in words), above)


def spread(x0: float, text: str, char: float = 5.0) -> list[tuple[float, float, str]]:
    """Words of a phrase printed from x0, each letter `char` points wide."""
    out, x = [], x0
    for word in text.split():
        out.append((x, x + len(word) * char, word))
        x += (len(word) + 1) * char
    return out


def test_clean_label_drops_digits_signs_and_case():
    assert clean_label("Total Amount Due (₹) 4315XXXX0003") == "total amount due"
    assert clean_label("Payments/Credits:") == "payments/credits"
    long = clean_label("word " * 20)
    assert len(long) <= 60 and not long.endswith(" ") and long.split() == ["word"] * (len(long.split()))


def test_parse_figure_reads_indian_grouping_and_credit_marks():
    assert parse_figure("1,23,456.00") == Decimal("123456.00")
    assert parse_figure("2,000.00 CR") == Decimal("-2000.00")
    assert parse_figure("(450.00)") == Decimal("-450.00")
    assert parse_figure("450.00-") == Decimal("-450.00")
    assert parse_figure("`7,660.50") == Decimal("7660.50")  # some banks print the rupee sign as `
    assert parse_figure("Due") is None


def test_propose_same_line():
    l = line(*spread(10, "Total Amount Due"), (100, 140, "7,660.50"))
    assert propose_anchor(l, 3) == Anchor("total amount due", "same_line", 0)


def test_propose_same_line_second_figure_on_a_shared_line():
    l = line(*spread(10, "Total amount due 4,152.05 Minimum amount due 210.00"))
    assert propose_anchor(l, 3) == Anchor("total amount due", "same_line", 0)
    assert propose_anchor(l, 7) == Anchor("minimum amount due", "same_line", 0)


def test_propose_below_takes_the_closest_heading():
    head = line(*spread(10, "Total Amount Due"), *spread(120, "Minimum Amount Due"))
    values = line((12, 60, "7,660.50"), (125, 160, "383.00"), above=head)
    assert propose_anchor(values, 1) == Anchor("minimum amount due", "below", 0)
    assert propose_anchor(values, 0) == Anchor("total amount due", "below", 0)


def test_propose_needs_an_amount_and_words():
    l = line(*spread(10, "Total Amount Due"), (100, 140, "7,660.50"))
    assert propose_anchor(l, 0) is None
    assert propose_anchor(line((0, 40, "5.00")), 0) is None


def test_find_figures_both_ways_and_markers():
    same = line(*spread(10, "Total Amount Due"), (100, 160, "1,23,456.00"))
    head = line(*spread(10, "Previous Balance"), *spread(120, "Payments"))
    values = line((12, 60, "2,000.00"), (62, 72, "CR"), (125, 160, "900.00"), above=head)
    anchors = {
        "total_due": Anchor("total amount due", "same_line", 0),
        "previous_balance": Anchor("previous balance", "below", 0),
        "credits": Anchor("payments", "below", 0),
        "charges": Anchor("purchases", "same_line", 0),
    }
    got = find_figures([same, values], anchors)
    assert got == {"total_due": Decimal("123456.00"), "previous_balance": Decimal("-2000.00"),
                   "credits": Decimal("900.00"), "charges": None}


def test_labels_in_transaction_lines_are_ignored():
    txn = line(*spread(5, "03/11/2026 TOTAL AMOUNT DUE STORE 500.00"))
    real = line(*spread(5, "Total Amount Due 900.00"))
    anchors = {"total_due": Anchor("total amount due", "same_line", 0)}
    assert find_figures([txn, real], anchors) == {"total_due": Decimal("900.00")}
    assert find_figures(other_lines([txn, real]), anchors) == {"total_due": Decimal("900.00")}


def test_checks():
    amounts = [Decimal("100"), Decimal("50"), Decimal("-30")]
    figures = {"charges": Decimal("150"), "credits": Decimal("30"), "previous_balance": Decimal("500"),
               "total_due": Decimal("620"), "minimum_due": Decimal("31")}
    got = checks(amounts, figures)
    assert [(c.name, c.ok) for c in got] == [("charges", True), ("credits", True), ("balance", True)]
    off = checks(amounts, {**figures, "charges": Decimal("160")})
    assert off[0].ok is False and off[0].difference == Decimal("-10.00")
    assert off[0].statement == Decimal("160") and off[0].read == Decimal("150")
    assert [c.name for c in checks(amounts, {"charges": Decimal("150"), "total_due": Decimal("620")})] == ["charges"]
    # a credits figure printed as a credit (CR) is the same amount
    assert checks(amounts, {"credits": Decimal("-30")})[0].ok is True
    assert checks(amounts, {"charges": Decimal("150.01")})[0].ok is True  # within a paisa


def test_suggest_orders_own_first_then_most_found_max_three():
    lines = [line(*spread(5, "Total Amount Due 900.00 Minimum Due 45.00"))]
    total = {"total_due": Anchor("total amount due", "same_line", 0)}
    both = {**total, "minimum_due": Anchor("minimum due", "same_line", 0)}
    missing = {"total_due": Anchor("amount payable", "same_line", 0)}
    ids = [uuid.uuid4() for _ in range(6)]
    layouts = [(ids[0], False, both), (ids[1], True, total), (ids[2], False, missing),
               (ids[3], False, total), (ids[4], True, both), (ids[5], False, both)]
    assert suggest(layouts, lines) == [ids[4], ids[1], ids[0]]


def test_a_transaction_after_a_side_panel_is_not_a_summary_figure():
    """Final review I-1: the transaction part of a line is cut off; the side panel before it stays."""
    mixed = line(*spread(5, "Minimum Due 500.00"), *spread(200, "05/12/2026 PAYMENTS REVERSAL 450.00 CR"))
    real = line(*spread(5, "Payments 9,000.00 CR"))
    got = other_lines([mixed, real])
    assert [l.text for l in got] == ["Minimum  Due  500.00", "Payments  9,000.00  CR"] or [
        " ".join(p.text for p in l.pieces) for l in got] == ["Minimum Due 500.00", "Payments 9,000.00 CR"]
    anchors = {"credits": Anchor("payments", "same_line", 0), "minimum_due": Anchor("minimum due", "same_line", 0)}
    assert find_figures(got, anchors) == {"credits": Decimal("-9000.00"), "minimum_due": Decimal("500.00")}


def test_labels_drop_email_like_words():
    """Final review M-3."""
    assert clean_label("Total due rahul@example.com") == "total due"


def test_a_very_long_line_is_cut():
    """Final review M-5: a hostile file cannot send one huge line to the browser."""
    long = line(*[(i * 10.0, i * 10.0 + 8, "word") for i in range(500)], (6000, 6040, "1.00"))
    got = other_lines([long])
    assert all(len(l.pieces) <= 60 and len(l.text) <= 300 for l in got)
