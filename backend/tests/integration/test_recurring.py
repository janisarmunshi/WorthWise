"""Recurring entries: schedules that make transactions on their own."""

from datetime import date
from decimal import Decimal

from app.api.v1 import recurring as recurring_api
from app.core import db as core_db
from app.services.recurrence import first_index_after, occurrence, upcoming
from app.services.recurring_worker import run_once
from tests.integration.helpers import API, add_rate, book, make_org

D = Decimal


# --- the dates -----------------------------------------------------------------------------------
def test_monthly_on_the_31st_returns_to_the_31st():
    start = date(2026, 1, 31)
    got = [occurrence(start, "monthly", 1, i) for i in range(5)]
    assert got == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30), date(2026, 5, 31)]


def test_weekly_yearly_and_interval():
    assert occurrence(date(2026, 3, 2), "weekly", 2, 3) == date(2026, 4, 13)
    assert occurrence(date(2024, 2, 29), "yearly", 1, 1) == date(2025, 2, 28)
    assert occurrence(date(2024, 2, 29), "yearly", 4, 1) == date(2028, 2, 29)
    assert occurrence(date(2026, 11, 15), "monthly", 3, 1) == date(2027, 2, 15)
    assert occurrence(date(2026, 1, 1), "daily", 10, 2) == date(2026, 1, 21)


def test_upcoming_stops_at_the_end_or_the_count():
    start = date(2026, 1, 1)
    assert upcoming(start, "monthly", 1, 0, end=date(2026, 2, 15)) == [date(2026, 1, 1), date(2026, 2, 1)]
    assert len(upcoming(start, "monthly", 1, 0, remaining=2)) == 2
    assert first_index_after(start, "monthly", 1, date(2026, 3, 1)) == 3
    assert first_index_after(start, "monthly", 1, None) == 0


# --- through the API -----------------------------------------------------------------------------
async def _body(own, client, b, **over):
    return {
        "name": "Rent", "project_id": b["project"], "currency": "USD", "mode": "post",
        "frequency": "monthly", "interval": 1, "start_date": "2026-01-31",
        "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "500"},
            {"account_id": b["cash"], "direction": "credit", "amount": "500"},
        ],
    } | over


async def _txns(client, own, **params):
    r = await client.get(f"{API}/transactions", params=params, headers=own)
    assert r.status_code == 200, r.text
    return r.json()


async def _create(client, own, body, today, monkeypatch):
    monkeypatch.setattr(recurring_api, "_today", lambda: today)
    r = await client.post(f"{API}/recurring", json=body, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def test_monthly_entry_catches_up_and_never_repeats(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    rec = await _create(client, own, await _body(own, client, b), date(2026, 3, 31), monkeypatch)
    assert rec["next_due"] == "2026-04-30" and rec["generated_count"] == 3 and rec["status"] == "active"
    assert rec["upcoming"][0] == "2026-04-30"
    made = await _txns(client, own)
    assert sorted(t["date"] for t in made) == ["2026-01-31", "2026-02-28", "2026-03-31"]
    assert all(t["status"] == "posted" and t["recurring_entry_id"] == rec["id"] for t in made)
    # running again the same day, or later without a new due date, adds nothing
    again = await client.post(f"{API}/recurring/run-due", headers=own)
    assert again.json() == {"created": 0, "drafted": 0, "failed": 0}
    monkeypatch.setattr(recurring_api, "_today", lambda: date(2026, 4, 30))
    later = await client.post(f"{API}/recurring/run-due", headers=own)
    assert later.json()["created"] == 1
    assert len(await _txns(client, own)) == 4


async def test_review_mode_leaves_drafts_and_amounts_are_optional(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    body = await _body(own, client, b, name="Electricity", mode="draft", start_date="2026-03-05")
    for ln in body["lines"]:
        ln.pop("amount")
    rec = await _create(client, own, body, date(2026, 3, 5), monkeypatch)
    [t] = await _txns(client, own)
    assert t["status"] == "draft" and t["recurring_entry_id"] == rec["id"]
    assert "check the amounts" in t["notes"].lower()


async def test_automatic_posting_needs_amounts_that_balance(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    body = await _body(own, client, b)
    body["lines"][0].pop("amount")
    r = await client.post(f"{API}/recurring", json=body, headers=own)
    assert r.status_code == 422 and "draft for review" in r.text
    body = await _body(own, client, b)
    body["lines"][1]["amount"] = "400"
    r = await client.post(f"{API}/recurring", json=body, headers=own)
    assert r.status_code == 422


async def test_an_entry_that_cannot_post_becomes_a_draft_that_says_why(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "Ghana", "GHS")  # no USD -> GHS rate exists
    rec = await _create(
        client, own, await _body(own, client, b, start_date="2026-03-05"), date(2026, 3, 5), monkeypatch
    )
    [t] = await _txns(client, own)
    assert t["status"] == "draft" and "Not posted automatically" in t["notes"]
    assert rec["generated_count"] == 1 and rec["last_error"] is None


async def test_locked_books_leave_the_schedule_waiting_with_the_reason(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.put(f"{API}/households/current/lock-date", json={"lock_date": "2026-03-31"}, headers=own)
    assert r.status_code in (200, 204), r.text
    rec = await _create(
        client, own, await _body(own, client, b, start_date="2026-03-05"), date(2026, 3, 5), monkeypatch
    )
    assert rec["status"] == "attention" and rec["next_due"] == "2026-03-05"
    assert "2026-03-05" in rec["last_error"] and await _txns(client, own) == []
    # once the lock is lifted the next run makes it
    await client.put(f"{API}/households/current/lock-date", json={"lock_date": None}, headers=own)
    run = await client.post(f"{API}/recurring/run-due", headers=own)
    assert run.json()["created"] == 1
    [row] = [x for x in (await client.get(f"{API}/recurring", headers=own)).json()]
    assert row["status"] == "active" and row["last_error"] is None


async def test_pause_skip_run_now_and_finish(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    rec = await _create(
        client, own, await _body(own, client, b, start_date="2026-06-01", max_count=3), date(2026, 5, 1), monkeypatch
    )
    rid = rec["id"]
    assert rec["next_due"] == "2026-06-01" and await _txns(client, own) == []
    paused = await client.patch(f"{API}/recurring/{rid}", json={"active": False}, headers=own)
    assert paused.json()["status"] == "paused"
    monkeypatch.setattr(recurring_api, "_today", lambda: date(2026, 9, 1))
    assert (await client.post(f"{API}/recurring/run-due", headers=own)).json()["created"] == 0
    await client.patch(f"{API}/recurring/{rid}", json={"active": True}, headers=own)
    skipped = (await client.post(f"{API}/recurring/{rid}/skip", headers=own)).json()
    assert skipped["next_due"] == "2026-07-01" and skipped["generated_count"] == 1
    # the third (and last) one is due; the second is made by the catch-up
    run = (await client.post(f"{API}/recurring/run-due", headers=own)).json()
    assert run["created"] == 2
    final = [r for r in (await client.get(f"{API}/recurring", headers=own)).json()][0]
    assert final["status"] == "finished" and final["next_due"] is None and final["upcoming"] == []
    assert sorted(t["date"] for t in await _txns(client, own)) == ["2026-07-01", "2026-08-01"]


async def test_changing_the_rhythm_carries_on_after_the_last_entry(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    rec = await _create(
        client, own, await _body(own, client, b, start_date="2026-01-10"), date(2026, 2, 10), monkeypatch
    )
    assert rec["last_due"] == "2026-02-10"
    r = await client.patch(f"{API}/recurring/{rec['id']}", json={"frequency": "weekly"}, headers=own)
    assert r.json()["next_due"] == "2026-02-14"  # the next Saturday of the weekly rhythm from the 10th
    assert (await client.patch(f"{API}/recurring/{rec['id']}", json={"end_date": "2026-01-01"}, headers=own)).status_code == 422


async def test_deleting_keeps_the_entries_already_made(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    rec = await _create(client, own, await _body(own, client, b), date(2026, 1, 31), monkeypatch)
    assert (await client.delete(f"{API}/recurring/{rec['id']}", headers=own)).status_code == 204
    [t] = await _txns(client, own)
    assert t["recurring_entry_id"] is None
    assert (await client.get(f"{API}/recurring", headers=own)).json() == []


async def test_another_organisation_cannot_see_or_run_it(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    rec = await _create(client, own, await _body(own, client, b, start_date="2026-09-01"), date(2026, 1, 1), monkeypatch)
    other, _ = await make_org(client, currency="USD")
    assert (await client.get(f"{API}/recurring", headers=other)).json() == []
    assert (await client.post(f"{API}/recurring/{rec['id']}/run", headers=other)).status_code == 404


async def test_the_background_pass_makes_due_entries_for_every_household(env, monkeypatch):
    client, _, app_sessions = env
    monkeypatch.setattr(core_db, "SessionFactory", app_sessions)
    monkeypatch.setattr(recurring_api, "_today", lambda: date(2026, 1, 1))
    one, _ = await make_org(client, currency="USD")
    two, _ = await make_org(client, currency="USD")
    for own in (one, two):
        b = await book(client, own)
        r = await client.post(f"{API}/recurring", json=await _body(own, client, b, start_date="2026-02-01"), headers=own)
        assert r.status_code == 201, r.text
    assert await run_once(date(2026, 2, 1)) == 2
    assert await run_once(date(2026, 2, 1)) == 0
    for own in (one, two):
        assert len(await _txns(client, own)) == 1
