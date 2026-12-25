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
    m = render("Ravi", D("2500.5"), "USD", date(2026, 12, 1), TODAY, "Asha", None, footer="Sent by CountPanda for Asha")
    lines = m.text.split("\n")
    assert lines[2] == "This is a friendly reminder that 2,500.50 USD was due on 1 Dec 2026 and is still outstanding."
    assert lines[-2:] == ["Asha", "Sent by CountPanda for Asha"]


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
    msg = _build("b@example.com", "Hi", "Body", reply_to="asha@example.com", from_name="Asha Rao via CountPanda")
    assert msg["Reply-To"] == "asha@example.com"
    assert msg["From"] == "Asha Rao via CountPanda <mail@worthwise.test>"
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
        await mailer.deliver("b@example.com", "Hi", "Body", reply_to="a@example.com", from_name="A via CountPanda")


async def test_deliver_without_a_server_only_logs(monkeypatch):
    from app.core.config import settings
    from app.services import mailer

    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(mailer, "_deliver", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not deliver")))
    await mailer.deliver("b@example.com", "Hi", "Body")


def test_fmt_short_date_drops_the_year_only_in_the_current_year():
    assert fmt_short_date(date(2026, 12, 1), date(2026, 12, 14)) == "1 Dec"
    assert fmt_short_date(date(2025, 12, 1), date(2026, 1, 5)) == "1 Dec 2025"


# --- final review fixes ----------------------------------------------------------------------


class _FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL; ``fail`` names the step that raises."""

    instances: list = []

    def __init__(self, *a, fail: str | None = None, **k):
        self.fail, self.sent, self.closed = fail, [], False
        _FakeSMTP.instances.append(self)

    def _step(self, name):
        if self.fail == name:
            import smtplib
            raise smtplib.SMTPServerDisconnected(f"{name} broke")

    def ehlo(self): self._step("ehlo")
    def has_extn(self, name): return False
    def login(self, *a): self._step("login")
    def send_message(self, msg): self._step("send"); self.sent.append(msg)
    def quit(self): self._step("quit")
    def close(self): self.closed = True; self._step("close")


@pytest.mark.parametrize("ssl_on", [True, False])
def test_a_failing_quit_after_delivery_is_not_a_failure(monkeypatch, ssl_on):
    """F8: once send_message returned, QUIT or close raising must not mark the mail failed."""
    from app.core.config import settings
    from app.services import mailer

    monkeypatch.setattr(settings, "smtp_use_ssl", ssl_on)
    monkeypatch.setattr(settings, "smtp_username", "")
    class QuitAndCloseBreak(_FakeSMTP):
        def quit(self):
            raise OSError("quit broke")

        def close(self):
            raise OSError("close broke")

    for make in (lambda *a, **k: _FakeSMTP(*a, fail="quit", **k), QuitAndCloseBreak):
        _FakeSMTP.instances.clear()
        monkeypatch.setattr(mailer.smtplib, "SMTP_SSL" if ssl_on else "SMTP", make)
        mailer._deliver("b@example.com", "Hi", "Body")  # does not raise
        assert len(_FakeSMTP.instances[0].sent) == 1


def test_a_failing_send_still_raises(monkeypatch):
    from app.core.config import settings
    from app.services import mailer

    monkeypatch.setattr(settings, "smtp_use_ssl", True)
    _FakeSMTP.instances.clear()
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", lambda *a, **k: _FakeSMTP(*a, fail="send", **k))
    import smtplib
    with pytest.raises(smtplib.SMTPServerDisconnected, match="send broke"):
        mailer._deliver("b@example.com", "Hi", "Body")
    assert _FakeSMTP.instances[0].closed is True


def test_whatsapp_ok_needs_every_setting(monkeypatch):
    """F15."""
    from datetime import UTC, datetime

    from app.core.config import settings
    from app.models.lending import Lending
    from app.services import lending_reminders as lr

    ln = Lending(contact_phone="+442079460958", whatsapp_consent_at=datetime.now(UTC))
    full = {"whatsapp_enabled": True, "whatsapp_token": "tok", "whatsapp_phone_number_id": "1", "whatsapp_template": "t"}
    for k, v in full.items():
        monkeypatch.setattr(settings, k, v)
    assert lr._whatsapp_ok(ln) is True
    for k in ("whatsapp_token", "whatsapp_phone_number_id", "whatsapp_template"):
        monkeypatch.setattr(settings, k, " ")
        assert lr._whatsapp_ok(ln) is False and lr._whatsapp_candidate() == []
        monkeypatch.setattr(settings, k, full[k])


def test_template_param():
    """F16."""
    from app.services.whatsapp import template_param

    assert template_param("Ravi\n\tKumar") == "Ravi Kumar"
    assert template_param("") == "-" and template_param(None) == "-" and template_param(" \n ") == "-"


def test_clean_name_and_is_stopped():
    """F6 and F1 helpers."""
    from datetime import UTC, datetime

    from app.models.lending import Lending
    from app.services.lending_reminders import clean_name, is_stopped

    assert clean_name("Ravi https://x.example/a?b  WWW.y.example\r\nKumar", "there") == "Ravi Kumar"
    assert clean_name("http://only.example", "there") == "there"
    t = datetime.now(UTC).isoformat()
    both = {"a@x.com": t, "b@x.com": t}
    assert is_stopped(Lending(stops={"a@x.com": t}, contact_email="a@x.com"))
    assert not is_stopped(Lending(stops={"a@x.com": t}, contact_email="c@x.com"))
    assert is_stopped(Lending(stops=both, contact_email="a@x.com"))
    assert is_stopped(Lending(stops=both, contact_email="b@x.com"))
    assert not is_stopped(Lending(stops=both, contact_email=None))
    assert not is_stopped(Lending(stops={}, contact_email="a@x.com"))
