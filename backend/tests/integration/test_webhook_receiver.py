"""authYantra lifecycle webhooks: ``POST /webhooks/authyantra`` (HMAC over ``f"{ts}." + body``).

Requests are signed exactly like authYantra's ``WebhookService._deliver_app``: the body is
``{"event", "timestamp", "data"}`` JSON, the signature is HMAC-SHA256 with the shared secret over
``f"{ts}.".encode() + body``. The app runs as ``ww_app`` with RLS (see ``conftest.py``); assertions
read through the superuser engine.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from app.core.config import settings
from app.models.household import Household, HouseholdMember
from app.models.token_revocation import TokenRevocation
from app.models.user import AppUser
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

SECRET = "whsec-test-secret"
URL = "/webhooks/authyantra"


@pytest.fixture
async def wenv(env, monkeypatch):
    client, sysdb, _ = env
    monkeypatch.setattr(settings, "authyantra_webhook_secret", SECRET)
    return client, sysdb


def _signed_delivery(event: str, data: dict, *, ts: int | None = None, secret: str = SECRET):
    body = json.dumps(
        {"event": event, "timestamp": datetime.now(UTC).isoformat(), "data": data}
    ).encode()
    ts_s = str(int(time.time()) if ts is None else ts)
    sig = hmac.new(secret.encode(), f"{ts_s}.".encode() + body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-AuthYantra-Event": event,
        "X-AuthYantra-Timestamp": ts_s,
        "X-AuthYantra-Signature-256": f"sha256={sig}",
    }
    return body, headers


async def _send(client, body: bytes, headers: dict):
    return await client.post(URL, content=body, headers=headers)


async def _fire(client, event: str, data: dict):
    body, headers = _signed_delivery(event, data)
    return await _send(client, body, headers)


async def _get(client, token, **headers):
    return await client.get(f"{API}/projects", headers=auth(token, **headers))


async def _member(sysdb, org, sub) -> HouseholdMember | None:
    async with sysdb() as s:
        return (
            await s.execute(
                select(HouseholdMember)
                .join(Household, Household.id == HouseholdMember.household_id)
                .join(AppUser, AppUser.id == HouseholdMember.user_id)
                .where(Household.auth_org_id == org, AppUser.auth_subject == sub)
            )
        ).scalar_one_or_none()


async def _revocation(sysdb, sub, org) -> datetime | None:
    async with sysdb() as s:
        return (
            await s.execute(
                select(TokenRevocation.not_before).where(
                    TokenRevocation.sub == sub, TokenRevocation.org_id == org
                )
            )
        ).scalar_one_or_none()


async def _revocation_count(sysdb) -> int:
    async with sysdb() as s:
        return (await s.execute(select(func.count()).select_from(TokenRevocation))).scalar_one()


async def _household(sysdb, org) -> Household:
    async with sysdb() as s:
        return (await s.execute(select(Household).where(Household.auth_org_id == org))).scalar_one()


async def _org_with_editor(client, owner: str, editor: str):
    """An org whose owner signed in (household created) plus an editor holding an old token."""
    org = uuid.uuid4()
    assert (await _get(client, dev(owner, org, "owner"))).status_code == 200
    tok = signed(
        editor,
        org_id=org,
        org_role="editor",
        permissions=["report.view"],
        iat=int(time.time()) - 60,
    )
    assert (await _get(client, tok)).status_code == 200
    return org, tok


# --- signature / replay verification -----------------------------------------------------------


async def test_member_removed_deletes_member_and_revokes_token(wenv):
    client, sysdb = wenv
    org, tok = await _org_with_editor(client, "own-a", "ed-a")
    assert await _member(sysdb, org, "ed-a") is not None

    r = await _fire(client, "member.removed", {"org_id": str(org), "user_id": "ed-a"})
    assert r.status_code == 204, r.text
    assert await _member(sysdb, org, "ed-a") is None
    assert await _revocation(sysdb, "ed-a", org) is not None
    # the still-valid access token is refused now, and does not recreate the membership
    r = await _get(client, tok)
    assert r.status_code == 401 and r.json()["detail"] == "token revoked"
    assert await _member(sysdb, org, "ed-a") is None
    # the owner is untouched
    assert await _member(sysdb, org, "own-a") is not None


async def test_member_removed_for_unseen_user_still_writes_revocation(wenv):
    client, sysdb = wenv
    org = uuid.uuid4()
    r = await _fire(client, "member.removed", {"org_id": str(org), "user_id": "never-seen"})
    assert r.status_code == 204
    assert await _revocation(sysdb, "never-seen", org) is not None


async def test_tampered_body_is_401_and_changes_nothing(wenv):
    client, sysdb = wenv
    org, _ = await _org_with_editor(client, "own-b", "ed-b")
    body, headers = _signed_delivery("member.removed", {"org_id": str(org), "user_id": "ed-b"})
    tampered = body.replace(b'"ed-b"', b'"own-b"')
    assert tampered != body
    r = await _send(client, tampered, headers)
    assert r.status_code == 401
    assert await _member(sysdb, org, "ed-b") is not None
    assert await _member(sysdb, org, "own-b") is not None
    assert await _revocation_count(sysdb) == 0


async def test_stale_timestamp_is_401(wenv):
    client, sysdb = wenv
    org, _ = await _org_with_editor(client, "own-c", "ed-c")
    body, headers = _signed_delivery(
        "member.removed", {"org_id": str(org), "user_id": "ed-c"}, ts=int(time.time()) - 400
    )
    r = await _send(client, body, headers)
    assert r.status_code == 401
    assert await _member(sysdb, org, "ed-c") is not None
    assert await _revocation_count(sysdb) == 0


async def test_timestamp_header_changed_after_signing_is_401(wenv):
    client, sysdb = wenv
    org, _ = await _org_with_editor(client, "own-d", "ed-d")
    body, headers = _signed_delivery("member.removed", {"org_id": str(org), "user_id": "ed-d"})
    headers["X-AuthYantra-Timestamp"] = str(int(headers["X-AuthYantra-Timestamp"]) + 1)
    r = await _send(client, body, headers)
    assert r.status_code == 401
    assert await _member(sysdb, org, "ed-d") is not None
    assert await _revocation_count(sysdb) == 0


async def test_wrong_secret_bad_prefix_and_missing_headers_are_401(wenv):
    client, sysdb = wenv
    data = {"org_id": str(uuid.uuid4()), "user_id": "x"}
    body, headers = _signed_delivery("member.removed", data, secret="other-secret")
    assert (await _send(client, body, headers)).status_code == 401

    body, headers = _signed_delivery("member.removed", data)
    bad = dict(headers)
    bad["X-AuthYantra-Signature-256"] = bad["X-AuthYantra-Signature-256"].removeprefix("sha256=")
    assert (await _send(client, body, bad)).status_code == 401
    for missing in ("X-AuthYantra-Timestamp", "X-AuthYantra-Signature-256"):
        h = {k: v for k, v in headers.items() if k != missing}
        assert (await _send(client, body, h)).status_code == 401, missing
    h = dict(headers, **{"X-AuthYantra-Timestamp": "not-a-number"})
    assert (await _send(client, body, h)).status_code == 401
    assert await _revocation_count(sysdb) == 0


async def test_missing_secret_config_is_503(wenv, monkeypatch):
    client, sysdb = wenv
    org, _ = await _org_with_editor(client, "own-e", "ed-e")
    body, headers = _signed_delivery("member.removed", {"org_id": str(org), "user_id": "ed-e"})
    monkeypatch.setattr(settings, "authyantra_webhook_secret", "")
    r = await _send(client, body, headers)
    assert r.status_code == 503
    assert await _member(sysdb, org, "ed-e") is not None
    assert await _revocation_count(sysdb) == 0


async def test_malformed_json_with_valid_signature_is_400(wenv):
    client, _ = wenv
    body = b"{not json"
    ts = str(int(time.time()))
    sig = hmac.new(SECRET.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    r = await _send(
        client,
        body,
        {
            "X-AuthYantra-Event": "member.removed",
            "X-AuthYantra-Timestamp": ts,
            "X-AuthYantra-Signature-256": f"sha256={sig}",
        },
    )
    assert r.status_code == 400


async def test_unknown_event_is_204_noop(wenv):
    client, sysdb = wenv
    org, _ = await _org_with_editor(client, "own-f", "ed-f")
    r = await _fire(client, "user.registered", {"org_id": str(org), "user_id": "ed-f"})
    assert r.status_code == 204
    assert await _member(sysdb, org, "ed-f") is not None
    assert await _revocation_count(sysdb) == 0


# --- effects ------------------------------------------------------------------------------------


async def test_duplicate_delivery_is_idempotent_and_not_before_only_moves_forward(wenv):
    client, sysdb = wenv
    org, tok = await _org_with_editor(client, "own-g", "ed-g")
    body, headers = _signed_delivery("member.removed", {"org_id": str(org), "user_id": "ed-g"})
    assert (await _send(client, body, headers)).status_code == 204
    first = await _revocation(sysdb, "ed-g", org)
    assert (await _send(client, body, headers)).status_code == 204
    assert await _member(sysdb, org, "ed-g") is None
    assert await _revocation_count(sysdb) == 1
    assert await _revocation(sysdb, "ed-g", org) >= first

    # a later marker is never moved backwards by a (re)delivery
    future = datetime.now(UTC) + timedelta(hours=1)
    async with sysdb() as s, s.begin():
        await s.execute(
            text("UPDATE token_revocation SET not_before = :nb WHERE sub = :s"),
            {"nb": future, "s": "ed-g"},
        )
    data = {"org_id": str(org), "user_id": "ed-g"}
    assert (await _fire(client, "member.removed", data)).status_code == 204
    assert await _revocation(sysdb, "ed-g", org) == future
    assert (await _get(client, tok)).status_code == 401


async def test_user_blocked_affects_all_households(wenv):
    client, sysdb = wenv
    org_a, tok_a = await _org_with_editor(client, "own-h1", "multi")
    org_b, tok_b = await _org_with_editor(client, "own-h2", "multi")
    org_c, _ = await _org_with_editor(client, "own-h3", "bystander")

    r = await _fire(client, "user.blocked", {"user_id": "multi"})
    assert r.status_code == 204, r.text
    for org, tok in ((org_a, tok_a), (org_b, tok_b)):
        assert await _member(sysdb, org, "multi") is None
        assert await _revocation(sysdb, "multi", org) is not None
        assert (await _get(client, tok)).status_code == 401
    assert await _member(sysdb, org_a, "own-h1") is not None
    assert await _member(sysdb, org_c, "bystander") is not None
    assert await _revocation_count(sysdb) == 2

    # re-delivery (e.g. once per linked org) is a no-op
    assert (await _fire(client, "user.blocked", {"user_id": "multi"})).status_code == 204
    assert await _revocation_count(sysdb) == 2


async def test_user_deleted_removes_memberships(wenv):
    client, sysdb = wenv
    org, tok = await _org_with_editor(client, "own-i", "gone")
    assert (await _fire(client, "user.deleted", {"user_id": "gone"})).status_code == 204
    assert await _member(sysdb, org, "gone") is None
    assert (await _get(client, tok)).status_code == 401
    # unknown user: nothing to do
    assert (await _fire(client, "user.deleted", {"user_id": "nobody"})).status_code == 204
    assert await _revocation_count(sysdb) == 1


async def test_org_deleted_marks_household_inactive(wenv):
    client, sysdb = wenv
    org, old_tok = await _org_with_editor(client, "own-j", "ed-j")
    assert (await _household(sysdb, org)).is_active is True

    r = await _fire(client, "org.deleted", {"org_id": str(org)})
    assert r.status_code == 204, r.text
    assert (await _household(sysdb, org)).is_active is False
    assert await _revocation(sysdb, "own-j", org) is not None
    assert await _revocation(sysdb, "ed-j", org) is not None
    # live (pre-deletion) tokens are revoked
    assert (await _get(client, old_tok)).status_code == 401
    # any member's next request with a fresh token is refused as inactive
    for tok in (
        dev("own-j", org, "owner"),
        signed("ed-j", org_id=org, org_role="editor", permissions=["report.view"]),
    ):
        r = await _get(client, tok)
        assert r.status_code == 403, r.text
        assert r.json()["detail"] == "organization is inactive"
    # idempotent
    assert (await _fire(client, "org.deleted", {"org_id": str(org)})).status_code == 204
    assert (await _household(sysdb, org)).is_active is False


async def test_product_admin_may_act_as_inactive_org(wenv):
    client, _ = wenv
    org, _ = await _org_with_editor(client, "own-k", "ed-k")
    assert (await _fire(client, "org.deleted", {"org_id": str(org)})).status_code == 204
    admin = signed("padmin-k", org_id=uuid.uuid4(), product_admin=True)
    r = await _get(client, admin, **{"X-Act-As-Org": str(org)})
    assert r.status_code == 200, r.text


async def test_role_changed_forces_fresh_token(wenv):
    client, sysdb = wenv
    org, old_tok = await _org_with_editor(client, "own-l", "ed-l")
    data = {"org_id": str(org), "user_id": "ed-l", "role": "viewer"}
    r = await _fire(client, "member.role_changed", data)
    assert r.status_code == 204, r.text
    assert await _member(sysdb, org, "ed-l") is not None  # membership kept
    nb = await _revocation(sysdb, "ed-l", org)
    assert nb is not None
    assert (await _get(client, old_tok)).status_code == 401
    fresh = signed(
        "ed-l",
        org_id=org,
        org_role="viewer",
        permissions=["report.view"],
        iat=int(nb.timestamp()) + 1,
    )
    assert (await _get(client, fresh)).status_code == 200
    assert (await _member(sysdb, org, "ed-l")).org_role == "viewer"
