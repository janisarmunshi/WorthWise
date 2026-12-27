"""Which delivery errors are tried again, and what is recorded about them (never the message)."""
from __future__ import annotations

import smtplib

import httpx

from app.services import whatsapp
from app.services.notifications import error_label, is_transient


def _http_error(code: int) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "https://graph.facebook.com/v20.0/1/messages")
    return httpx.HTTPStatusError("boom", request=req, response=httpx.Response(code, request=req))


def test_network_and_busy_errors_are_transient():
    assert is_transient(TimeoutError()) and is_transient(ConnectionRefusedError())
    assert is_transient(smtplib.SMTPServerDisconnected("gone"))
    assert is_transient(smtplib.SMTPResponseException(451, b"try later"))
    assert is_transient(_http_error(503)) and is_transient(_http_error(429))
    assert is_transient(httpx.ConnectTimeout("slow"))


def test_refused_addresses_and_4xx_are_permanent():
    assert not is_transient(smtplib.SMTPRecipientsRefused({"a@b.c": (550, b"no")}))
    assert not is_transient(smtplib.SMTPResponseException(550, b"no such user"))
    assert not is_transient(_http_error(400)) and not is_transient(ValueError("bad"))


def test_error_label_never_holds_the_message():
    label = error_label(ValueError("Hello Asha, pay 500 SECRET"))
    assert label == "ValueError" and "SECRET" not in label
    assert error_label(_http_error(503)) == "HTTPStatusError 503"
    assert error_label(smtplib.SMTPResponseException(451, b"x")) == "SMTPResponseException 451"
    assert len(error_label(type("E" * 400, (Exception,), {})())) <= 300


async def test_whatsapp_uses_the_template_given(monkeypatch):
    sent = {}

    async def post(self, url, json=None, headers=None):
        sent.update(json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    await whatsapp.send_template("+911234567890", ["a"], template="todo_due_v1")
    assert sent["template"]["name"] == "todo_due_v1"
