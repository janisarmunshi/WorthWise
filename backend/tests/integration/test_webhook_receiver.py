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
import math
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from app.core.config import settings
from app.models.household import Household, HouseholdMember
from app.models.token_revocation import ORG_WIDE_SUB, USER_WIDE_ORG, TokenRevocation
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
    assert await _revocation(sysdb, "multi", USER_WIDE_ORG) is not None
    assert await _member(sysdb, org_a, "own-h1") is not None
    assert await _member(sysdb, org_c, "bystander") is not None
    assert await _revocation_count(sysdb) == 3  # two per-org rows + the user-wide marker

    # re-delivery (e.g. once per linked org) is a no-op
    assert (await _fire(client, "user.blocked", {"user_id": "multi"})).status_code == 204
    assert await _revocation_count(sysdb) == 3


async def test_user_deleted_removes_memberships(wenv):
    client, sysdb = wenv
    org, tok = await _org_with_editor(client, "own-i", "gone")
    assert (await _fire(client, "user.deleted", {"user_id": "gone"})).status_code == 204
    assert await _member(sysdb, org, "gone") is None
    assert (await _get(client, tok)).status_code == 401
    # unknown user: only the user-wide marker is written
    assert (await _fire(client, "user.deleted", {"user_id": "nobody"})).status_code == 204
    assert await _revocation(sysdb, "nobody", USER_WIDE_ORG) is not None
    assert await _revocation_count(sysdb) == 3  # gone@org, gone@*, nobody@*


async def test_blocked_user_without_worthwise_membership_is_refused(wenv):
    """R26: no member row (or no app_user) in org X -> the user-wide marker still refuses the
    live token for X, and no membership is JIT-created."""
    client, sysdb = wenv
    # "ghost" never used CountPanda at all; "partial" is a member of org A only.
    org_x = uuid.uuid4()
    assert (await _get(client, dev("own-x", org_x, "owner"))).status_code == 200
    org_a, tok_a = await _org_with_editor(client, "own-pa", "partial")
    old = int(time.time()) - 60
    ghost_x = signed("ghost", org_id=org_x, org_role="editor", permissions=["report.view"], iat=old)
    partial_x = signed(
        "partial", org_id=org_x, org_role="editor", permissions=["report.view"], iat=old
    )

    assert (await _fire(client, "user.blocked", {"user_id": "ghost"})).status_code == 204
    assert (await _fire(client, "user.blocked", {"user_id": "partial"})).status_code == 204

    for tok in (ghost_x, partial_x, tok_a):
        r = await _get(client, tok)
        assert r.status_code == 401 and r.json()["detail"] == "token revoked"
    assert await _member(sysdb, org_x, "ghost") is None
    assert await _member(sysdb, org_x, "partial") is None
    assert await _member(sysdb, org_a, "partial") is None
    async with sysdb() as s:
        assert (
            await s.execute(select(AppUser.id).where(AppUser.auth_subject == "ghost"))
        ).scalar_one_or_none() is None
    # unblocked later: a token minted after the marker works again in any org
    nb = await _revocation(sysdb, "partial", USER_WIDE_ORG)
    fresh = signed(
        "partial",
        org_id=org_x,
        org_role="editor",
        permissions=["report.view"],
        iat=int(nb.timestamp()),
    )
    assert (await _get(client, fresh)).status_code == 200


async def test_org_deleted_marks_household_inactive(wenv):
    client, sysdb = wenv
    org, old_tok = await _org_with_editor(client, "own-j", "ed-j")
    assert (await _household(sysdb, org)).is_active is True

    r = await _fire(client, "org.deleted", {"org_id": str(org)})
    assert r.status_code == 204, r.text
    assert (await _household(sysdb, org)).is_active is False
    assert await _revocation(sysdb, "own-j", org) is not None
    assert await _revocation(sysdb, "ed-j", org) is not None
    nb = await _revocation(sysdb, ORG_WIDE_SUB, org)
    assert nb is not None
    # live (pre-deletion) tokens are revoked
    assert (await _get(client, old_tok)).status_code == 401
    # any member's next request with a fresh token is refused as inactive
    fresh_iat = int(nb.timestamp())
    for tok in (
        signed("own-j", org_id=org, org_role="owner", permissions=["report.view"], iat=fresh_iat),
        signed("ed-j", org_id=org, org_role="editor", permissions=["report.view"], iat=fresh_iat),
    ):
        r = await _get(client, tok)
        assert r.status_code == 403, r.text
        assert r.json()["detail"] == "organization is inactive"
    # idempotent
    assert (await _fire(client, "org.deleted", {"org_id": str(org)})).status_code == 204
    assert (await _household(sysdb, org)).is_active is False


async def test_org_deleted_without_household_refuses_owner_token(wenv):
    """R26: the org-wide marker is written even when no household exists, so the owner's live
    token cannot create one afterwards."""
    client, sysdb = wenv
    org = uuid.uuid4()
    owner = signed(
        "own-nh",
        org_id=org,
        org_role="owner",
        permissions=["report.view"],
        iat=int(time.time()) - 60,
    )
    assert (await _fire(client, "org.deleted", {"org_id": str(org)})).status_code == 204
    assert await _revocation(sysdb, ORG_WIDE_SUB, org) is not None
    r = await _get(client, owner)
    assert r.status_code == 401 and r.json()["detail"] == "token revoked"
    async with sysdb() as s:
        assert (
            await s.execute(select(Household.id).where(Household.auth_org_id == org))
        ).scalar_one_or_none() is None


async def test_org_wide_marker_does_not_leak_to_other_orgs(wenv):
    client, _ = wenv
    org_dead, _ = await _org_with_editor(client, "own-m1", "ed-m")
    org_live, tok_live = await _org_with_editor(client, "own-m2", "ed-m")
    assert (await _fire(client, "org.deleted", {"org_id": str(org_dead)})).status_code == 204
    assert (await _get(client, tok_live)).status_code == 200


async def test_product_admin_may_act_as_inactive_org(wenv):
    client, _ = wenv
    org, _ = await _org_with_editor(client, "own-k", "ed-k")
    admin = signed("padmin-k", org_id=uuid.uuid4(), product_admin=True, iat=int(time.time()) - 60)
    assert (await _fire(client, "org.deleted", {"org_id": str(org)})).status_code == 204
    # the target org's org-wide marker does not apply to an acting-as admin (support access)
    r = await _get(client, admin, **{"X-Act-As-Org": str(org)})
    assert r.status_code == 200, r.text


async def test_acting_as_admin_whose_home_org_was_deleted_is_refused(wenv):
    client, _ = wenv
    home = uuid.uuid4()
    target, _ = await _org_with_editor(client, "own-n", "ed-n")
    admin = signed("padmin-n", org_id=home, product_admin=True, iat=int(time.time()) - 60)
    assert (await _get(client, admin, **{"X-Act-As-Org": str(target)})).status_code == 200
    assert (await _fire(client, "org.deleted", {"org_id": str(home)})).status_code == 204
    r = await _get(client, admin, **{"X-Act-As-Org": str(target)})
    assert r.status_code == 401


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
        iat=int(nb.timestamp()),
    )
    assert (await _get(client, fresh)).status_code == 200
    assert (await _member(sysdb, org, "ed-l")).org_role == "viewer"


async def test_same_second_token_is_refused_next_second_token_passes(wenv):
    """R25: ``not_before`` is the ceiling of the event time, so a token minted earlier in the
    same second (``iat == floor(event time)``) is refused and ``iat == not_before`` passes."""
    client, sysdb = wenv
    org, _ = await _org_with_editor(client, "own-s", "ed-s")
    before = time.time()
    data = {"org_id": str(org), "user_id": "ed-s", "role": "editor"}
    assert (await _fire(client, "member.role_changed", data)).status_code == 204
    after = time.time()
    nb = await _revocation(sysdb, "ed-s", org)
    assert nb.microsecond == 0  # whole second
    assert math.ceil(before) <= nb.timestamp() <= math.ceil(after)

    def tok(iat):
        return signed("ed-s", org_id=org, org_role="editor", permissions=["report.view"], iat=iat)

    floor_iat = int(nb.timestamp()) - 1  # floor(event time): minted earlier in that second
    r = await _get(client, tok(floor_iat))
    assert r.status_code == 401 and r.json()["detail"] == "token revoked"
    assert (await _get(client, tok(int(nb.timestamp())))).status_code == 200


async def test_missing_event_in_signed_body_is_400(wenv):
    client, sysdb = wenv
    org = uuid.uuid4()
    body = json.dumps({"data": {"org_id": str(org), "user_id": "x"}}).encode()
    ts = str(int(time.time()))
    sig = hmac.new(SECRET.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    headers = {
        "X-AuthYantra-Event": "member.removed",  # unsigned header alone is never trusted
        "X-AuthYantra-Timestamp": ts,
        "X-AuthYantra-Signature-256": f"sha256={sig}",
    }
    r = await _send(client, body, headers)
    assert r.status_code == 400
    assert await _revocation_count(sysdb) == 0


async def test_event_header_disagreeing_with_body_is_400(wenv):
    client, sysdb = wenv
    data = {"org_id": str(uuid.uuid4()), "user_id": "x", "role": "viewer"}
    body, headers = _signed_delivery("member.role_changed", data)
    headers["X-AuthYantra-Event"] = "member.removed"
    assert (await _send(client, body, headers)).status_code == 400
    assert await _revocation_count(sysdb) == 0


# --- announcements (notification centre) ---------------------------------------------------------

def _ann(**over) -> dict:
    now = datetime.now(UTC)
    data = {
        "id": str(uuid.uuid4()), "kind": "service", "title": "Planned maintenance",
        "body": "CountPanda will be down 22:00-23:00 IST.", "link_url": None, "link_label": None,
        "show_from": now.isoformat(), "show_until": (now + timedelta(days=1)).isoformat(),
        "published_at": now.isoformat(),
    }
    data.update(over)
    return data


async def _announcements(sysdb):
    from app.models.announcement import Announcement

    async with sysdb() as s:
        return (await s.execute(select(Announcement))).scalars().all()


async def test_published_stored_and_acknowledged(wenv):
    client, sysdb = wenv
    data = _ann(link_url="https://countpanda.com/loans/", link_label="See loans")
    r = await _fire(client, "announcement.published", data)
    assert r.status_code == 200
    assert r.json() == {"accepted": data["id"]}
    (row,) = await _announcements(sysdb)
    assert str(row.id) == data["id"] and row.kind == "service" and row.title == "Planned maintenance"
    assert row.link_url == "https://countpanda.com/loans/" and row.link_label == "See loans"
    assert row.withdrawn_at is None


async def test_published_twice_one_row(wenv):
    client, sysdb = wenv
    data = _ann()
    assert (await _fire(client, "announcement.published", data)).status_code == 200
    assert (await _fire(client, "announcement.published", data)).status_code == 200
    assert len(await _announcements(sysdb)) == 1


async def test_withdrawn_before_published_stays_withdrawn(wenv):
    client, sysdb = wenv
    data = _ann()
    r = await _fire(client, "announcement.withdrawn", {"id": data["id"], "withdrawn_at": datetime.now(UTC).isoformat()})
    assert r.status_code == 200 and r.json() == {"accepted": data["id"]}
    assert (await _fire(client, "announcement.published", data)).status_code == 200
    (row,) = await _announcements(sysdb)
    assert row.withdrawn_at is not None


async def test_withdrawn_after_published(wenv):
    client, sysdb = wenv
    data = _ann()
    await _fire(client, "announcement.published", data)
    await _fire(client, "announcement.withdrawn", {"id": data["id"], "withdrawn_at": datetime.now(UTC).isoformat()})
    (row,) = await _announcements(sysdb)
    assert row.withdrawn_at is not None and row.title == "Planned maintenance"


async def test_withdrawn_unknown_creates_placeholder(wenv):
    client, sysdb = wenv
    ident = str(uuid.uuid4())
    await _fire(client, "announcement.withdrawn", {"id": ident, "withdrawn_at": datetime.now(UTC).isoformat()})
    (row,) = await _announcements(sysdb)
    assert str(row.id) == ident and row.withdrawn_at is not None and row.title is None


@pytest.mark.parametrize("url", [
    "http://countpanda.com/x",
    "https://countpanda.com.evil.io/",
    "https://evil.io/?countpanda.com",
    "https://www.countpanda.com/",
    "https://user@countpanda.com/",
    "https://countpanda.com:8443/",
])
async def test_link_host_must_match_exactly(wenv, url):
    client, sysdb = wenv
    r = await _fire(client, "announcement.published", _ann(link_url=url, link_label="Open"))
    assert r.status_code == 400
    assert await _announcements(sysdb) == []


@pytest.mark.parametrize("over", [
    {"title": "x" * 81},
    {"title": ""},
    {"body": "x" * 501},
    {"link_url": "https://countpanda.com/", "link_label": None},
    {"link_label": "x" * 31, "link_url": "https://countpanda.com/"},
    {"kind": "news"},
    {"show_until": "2020-01-01T00:00:00+00:00"},
    {"id": "not-a-uuid"},
    {"show_from": "yesterday"},
])
async def test_announcement_limits(wenv, over):
    client, sysdb = wenv
    r = await _fire(client, "announcement.published", _ann(**over))
    assert r.status_code == 400
    assert await _announcements(sysdb) == []


async def test_announcement_bad_signature_stores_nothing(wenv):
    client, sysdb = wenv
    body, headers = _signed_delivery("announcement.published", _ann(), secret="wrong")
    assert (await _send(client, body, headers)).status_code == 401
    assert await _announcements(sysdb) == []
