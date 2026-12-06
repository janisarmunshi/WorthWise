"""Bank reconciliation: tick entries off until the statement balance is matched, then lock them."""

from decimal import Decimal

from tests.integration.helpers import API, book, make_org, post_lines

D = Decimal


async def _bank(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    return own, b


async def _post(client, own, b, day, amount, *, money_in=True, **extra):
    lines = [(b["cash"], "debit" if money_in else "credit", amount), (b["income"] if money_in else b["expense"], "credit" if money_in else "debit", amount)]
    r = await post_lines(client, own, b["project"], lines, day=day, **extra)
    assert r.status_code == 201, r.text
    return r.json()


async def _state(client, own, b):
    r = await client.get(f"{API}/accounts/{b['cash']}/reconciliation", headers=own)
    assert r.status_code == 200, r.text
    return r.json()


async def _start(client, own, b, date, balance):
    r = await client.post(f"{API}/accounts/{b['cash']}/reconciliations", json={"statement_date": date, "statement_balance": balance, "currency": "USD"}, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def test_difference_closes_as_entries_are_ticked_and_completes_at_zero(env):
    client, _, _ = env
    own, b = await _bank(client)
    await _post(client, own, b, "2026-03-01", "1000")
    await _post(client, own, b, "2026-03-05", "40", money_in=False)
    await _post(client, own, b, "2026-03-09", "25", money_in=False)
    await _post(client, own, b, "2026-04-02", "7", money_in=False)  # after the statement
    rec = await _start(client, own, b, "2026-03-31", "935")
    assert D(rec["cleared_balance"]) == 0 and D(rec["difference"]) == 935 and not rec["balanced"]
    st = await _state(client, own, b)
    assert [(ln["date"], D(ln["amount"])) for ln in st["lines"]] == [("2026-03-01", D("1000")), ("2026-03-05", D("-40")), ("2026-03-09", D("-25"))]
    ids = [ln["line_id"] for ln in st["lines"]]
    r = await client.post(f"{API}/reconciliations/{rec['id']}/clear", json={"line_ids": ids[:2]}, headers=own)
    assert D(r.json()["cleared_balance"]) == 960 and D(r.json()["difference"]) == -25
    refuse = await client.post(f"{API}/reconciliations/{rec['id']}/complete", headers=own)
    assert refuse.status_code == 409 and "over" in refuse.json()["detail"]
    r = await client.post(f"{API}/reconciliations/{rec['id']}/clear", json={"line_ids": ids[2:]}, headers=own)
    assert r.json()["balanced"] is True and D(r.json()["difference"]) == 0
    done = await client.post(f"{API}/reconciliations/{rec['id']}/complete", headers=own)
    assert done.status_code == 200 and done.json()["completed_at"]
    after = await _state(client, own, b)
    assert after["open"] is None and after["last_completed"]["id"] == rec["id"]


async def test_reconciled_entries_are_locked_until_reversed_or_reopened(env):
    client, _, _ = env
    own, b = await _bank(client)
    t = await _post(client, own, b, "2026-03-01", "100")
    rec = await _start(client, own, b, "2026-03-31", "100")
    [line] = (await _state(client, own, b))["lines"]
    await client.post(f"{API}/reconciliations/{rec['id']}/clear", json={"line_ids": [line["line_id"]]}, headers=own)
    await client.post(f"{API}/reconciliations/{rec['id']}/complete", headers=own)
    void = await client.post(f"{API}/transactions/{t['id']}/void", json={"reason": "oops"}, headers=own)
    assert void.status_code == 409 and "reconciled" in void.json()["detail"]
    reopened = await client.post(f"{API}/reconciliations/{rec['id']}/reopen", headers=own)
    assert reopened.status_code == 200 and reopened.json()["completed_at"] is None
    ok = await client.post(f"{API}/transactions/{t['id']}/void", json={"reason": "oops"}, headers=own)
    assert ok.status_code == 200, ok.text


async def test_the_next_statement_starts_from_what_was_reconciled(env):
    client, _, _ = env
    own, b = await _bank(client)
    await _post(client, own, b, "2026-03-01", "500")
    first = await _start(client, own, b, "2026-03-31", "500")
    [ln] = (await _state(client, own, b))["lines"]
    await client.post(f"{API}/reconciliations/{first['id']}/clear", json={"line_ids": [ln["line_id"]]}, headers=own)
    await client.post(f"{API}/reconciliations/{first['id']}/complete", headers=own)
    await _post(client, own, b, "2026-04-10", "30", money_in=False)
    second = await _start(client, own, b, "2026-04-30", "470")
    assert D(second["cleared_balance"]) == 500 and D(second["difference"]) == -30
    st = await _state(client, own, b)
    assert [D(x["amount"]) for x in st["lines"]] == [D("-30")]  # the March line is not offered again
    # an older pass cannot be reopened while a newer one exists
    no = await client.post(f"{API}/reconciliations/{first['id']}/reopen", headers=own)
    assert no.status_code == 409


async def test_guards_one_open_pass_dates_and_account_types(env):
    client, _, _ = env
    own, b = await _bank(client)
    await _post(client, own, b, "2026-05-01", "10")
    rec = await _start(client, own, b, "2026-04-30", "0")
    again = await client.post(f"{API}/accounts/{b['cash']}/reconciliations", json={"statement_date": "2026-05-31", "statement_balance": "10", "currency": "USD"}, headers=own)
    assert again.status_code == 409
    assert (await _state(client, own, b))["lines"] == []  # dated after the statement
    cancel = await client.delete(f"{API}/reconciliations/{rec['id']}", headers=own)
    assert cancel.status_code == 204
    expense = await client.post(f"{API}/accounts/{b['expense']}/reconciliations", json={"statement_date": "2026-05-31", "statement_balance": "0", "currency": "USD"}, headers=own)
    assert expense.status_code == 422


async def test_a_card_balance_is_what_you_owe(env):
    client, _, _ = env
    own, b = await _bank(client)
    r = await post_lines(client, own, b["project"], [(b["expense"], "debit", "80"), (b["card"], "credit", "80")], day="2026-03-02")
    assert r.status_code == 201
    rec = (await client.post(f"{API}/accounts/{b['card']}/reconciliations", json={"statement_date": "2026-03-31", "statement_balance": "80", "currency": "USD"}, headers=own)).json()
    st = (await client.get(f"{API}/accounts/{b['card']}/reconciliation", headers=own)).json()
    assert [D(x["amount"]) for x in st["lines"]] == [D("80")]
    cleared = await client.post(f"{API}/reconciliations/{rec['id']}/clear", json={"line_ids": [st["lines"][0]["line_id"]]}, headers=own)
    assert cleared.json()["balanced"] is True
