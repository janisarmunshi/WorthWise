"""A background job that fails emails the owner once a day per job, with no personal data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import settings
from app.services import (  # noqa: F401
    mailer,
    notification_kinds,
    notifications,
    ops_alert,
    recurring_worker,
)
from app.services.notifications import Kind

NOW = datetime(2027, 1, 2, 3, 30, tzinfo=UTC)


@pytest.fixture
def mail(tmp_path, monkeypatch):
    sent: list[tuple[str, str, str]] = []
    to_file = tmp_path / "alert-to"
    to_file.write_text("owner@example.com\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ops_alert_to_file", str(to_file))
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, **kw: sent.append((to, subject, body)))
    ops_alert.reset()
    yield sent
    ops_alert.reset()


async def test_one_email_per_job_per_day(mail):
    boom = RuntimeError("could not reach kofi@example.com about 100.00 USD")
    assert await ops_alert.job_failed("notifications: debt_reminder", boom, NOW) is True
    assert await ops_alert.job_failed("notifications: debt_reminder", boom, NOW + timedelta(hours=5)) is False
    assert await ops_alert.job_failed("notifications: todo_due", boom, NOW) is True
    assert await ops_alert.job_failed("notifications: debt_reminder", boom, NOW + timedelta(days=1)) is True
    assert len(mail) == 3
    to, subject, body = mail[0]
    assert to == "owner@example.com"
    assert subject == "CountPanda: a background job failed"
    assert "notifications: debt_reminder" in body and "RuntimeError" in body and "03:30 UTC on 2027-01-02" in body
    assert "kofi" not in body and "100.00" not in body  # the error's text never goes out


async def test_no_address_no_email(mail, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ops_alert_to_file", str(tmp_path / "missing"))
    assert await ops_alert.job_failed("notifications", RuntimeError("x"), NOW) is False
    assert mail == []


async def test_no_mail_server_no_email(mail, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    assert await ops_alert.job_failed("notifications", RuntimeError("x"), NOW) is False
    assert mail == []


async def test_a_mail_failure_is_swallowed_and_not_retried_the_same_day(mail, monkeypatch):
    calls = []

    def broken(*a, **k):
        calls.append(1)
        raise OSError("mail server down")

    monkeypatch.setattr(mailer, "_deliver", broken)
    assert await ops_alert.job_failed("notifications", RuntimeError("x"), NOW) is False
    assert await ops_alert.job_failed("notifications", RuntimeError("x"), NOW) is False
    assert calls == [1]


async def test_failing_producer_and_purge_alert(mail, monkeypatch):
    async def boom(now):
        raise RuntimeError("permission denied for table account")

    async def nothing(now):
        return 0

    async def prepare(session, row, now):
        return None

    monkeypatch.setattr(notifications, "KINDS", {
        "bad": Kind("bad", boom, prepare, purge=boom),
        "good": Kind("good", nothing, prepare),
    })
    monkeypatch.setattr(notifications, "send_due", nothing)
    monkeypatch.setattr(notifications, "purge_old", nothing)
    await notifications.run_notifications(NOW)
    assert sorted(line.split("\n")[0] for _, _, line in mail) == [
        'The background job "clean-up: bad" failed at 03:30 UTC on 2027-01-02.',
        'The background job "notifications: bad" failed at 03:30 UTC on 2027-01-02.',
    ]


async def test_failing_worker_pass_alerts(mail, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("db down")

    async def nothing(*a, **k):
        return 0

    monkeypatch.setattr(recurring_worker, "run_once", boom)
    monkeypatch.setattr(settings, "rate_feed_enabled", False)
    monkeypatch.setattr(settings, "price_feed_enabled", False)
    monkeypatch.setattr("app.services.nominees.run_due", nothing)
    monkeypatch.setattr("app.services.reminders.run_reminders", nothing)
    monkeypatch.setattr(notifications, "run_notifications", nothing)
    await recurring_worker.run_passes(NOW)
    assert len(mail) == 1 and '"recurring entries and prices"' in mail[0][2]
