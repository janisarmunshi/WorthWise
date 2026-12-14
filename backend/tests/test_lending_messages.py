"""The reminder wording: one renderer for every channel."""

from datetime import date
from decimal import Decimal

from app.services.lending_reminders import render

D = Decimal
TODAY = date(2026, 12, 14)


def test_render_due_soon():
    m = render("Ravi", D("1000"), "USD", date(2026, 12, 20), TODAY, "Asha", None)
    assert m.subject == "A reminder about the money from Asha"
    assert m.text.split("\n") == [
        "Hello Ravi,", "",
        "This is a friendly reminder that 1,000.00 USD is due on 20 Dec 2026.",
        "", "Thank you,", "Asha",
    ]
    assert "is due on 14 Dec 2026" in render("R", D("5"), "USD", TODAY, TODAY, "A", None).text


def test_render_overdue():
    m = render("Ravi", D("2500.5"), "USD", date(2026, 12, 1), TODAY, "Asha", None, footer="Sent by WorthWise for Asha")
    lines = m.text.split("\n")
    assert lines[2] == "This is a friendly reminder that 2,500.50 USD was due on 1 Dec 2026 and is still outstanding."
    assert lines[-2:] == ["Asha", "Sent by WorthWise for Asha"]


def test_render_without_due_date():
    m = render("Ravi", D("1000"), "USD", None, TODAY, "Asha", None)
    assert m.text.split("\n")[2] == "This is a friendly reminder that 1,000.00 USD is still outstanding."


def test_render_mentions_rate_only_when_recorded():
    without = render("Ravi", D("1000"), "USD", date(2026, 12, 20), TODAY, "Asha", None).text
    with_rate = render("Ravi", D("1000"), "USD", date(2026, 12, 20), TODAY, "Asha", D("6.000")).text
    assert "interest" not in without
    lines = with_rate.split("\n")
    assert lines[3] == "As agreed, interest is 6% a year."
    assert lines[2] == without.split("\n")[2]  # the amount is untouched by interest
    assert "1,000.00 USD" in with_rate
