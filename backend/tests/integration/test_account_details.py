"""Bank and card details on accounts: kept masked, validated, and editable."""

from tests.integration.helpers import API, accounts_by_code, make_org


async def _parent(client, own):
    return (await accounts_by_code(client, own))["1120"]["id"]


async def test_bank_and_card_details_round_trip(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    parent = await _parent(client, own)
    body = {
        "name": "HDFC Savings", "parent_account_id": parent, "currency": "INR",
        "details": {"kind": "bank", "bank_name": "HDFC Bank", "masked_number": "XXXX1234", "ifsc": "hdfc0001234"},
    }
    r = await client.post(f"{API}/accounts", json=body, headers=own)
    assert r.status_code == 201, r.text
    shown = {k: v for k, v in r.json()["details"].items() if v is not None}
    assert shown == {"kind": "bank", "bank_name": "HDFC Bank", "masked_number": "XXXX1234", "ifsc": "HDFC0001234"}
    card = (await client.post(f"{API}/accounts", json={"name": "Visa", "type": "liability", "parent_account_id": (await accounts_by_code(client, own))["2100"]["id"],
        "details": {"kind": "card", "statement_day": 5, "due_day": 25, "credit_limit": "150000", "min_due_percent": "5"}}, headers=own)).json()
    assert card["details"]["due_day"] == 25 and float(card["details"]["credit_limit"]) == 150000
    listed = {a["name"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert listed["Visa"]["details"]["statement_day"] == 5


async def test_full_account_numbers_and_bad_codes_are_refused(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    parent = await _parent(client, own)
    for details in ({"masked_number": "1234567890123456"}, {"ifsc": "NOTANIFSC"}, {"due_day": 32}, {"surprise": 1}):
        r = await client.post(f"{API}/accounts", json={"name": "X", "parent_account_id": parent, "details": details}, headers=own)
        assert r.status_code == 422, (details, r.text)
    assert "last 4 digits" in (await client.post(f"{API}/accounts", json={"name": "X", "parent_account_id": parent, "details": {"masked_number": "1234567890"}}, headers=own)).text


async def test_details_can_be_changed_and_cleared(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    parent = await _parent(client, own)
    acc = (await client.post(f"{API}/accounts", json={"name": "Axis", "parent_account_id": parent}, headers=own)).json()
    assert acc["details"] is None
    r = await client.patch(f"{API}/accounts/{acc['id']}", json={"details": {"kind": "bank", "bank_name": "Axis"}}, headers=own)
    assert r.status_code == 200 and r.json()["details"]["bank_name"] == "Axis"
    cleared = await client.patch(f"{API}/accounts/{acc['id']}", json={"details": None}, headers=own)
    assert cleared.status_code == 200 and cleared.json()["details"] is None
