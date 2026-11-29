"""Who may change exchange rates, replacing and deleting them, and the audit trail."""

from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.currency import ExchangeRate
from tests.integration.helpers import API, EDITOR_PERMS, add_rate, auth, make_org, signed

BODY = {"base_currency": "GHS", "quote_currency": "USD", "rate": "0.1", "as_of_date": "2026-03-01"}


async def _rates(client, headers):
    return (await client.get(f"{API}/exchange-rates", headers=headers)).json()


async def test_only_owners_and_admins_change_rates(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    for role in ("editor", "viewer"):
        who = auth(signed(role, org_id=org, org_role=role, permissions=EDITOR_PERMS))
        r = await client.post(f"{API}/exchange-rates", json=BODY, headers=who)
        assert r.status_code == 403
        assert r.json()["detail"] == "only owners and admins can change exchange rates"
        rid = (await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01"))["id"]
        r = await client.delete(f"{API}/exchange-rates/{rid}", headers=who)
        assert r.status_code == 403
        assert len(await _rates(client, who)) == 1  # everyone can read
    admin = auth(signed("adm", org_id=org, org_role="admin", permissions=EDITOR_PERMS))
    assert (await client.post(f"{API}/exchange-rates", json=BODY, headers=admin)).status_code == 201


async def test_replace_delete_and_audit(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    first = await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01")
    second = await add_rate(client, own, "GHS", "USD", "0.2", "2026-03-01")
    assert first["id"] == second["id"]
    assert [r["rate"].rstrip("0") for r in await _rates(client, own)] == ["0.2"]
    r = await client.delete(f"{API}/exchange-rates/{first['id']}", headers=own)
    assert r.status_code == 204
    assert await _rates(client, own) == []
    async with sessions() as s:
        rows = (
            await s.execute(
                select(AuditLog).where(AuditLog.action.like("fx_rate.%")).order_by(AuditLog.created_at)
            )
        ).scalars().all()
    assert sorted(r.action for r in rows) == ["fx_rate.create", "fx_rate.delete", "fx_rate.update"]
    update = next(r for r in rows if r.action == "fx_rate.update")
    assert update.details["old"].rstrip("0") == "0.1"
    assert update.details["new"].rstrip("0") == "0.2"


async def test_global_rate_is_read_only(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    async with sessions() as s, s.begin():
        rate = ExchangeRate(
            household_id=None, base_currency="GHS", quote_currency="USD", rate="0.1",
            as_of_date=__import__("datetime").date(2026, 3, 1), source="feed",
        )
        s.add(rate)
    listed = await _rates(client, own)
    assert [r["is_global"] for r in listed] == [True]
    r = await client.delete(f"{API}/exchange-rates/{listed[0]['id']}", headers=own)
    assert r.status_code == 404
    mine = await add_rate(client, own, "GHS", "USD", "0.3", "2026-03-01")
    assert mine["id"] != listed[0]["id"] and mine["is_global"] is False
    assert len(await _rates(client, own)) == 2


async def test_pair_must_be_two_known_currencies(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    for patch in ({"quote_currency": "GHS"}, {"base_currency": "ZZZ"}):
        r = await client.post(f"{API}/exchange-rates", json={**BODY, **patch}, headers=own)
        assert r.status_code == 422, patch
