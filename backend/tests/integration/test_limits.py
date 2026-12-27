"""Limits on the requests that cost the most or reach other people: imports, exports, search,
nominee changes and emails, invitations and the public borrower page."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import event

from app.api import deps
from app.services import mailer
from app.services import rate_limit as rl
from tests.integration.helpers import API, book, make_org


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


# --- the limiter itself --------------------------------------------------------------------------

def test_the_limits_are_the_agreed_ones():
    assert rl.LIMITS == {
        "import": (30, rl.HOUR), "export": (10, rl.HOUR), "search": (120, rl.MINUTE),
        "nominee-change": (20, rl.DAY), "nominee-mail": (20, rl.DAY), "invite": (20, rl.DAY),
        "borrower": (60, rl.HOUR), "nominee-request": (5, rl.DAY),
    }
    assert rl.MAX_IMPORT_ROWS == 5000


def test_a_window_fills_then_frees_up(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(rl, "_now", lambda: clock[0])
    monkeypatch.setitem(rl.LIMITS, "search", (2, 60))
    rl.hit("search", "p1")
    rl.hit("search", "p1")
    with pytest.raises(HTTPException) as refused:
        rl.hit("search", "p1")
    assert refused.value.status_code == 429
    assert refused.value.headers["Retry-After"] == "60"
    assert "Try again in 1 minute" in refused.value.detail
    rl.hit("search", "p2")  # someone else has their own allowance
    clock[0] += 61
    rl.hit("search", "p1")  # the window has moved on


def _request(host, real_ip=None):
    headers = {"x-real-ip": real_ip} if real_ip else {}
    return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers)


def test_the_visitor_address_is_taken_from_the_proxy_only():
    assert rl.client_address(_request("127.0.0.1", "203.0.113.9")) == "203.0.113.9"
    assert rl.client_address(_request("198.51.100.4", "203.0.113.9")) == "198.51.100.4"
    assert rl.client_address(_request("127.0.0.1")) == "127.0.0.1"


# --- through the API -----------------------------------------------------------------------------

def _limit(monkeypatch, bucket, n):
    monkeypatch.setitem(rl.LIMITS, bucket, (n, rl.HOUR))


def _too_many(r):
    assert r.status_code == 429, r.text
    assert "Try again in" in r.json()["detail"] and int(r.headers["retry-after"]) > 0


async def test_search_is_limited_per_person(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client)
    other, _ = await make_org(client)
    _limit(monkeypatch, "search", 2)
    for _ in range(2):
        assert (await client.get(f"{API}/search", params={"q": "x"}, headers=own)).status_code == 200
    _too_many(await client.get(f"{API}/search", params={"q": "x"}, headers=own))
    assert (await client.get(f"{API}/search", params={"q": "x"}, headers=other)).status_code == 200


async def test_exports_and_restore_share_one_allowance(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client)
    _limit(monkeypatch, "export", 2)
    assert (await client.get(f"{API}/export/data", headers=own)).status_code == 200
    assert (await client.get(f"{API}/export/transactions.csv", headers=own)).status_code == 200
    _too_many(await client.get(f"{API}/export/data", headers=own))
    _too_many(await client.post(f"{API}/restore", files={"file": ("b.json", b"{}", "application/json")}, headers=own))


def _form(b, **extra):
    return {"project_id": b["project"], "source_account_id": b["cash"], "currency": "USD",
            "date_column": "Date", "payee_column": "Narration", "amount_column": "Amount", **extra}


def _csv(rows):
    body = "".join(f"2026-12-{1 + i % 28:02d},SHOP {i},-{i + 1}.00\n" for i in range(rows))
    return {"file": ("a.csv", ("Date,Narration,Amount\n" + body).encode(), "text/csv")}


async def test_import_preview_is_limited_and_refuses_huge_files(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    monkeypatch.setattr(rl, "MAX_IMPORT_ROWS", 3)
    big = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=_csv(4), headers=own)
    assert big.status_code == 400 and "at most 3 rows" in big.json()["detail"]
    _limit(monkeypatch, "import", 2)  # the refused big file counted as one
    assert (await client.post(f"{API}/transactions/import/preview", data=_form(b), files=_csv(3), headers=own)).status_code == 200
    _too_many(await client.post(f"{API}/transactions/import/preview", data=_form(b), files=_csv(1), headers=own))


async def test_a_bigger_preview_needs_no_more_database_queries(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    bind = deps.SessionFactory.kw["bind"].sync_engine
    counts = []
    for rows in (2, 20):
        seen = []

        def count(*_args, _seen=seen):
            _seen.append(1)

        event.listen(bind, "before_cursor_execute", count)
        try:
            r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=_csv(rows), headers=own)
        finally:
            event.remove(bind, "before_cursor_execute", count)
        assert r.status_code == 200 and len(r.json()["rows"]) == rows
        counts.append(len(seen))
    assert counts[0] == counts[1]


async def _nominee(client, own, email, notify=True):
    body = {"email": email, "wait_days": 7, "all_projects": True, "project_ids": [], "notify_now": notify}
    if not notify:
        body["inactivity_days"] = 90
    return await client.post(f"{API}/nominees", json=body, headers=own)


async def test_nominee_changes_are_limited_per_organisation(env, monkeypatch, mails):
    client, _, _ = env
    own, _ = await make_org(client)
    _limit(monkeypatch, "nominee-change", 2)
    first = await _nominee(client, own, "a@example.com", notify=False)
    assert first.status_code == 201, first.text
    assert (await client.patch(f"{API}/nominees/{first.json()['id']}", json={"all_projects": True, "project_ids": []}, headers=own)).status_code == 200
    _too_many(await client.delete(f"{API}/nominees/{first.json()['id']}", headers=own))


async def test_nominee_emails_are_limited_per_organisation(env, monkeypatch, mails):
    client, _, _ = env
    own, _ = await make_org(client)
    _limit(monkeypatch, "nominee-mail", 1)
    assert (await _nominee(client, own, "a@example.com")).status_code == 201
    quiet = await _nominee(client, own, "b@example.com", notify=False)
    assert quiet.status_code == 201  # no email, so not counted
    _too_many(await client.post(f"{API}/nominees/{quiet.json()['id']}/notify", headers=own))


async def test_invitations_are_limited_per_organisation(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client)
    _limit(monkeypatch, "invite", 0)
    _too_many(await client.post(f"{API}/members/invite", json={"email": "n@example.com", "role": "viewer",
                                                               "project_access": []}, headers=own))


async def test_the_borrower_page_is_limited_per_visitor(env, monkeypatch):
    client, _, _ = env
    _limit(monkeypatch, "borrower", 2)
    one = {"X-Real-IP": "203.0.113.7"}
    token = uuid.uuid4().hex
    for _ in range(2):
        assert (await client.get(f"{API}/borrower/{token}", headers=one)).status_code == 404
    _too_many(await client.post(f"{API}/borrower/{token}/stop", headers=one))
    assert (await client.get(f"{API}/borrower/{token}", headers={"X-Real-IP": "203.0.113.8"})).status_code == 404


async def test_a_refused_nominee_change_uses_no_allowance(env, monkeypatch, mails):
    client, _, _ = env
    own, _ = await make_org(client)
    _limit(monkeypatch, "nominee-change", 1)
    _limit(monkeypatch, "nominee-mail", 1)
    first = await _nominee(client, own, "a@example.com")
    assert first.status_code == 201, first.text  # the whole allowance is used now
    # refusals answer with their own reason, not "too many requests"
    assert (await _nominee(client, own, "a@example.com")).status_code == 409
    assert (await client.delete(f"{API}/nominees/{uuid.uuid4()}", headers=own)).status_code == 404
    assert (await client.patch(f"{API}/nominees/{uuid.uuid4()}", json={"all_projects": True, "project_ids": []},
                               headers=own)).status_code == 404
    assert (await client.post(f"{API}/nominees/{first.json()['id']}/notify", headers=own)).status_code == 409
    assert (await client.post(f"{API}/nominees/{first.json()['id']}/refuse", headers=own)).status_code == 409


def test_old_counts_are_forgotten(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(rl, "_now", lambda: clock[0])
    rl.reset()
    for i in range(500):
        rl.hit("borrower", f"10.0.{i // 250}.{i % 250}")
    assert len(rl._hits) == 500
    clock[0] += rl.HOUR + rl.SWEEP_EVERY + 1  # every window has passed
    rl.hit("borrower", "10.9.9.9")
    assert len(rl._hits) == 1
