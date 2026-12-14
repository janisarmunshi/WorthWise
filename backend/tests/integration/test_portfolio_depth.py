"""Portfolio depth: depreciation estimates, history with a benchmark, documents, nominee per asset,
and who may read the portfolio."""

from datetime import date
from decimal import Decimal

from app.api.v1 import holdings as holdings_api
from tests.integration.helpers import API, auth, book, make_org, signed

D = Decimal
PDF = b"%PDF-1.4\n%test\n"


async def _setup(client, monkeypatch, today=date(2026, 12, 31)):
    monkeypatch.setattr(holdings_api, "_today", lambda: today)
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    return own, org, b


async def _holding(client, own, b, **body):
    r = await client.post(f"{API}/holdings", json={"project_id": b["project"], "currency": "USD"} | body, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def _buy(client, own, b, hid, on, units, amount):
    r = await client.post(f"{API}/holdings/{hid}/trades", headers=own,
                          json={"kind": "buy", "on": on, "units": units, "amount": amount, "pay_account_id": b["cash"]})
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_car_is_estimated_down_from_cost_and_then_from_a_valuation(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2027, 1, 1))
    car = await _holding(client, own, b, name="Car", kind="vehicle", depreciation_rate="20")
    await _buy(client, own, b, car["id"], "2026-01-01", "1", "10000")
    d = (await client.get(f"{API}/holdings/{car['id']}", headers=own)).json()
    assert d["estimated"] is True
    assert D("7990") < D(d["market_value"]) < D("8010")  # a year at 20% reducing
    # a real valuation wins on its day, and estimates carry on from it
    r = await client.post(f"{API}/holdings/{car['id']}/prices", json={"as_of": "2027-01-01", "price": "9000"}, headers=own)
    d = r.json()
    assert d["estimated"] is False and D(d["market_value"]) == D("9000.00")


async def test_settings_change_and_automatic_prices_need_a_code_and_the_right_kind(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    fund = await _holding(client, own, b, name="Index fund", kind="mutual_fund")
    r = await client.patch(f"{API}/holdings/{fund['id']}", json={"price_source": "amfi"}, headers=own)
    assert r.status_code == 422 and "code" in r.json()["detail"]
    r = await client.patch(f"{API}/holdings/{fund['id']}", json={"price_source": "coingecko", "symbol": "bitcoin"}, headers=own)
    assert r.status_code == 422
    r = await client.patch(f"{API}/holdings/{fund['id']}", headers=own,
                           json={"price_source": "amfi", "symbol": "120716", "nominee_name": "Asha (daughter)"})
    assert r.status_code == 200, r.text
    assert r.json()["price_source"] == "amfi" and r.json()["nominee_name"] == "Asha (daughter)"
    r = await client.patch(f"{API}/holdings/{fund['id']}", json={"nominee_name": None}, headers=own)
    assert r.json()["nominee_name"] is None and r.json()["price_source"] == "amfi"


async def test_history_month_by_month_with_a_benchmark(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 12, 31))
    s = await _holding(client, own, b, name="Shares", kind="stock")
    await _buy(client, own, b, s["id"], "2026-01-01", "10", "1000")
    await client.post(f"{API}/holdings/{s['id']}/prices", json={"as_of": "2026-06-30", "price": "120"}, headers=own)
    h = (await client.get(f"{API}/portfolio/history", params={"months": 12, "benchmark_rate": "10"}, headers=own)).json()
    pts = {p["on"]: p for p in h["points"]}
    assert list(pts)[0] == "2026-01-31" and list(pts)[-1] == "2026-12-31" and len(pts) == 12
    assert pts["2026-03-31"]["all_priced"] is False and D(pts["2026-03-31"]["value"]) == D("1000.00")  # no price yet: at cost
    assert D(pts["2026-12-31"]["value"]) == D("1200.00") and D(pts["2026-12-31"]["cost"]) == D("1000.00")
    assert D("1095") < D(pts["2026-12-31"]["benchmark"]) < D("1100")  # 1000 for 364 days at 10%
    empty_own, _, _ = await _setup(client, monkeypatch)
    assert (await client.get(f"{API}/portfolio/history", headers=empty_own)).json()["points"] == []


async def test_documents_are_kept_with_a_holding(env, monkeypatch, tmp_path):
    client, _, _ = env
    monkeypatch.setattr(holdings_api.att.settings, "attachment_dir", str(tmp_path))
    own, _, b = await _setup(client, monkeypatch)
    flat = await _holding(client, own, b, name="Flat", kind="property")
    r = await client.post(f"{API}/holdings/{flat['id']}/documents", files={"file": ("deed.pdf", PDF, "application/pdf")}, headers=own)
    assert r.status_code == 201, r.text
    doc = r.json()["documents"][0]
    assert doc["name"] == "deed.pdf" and doc["content_type"] == "application/pdf"
    got = await client.get(f"{API}/holdings/{flat['id']}/documents/{doc['id']}", headers=own)
    assert got.status_code == 200 and got.content == PDF
    bad = await client.post(f"{API}/holdings/{flat['id']}/documents", files={"file": ("x.exe", b"MZ....", "application/octet-stream")}, headers=own)
    assert bad.status_code == 415
    r = await client.delete(f"{API}/holdings/{flat['id']}/documents/{doc['id']}", headers=own)
    assert r.status_code == 200 and r.json()["documents"] == []
    assert list(tmp_path.rglob("*.pdf")) == []


async def test_viewers_read_holdings_only_where_they_see_full_amounts(env, monkeypatch):
    client, _, _ = env
    own, org, b = await _setup(client, monkeypatch)
    await _holding(client, own, b, name="Gold", kind="gold")
    plain = auth(signed("viewer-plain", org_id=org, org_role="viewer", permissions=["report.view"]))
    full = auth(signed("viewer-full", org_id=org, org_role="viewer", permissions=["report.view", "transaction.view_shadow"]))
    r = await client.get(f"{API}/holdings", headers=plain)
    assert r.status_code == 200 and r.json() == []
    # the token may see full amounts, but the owner has not allowed it yet
    assert (await client.get(f"{API}/holdings", headers=full)).json() == []
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from tests.integration.helpers import TEST_DB_URL

    eng = create_async_engine(TEST_DB_URL)
    async with eng.begin() as conn:
        await conn.execute(text(
            "UPDATE household_member SET can_view_shadow = true WHERE user_id = "
            "(SELECT id FROM app_user WHERE auth_subject = 'viewer-full')"
        ))
        await conn.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'viewer' FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = 'viewer-full'"
        ), {"p": b["project"]})
    await eng.dispose()
    r = await client.get(f"{API}/holdings", headers=full)
    assert [h["name"] for h in r.json()] == ["Gold"]
    assert (await client.get(f"{API}/portfolio/history", headers=full)).status_code == 200
    # still read-only
    r = await client.post(f"{API}/holdings", json={"project_id": b["project"], "currency": "USD", "name": "X", "kind": "gold"}, headers=full)
    assert r.status_code == 403
