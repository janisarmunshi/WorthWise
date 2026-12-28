"""The reminder wording: one renderer for every channel."""

from datetime import date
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


# --- the automatic schedule: retired with the old loan sender; see debt_schedule's tests --------

import pytest  # noqa: E402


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
    """F15, on the reminder sender (its templates are fixed by level, so no template setting)."""
    from datetime import UTC, datetime

    from app.core.config import settings
    from app.models.debtor import Debtor
    from app.services import debt_reminders as dr

    d = Debtor(phone="+442079460958", whatsapp_consent_at=datetime.now(UTC))
    full = {"whatsapp_enabled": True, "whatsapp_token": "tok", "whatsapp_phone_number_id": "1"}
    for k, v in full.items():
        monkeypatch.setattr(settings, k, v)
    assert dr.whatsapp_ok(d) is True and dr.whatsapp_template(2) == "debt_level_2"
    for k in ("whatsapp_token", "whatsapp_phone_number_id"):
        monkeypatch.setattr(settings, k, " ")
        assert dr.whatsapp_ok(d) is False and dr.whatsapp_ready() is False
        monkeypatch.setattr(settings, k, full[k])
    monkeypatch.setattr(settings, "whatsapp_enabled", False)
    assert dr.whatsapp_ok(d) is False


def test_template_param():
    """F16."""
    from app.services.whatsapp import template_param

    assert template_param("Ravi\n\tKumar") == "Ravi Kumar"
    assert template_param("") == "-" and template_param(None) == "-" and template_param(" \n ") == "-"


def test_clean_name_and_is_stopped():
    """F6 and F1 helpers."""
    from datetime import UTC, datetime

    from app.models.debtor import Debtor
    from app.services.lending_reminders import clean_name, is_stopped

    assert clean_name("Ravi https://x.example/a?b  WWW.y.example\r\nKumar", "there") == "Ravi Kumar"
    assert clean_name("http://only.example", "there") == "there"
    t = datetime.now(UTC).isoformat()
    both = {"a@x.com": t, "b@x.com": t}
    assert is_stopped(Debtor(stops={"a@x.com": t}, email="a@x.com"))
    assert not is_stopped(Debtor(stops={"a@x.com": t}, email="c@x.com"))
    assert is_stopped(Debtor(stops=both, email="a@x.com"))
    assert is_stopped(Debtor(stops=both, email="b@x.com"))
    assert not is_stopped(Debtor(stops=both, email=None))
    assert not is_stopped(Debtor(stops={}, email="a@x.com"))
    assert not is_stopped(None)
