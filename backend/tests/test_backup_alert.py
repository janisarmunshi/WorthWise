"""The backup scripts' failure email: who it goes to, and a failure that is reported, never swallowed."""

import pytest

from scripts import backup_alert
from app.core.config import settings
from app.services import mailer


@pytest.fixture
def address(tmp_path, monkeypatch):
    to = tmp_path / "alert-to"
    to.write_text(" owner@example.com \n")
    monkeypatch.setenv("BACKUP_ALERT_TO_FILE", str(to))
    monkeypatch.setattr(settings, "smtp_host", "mail.example.com")


def test_sends_to_the_address_in_the_file(address, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, **_: sent.append((to, subject, body)))
    assert backup_alert.main(["CountPanda backup failed", "the dump failed"]) == 0
    assert sent == [("owner@example.com", "CountPanda backup failed", "the dump failed")]


def test_a_failed_delivery_is_reported(address, monkeypatch, capsys):
    def broken(*_a, **_k):
        raise OSError("connection refused")

    monkeypatch.setattr(mailer, "_deliver", broken)
    assert backup_alert.main(["s", "b"]) == 1
    assert "connection refused" in capsys.readouterr().err


def test_no_mail_server_is_reported(address, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    assert backup_alert.main(["s", "b"]) == 1


def test_without_an_address_nothing_is_sent(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "_deliver", lambda *a, **_: sent.append(a))
    monkeypatch.setenv("BACKUP_ALERT_TO_FILE", str(tmp_path / "missing"))
    assert backup_alert.main(["s", "b"]) == 1
    assert sent == []


def test_needs_a_subject_and_a_body():
    assert backup_alert.main(["only a subject"]) == 2
