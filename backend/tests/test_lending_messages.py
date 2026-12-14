"""The reminder wording: one renderer for every channel."""

from datetime import date, timedelta
from decimal import Decimal

from app.services.lending_reminders import fmt_short_date, render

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


# --- the automatic schedule ------------------------------------------------------------------

import pytest  # noqa: E402

from app.services.lending_reminders import current_stage, next_stage_on  # noqa: E402

DUE = date(2026, 12, 20)


@pytest.mark.parametrize("today, expected", [
    (date(2026, 12, 16), None),
    (date(2026, 12, 17), ("before", None)),
    (date(2026, 12, 18), None),
    (date(2026, 12, 20), ("due", None)),
    (date(2026, 12, 21), None),
    (date(2026, 12, 26), None),
    (date(2026, 12, 27), ("overdue", 1)),
    (date(2026, 12, 30), ("overdue", 1)),
    (date(2027, 1, 3), ("overdue", 2)),
    (date(2027, 1, 31), ("overdue", 6)),
    (date(2027, 2, 6), ("overdue", 6)),
    (date(2027, 2, 7), None),
])
def test_current_stage_table(today, expected):
    assert current_stage(DUE, today) == expected


def test_next_stage_on_skips_sent():
    assert next_stage_on(DUE, date(2026, 12, 14), set()) == date(2026, 12, 17)
    assert next_stage_on(DUE, date(2026, 12, 17), set()) == date(2026, 12, 17)
    assert next_stage_on(DUE, date(2026, 12, 17), {("before", None)}) == DUE
    assert next_stage_on(DUE, date(2026, 12, 18), set()) == DUE
    assert next_stage_on(DUE, DUE, {("due", None)}) == date(2026, 12, 27)
    assert next_stage_on(DUE, date(2026, 12, 28), {("overdue", 1)}) == date(2027, 1, 3)
    assert next_stage_on(DUE, date(2027, 1, 31), {("overdue", 6)}) is None
    assert next_stage_on(DUE, date(2027, 2, 6), {("overdue", 6)}) is None
    assert next_stage_on(DUE, date(2027, 2, 7), set()) is None


def test_mail_headers_carry_the_lender(monkeypatch):
    from app.core.config import settings
    from app.services.mailer import _build

    monkeypatch.setattr(settings, "smtp_from", "mail@worthwise.test")
    plain = _build("b@example.com", "Hi", "Body")
    assert plain["Reply-To"] is None
    assert plain["From"] == "mail@worthwise.test"
    msg = _build("b@example.com", "Hi", "Body", reply_to="asha@example.com", from_name="Asha Rao via WorthWise")
    assert msg["Reply-To"] == "asha@example.com"
    assert msg["From"] == "Asha Rao via WorthWise <mail@worthwise.test>"
    assert msg["To"] == "b@example.com" and msg["Subject"] == "Hi"
    assert msg.get_content().strip() == "Body"


def test_next_stage_on_is_today_while_the_current_stage_is_unsent():
    d16 = DUE + timedelta(days=16)
    assert next_stage_on(DUE, d16, set()) == d16
    assert next_stage_on(DUE, d16, {("overdue", 2)}) == DUE + timedelta(days=21)
    assert next_stage_on(DUE, DUE, set()) == DUE


async def test_deliver_raises_what_sending_raises(monkeypatch):
    from app.core.config import settings
    from app.services import mailer

    def broken(*a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(mailer, "_deliver", broken)
    with pytest.raises(OSError, match="connection refused"):
        await mailer.deliver("b@example.com", "Hi", "Body", reply_to="a@example.com", from_name="A via WorthWise")


async def test_deliver_without_a_server_only_logs(monkeypatch):
    from app.core.config import settings
    from app.services import mailer

    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(mailer, "_deliver", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not deliver")))
    await mailer.deliver("b@example.com", "Hi", "Body")


def test_fmt_short_date_drops_the_year_only_in_the_current_year():
    assert fmt_short_date(date(2026, 12, 1), date(2026, 12, 14)) == "1 Dec"
    assert fmt_short_date(date(2025, 12, 1), date(2026, 1, 5)) == "1 Dec 2025"
