"""C3: vault secrets need vault.read to list and vault.manage to create."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

SECRET = {"name": "Bank login", "kind": "credential", "value": "hunter2"}


async def test_vault_access_by_role(env):
    client, _, _ = env
    org = uuid.uuid4()
    owner = auth(dev("vowner", org, "owner"))
    r = await client.post(f"{API}/vaults", json=SECRET, headers=owner)
    assert r.status_code == 201, r.text

    r = await client.get(f"{API}/vaults", headers=owner)
    assert r.status_code == 200 and [v["value"] for v in r.json()] == ["••••••••"]  # lists never carry the secret
    assert "hunter2" not in r.text
    r = await client.get(f"{API}/vaults", headers=auth(dev("vadmin", org, "admin")))
    assert r.status_code == 200, r.text

    for role in ("editor", "viewer"):
        h = auth(dev(f"v{role}", org, role))
        r = await client.get(f"{API}/vaults", headers=h)
        assert r.status_code == 403, (role, r.text)
        assert "hunter2" not in r.text

    r = await client.post(f"{API}/vaults", json=SECRET, headers=auth(dev("veditor", org, "editor")))
    assert r.status_code == 403, r.text


async def _raw_value(sys_sessions, name):
    from sqlalchemy import text

    async with sys_sessions() as s:
        return (await s.execute(text("select value from vault where name = :n"), {"n": name})).scalar_one()


async def test_secrets_are_encrypted_masked_and_each_reveal_is_logged(env):
    client, sys_sessions, _ = env
    org = uuid.uuid4()
    owner = auth(dev("vowner", org, "owner"))
    created = await client.post(f"{API}/vaults", json=SECRET, headers=owner)
    assert created.status_code == 201 and created.json()["value"] == "••••••••"
    stored = await _raw_value(sys_sessions, "Bank login")
    assert stored.startswith("enc1:") and "hunter2" not in stored
    vid = created.json()["id"]
    r = await client.post(f"{API}/vaults/{vid}/reveal", headers=owner)
    assert r.status_code == 200 and r.json()["value"] == "hunter2"
    await client.post(f"{API}/vaults/{vid}/reveal", headers=owner)
    from sqlalchemy import text

    async with sys_sessions() as s:
        actions = (await s.execute(text("select action, details->>'name' from audit_log where action like 'vault.%' order by created_at"))).all()
    assert [a for a, _ in actions].count("vault.reveal") == 2 and "hunter2" not in str(actions)
    # only vault.read may reveal
    for role in ("editor", "viewer"):
        assert (await client.post(f"{API}/vaults/{vid}/reveal", headers=auth(dev(f"v{role}", org, role)))).status_code == 403


async def test_changing_and_removing_an_entry(env):
    client, sys_sessions, _ = env
    org = uuid.uuid4()
    owner = auth(dev("vowner", org, "owner"))
    vid = (await client.post(f"{API}/vaults", json=SECRET, headers=owner)).json()["id"]
    changed = await client.patch(f"{API}/vaults/{vid}", json={"value": "new-pass", "name": "Bank"}, headers=owner)
    assert changed.status_code == 200 and changed.json()["name"] == "Bank" and changed.json()["value"] == "••••••••"
    assert (await client.post(f"{API}/vaults/{vid}/reveal", headers=owner)).json()["value"] == "new-pass"
    assert (await client.delete(f"{API}/vaults/{vid}", headers=owner)).status_code == 204
    assert (await client.post(f"{API}/vaults/{vid}/reveal", headers=owner)).status_code == 404


async def test_a_secret_saved_before_encryption_is_sealed_when_first_revealed(env):
    client, sys_sessions, _ = env
    org = uuid.uuid4()
    owner = auth(dev("vowner", org, "owner"))
    vid = (await client.post(f"{API}/vaults", json=SECRET, headers=owner)).json()["id"]
    from sqlalchemy import text

    async with sys_sessions() as s:
        async with s.begin():
            await s.execute(text("update vault set value = 'legacy-plain' where id = :i"), {"i": vid})
    assert (await client.post(f"{API}/vaults/{vid}/reveal", headers=owner)).json()["value"] == "legacy-plain"
    stored = await _raw_value(sys_sessions, "Bank login")
    assert stored.startswith("enc1:") and "legacy-plain" not in stored
    assert (await client.post(f"{API}/vaults/{vid}/reveal", headers=owner)).json()["value"] == "legacy-plain"
