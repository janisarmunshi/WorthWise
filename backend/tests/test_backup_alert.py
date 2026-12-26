"""The backup scripts' failure email: who it goes to and what happens without an address."""

from scripts import backup_alert
from app.services import mailer


def test_sends_to_the_address_in_the_file(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    to = tmp_path / "alert-to"
    to.write_text(" owner@example.com \n")
    monkeypatch.setenv("BACKUP_ALERT_TO_FILE", str(to))
    assert backup_alert.main(["CountPanda backup failed", "the dump failed"]) == 0
    assert sent == [("owner@example.com", "CountPanda backup failed", "the dump failed")]


def test_without_an_address_nothing_is_sent(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda *a: sent.append(a))
    monkeypatch.setenv("BACKUP_ALERT_TO_FILE", str(tmp_path / "missing"))
    assert backup_alert.main(["s", "b"]) == 1
    assert sent == []


def test_needs_a_subject_and_a_body(monkeypatch):
    assert backup_alert.main(["only a subject"]) == 2
