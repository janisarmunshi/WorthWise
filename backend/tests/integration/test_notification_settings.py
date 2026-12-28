"""Profile: a person's WhatsApp number, their agreement to WhatsApp notifications, and to-do alert switches."""
from __future__ import annotations

import uuid

from tests.integration.helpers import API, auth, make_org, signed

URL = f"{API}/me/notifications"


async def test_defaults(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.get(URL, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"whatsapp_number": None, "whatsapp_opt_in": False, "todo_alert_email": True,
                        "todo_alert_whatsapp": True, "subscription_alert_email": True,
                        "subscription_alert_whatsapp": True, "whatsapp_available": False}


async def test_number_is_checked_and_normalised(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.put(URL, headers=h, json={"whatsapp_number": "+91 98765 43210"})
    assert r.status_code == 200, r.text
    assert r.json()["whatsapp_number"] == "+919876543210"
    assert (await client.put(URL, headers=h, json={"whatsapp_number": "12345"})).status_code == 422


async def test_opt_in_needs_a_number(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.put(URL, headers=h, json={"whatsapp_opt_in": True})
    assert r.status_code == 422 and "add a WhatsApp number first" in r.text


async def test_new_number_needs_opt_in_again(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.put(URL, headers=h, json={"whatsapp_number": "+919800000001", "whatsapp_opt_in": True})
    assert r.json()["whatsapp_opt_in"] is True
    r = await client.put(URL, headers=h, json={"whatsapp_number": "+919800000009"})
    assert r.json()["whatsapp_opt_in"] is False
    r = await client.put(URL, headers=h, json={"whatsapp_number": "+919800000009", "whatsapp_opt_in": True})
    r = await client.put(URL, headers=h, json={"whatsapp_number": "+919800000009"})  # the same number keeps it
    assert r.json()["whatsapp_opt_in"] is True


async def test_removing_the_number_stops_whatsapp(env):
    client, _, _ = env
    h, _org = await make_org(client)
    await client.put(URL, headers=h, json={"whatsapp_number": "+919800000001", "whatsapp_opt_in": True})
    r = await client.put(URL, headers=h, json={"whatsapp_number": ""})
    assert r.json()["whatsapp_number"] is None and r.json()["whatsapp_opt_in"] is False


async def test_switches_save(env):
    client, _, _ = env
    h, _org = await make_org(client)
    await client.put(URL, headers=h, json={"todo_alert_email": False, "todo_alert_whatsapp": False})
    got = (await client.get(URL, headers=h)).json()
    assert got["todo_alert_email"] is False and got["todo_alert_whatsapp"] is False


async def test_support_cannot_change_them(env):
    client, _, _ = env
    _h, org = await make_org(client)
    support = auth(signed(f"sup-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), product_admin=True),
                   **{"X-Act-As-Org": str(org)})
    r = await client.put(URL, headers=support, json={"todo_alert_email": False})
    assert r.status_code == 403 and "Support access is read-only" in r.text


async def test_subscription_alert_switches_saved(env):
    client, _, _ = env
    h, _org = await make_org(client)
    r = await client.put(URL, json={"subscription_alert_email": False}, headers=h)
    assert r.status_code == 200, r.text
    got = (await client.get(URL, headers=h)).json()
    assert (got["subscription_alert_email"], got["subscription_alert_whatsapp"], got["todo_alert_email"]) == (False, True, True)
