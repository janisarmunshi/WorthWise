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
    assert r.status_code == 200 and [v["value"] for v in r.json()] == ["hunter2"]
    r = await client.get(f"{API}/vaults", headers=auth(dev("vadmin", org, "admin")))
    assert r.status_code == 200, r.text

    for role in ("editor", "viewer"):
        h = auth(dev(f"v{role}", org, role))
        r = await client.get(f"{API}/vaults", headers=h)
        assert r.status_code == 403, (role, r.text)
        assert "hunter2" not in r.text

    r = await client.post(f"{API}/vaults", json=SECRET, headers=auth(dev("veditor", org, "editor")))
    assert r.status_code == 403, r.text
