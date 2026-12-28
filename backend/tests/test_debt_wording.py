"""Wording for reminders to people who owe money: defaults, placeholders, links and the fixed footer."""
from __future__ import annotations

from app.services.debt_wording import DEFAULT_WORDING, Values, email_text, render

V = Values(name="Kofi", amount_owed="GHS 1,200.00", oldest_date="1 Nov 2026", days_late="27",
           due_date="6 Nov 2026", interest_rate="", your_name="Ama")


def test_placeholders_filled():
    subject, body = render("Hi {name}", "{name} owes {amount owed} since {oldest date}, "
                           "{days late} days late, due {due date}. {your name}", V)
    assert subject == "Hi Kofi"
    assert body == "Kofi owes GHS 1,200.00 since 1 Nov 2026, 27 days late, due 6 Nov 2026. Ama"


def test_blank_interest_line_dropped():
    _, body = render("s", "Hello\n{interest rate}\nBye", V)
    assert body == "Hello\nBye"
    _, body = render("s", "Hello\nInterest: {interest rate}\nBye", V.__class__(**{**V.__dict__, "interest_rate": "5%"}))
    assert body == "Hello\nInterest: 5%\nBye"


def test_links_removed_from_owner_text():
    subject, body = render("Pay at https://evil.example/x", "See www.evil.example or http://a.b/c now", V)
    assert "http" not in subject + body and "www" not in body
    # a value carrying a link is cleaned too
    _, body = render("s", "Hi {name}", V.__class__(**{**V.__dict__, "name": "Kofi https://x.y"}))
    assert "https" not in body


def test_unknown_placeholders_left():
    _, body = render("s", "Hi {nickname} {name}", V)
    assert body == "Hi {nickname} Kofi"


def test_footer_and_stop_link_always_added():
    footer = "Automated message from countpanda.com, sent for Ama"
    subject, body = email_text("s", "Pay up", footer, "https://countpanda.com/borrower/abc")
    assert body == f"Pay up\n\n--\nStop these reminders: https://countpanda.com/borrower/abc\n{footer}"
    assert body.endswith(footer)


def test_defaults_read_without_interest():
    assert sorted(DEFAULT_WORDING) == [0, 1, 2, 3]
    for level, (subject, body) in DEFAULT_WORDING.items():
        s, b = render(subject, body, V)
        assert "http" not in s + b and "{" not in s + b, level
        assert "Kofi" in b and "GHS 1,200.00" in b, level
        assert "\n\n\n" not in b
        assert "()" not in b and "  " not in b


def test_defaults_speak_in_one_voice():
    for level, (subject, body) in DEFAULT_WORDING.items():
        text = f" {subject} {body} "
        assert "We " not in text and " we " not in text and " us " not in text, level
        assert "{your name}" in body, level
