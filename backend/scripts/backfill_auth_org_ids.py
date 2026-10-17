"""One-off: write the real authYantra org ids into ``household.auth_org_id``.

Run on the VPS BEFORE the new WorthWise code serves traffic (otherwise an owner's first login
would create a duplicate household):

    python -m scripts.backfill_auth_org_ids org_map.json

``org_map.json`` is the ``{household_id: org_id}`` map printed by authYantra's
``scripts/backfill_worthwise_tenants.py``. Each household is looked up read-only on the system
session (for its owner), then updated on a normal RLS session as that owner. Re-running with
the same map is a no-op; an org id already used by a different household is refused. A failing
entry never aborts the batch; the exit code is 1 if any entry failed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionFactory, engine, set_rls_context, system_engine, system_session


def _err(detail: str) -> dict:
    return {"status": "error", "detail": detail}


async def _backfill_one(hid: str, org: str) -> dict:
    try:
        household_id, org_id = uuid.UUID(hid), uuid.UUID(org)
    except (ValueError, AttributeError, TypeError):
        return _err(f"invalid uuid (household {hid!r}, org {org!r})")

    async with system_session() as sysdb:
        row = (await sysdb.execute(
            text("SELECT owner_user_id, auth_org_id FROM household WHERE id = :i"),
            {"i": household_id},
        )).first()
        if row is None:
            return _err("household not found")
        owner_user_id, current_org = row
        if current_org == org_id:
            return {"status": "unchanged", "detail": "already set"}
        clash = (await sysdb.execute(
            text("SELECT id FROM household WHERE auth_org_id = :o AND id <> :i"),
            {"o": org_id, "i": household_id},
        )).scalar()
    if clash is not None:
        return _err(f"org id already used by household {clash}")

    try:
        async with SessionFactory() as session:
            async with session.begin():
                await set_rls_context(session, household_id=None, user_id=str(owner_user_id))
                res = await session.execute(
                    text("UPDATE household SET auth_org_id = :o WHERE id = :i"),
                    {"o": org_id, "i": household_id},
                )
                if res.rowcount != 1:
                    raise LookupError("update matched no row (RLS or concurrent delete)")
    except IntegrityError:
        return _err("org id already used by another household")
    except LookupError as exc:
        return _err(str(exc))
    return {"status": "updated", "detail": str(org_id)}


async def backfill_auth_org_ids(map: dict[str, str]) -> dict:  # noqa: A002 - name fixed by spec
    """Apply ``{household_id: org_id}``; return ``{household_id: {status, detail}}``.

    ``status`` is ``updated``, ``unchanged`` or ``error``.
    """
    results: dict[str, dict] = {}
    for hid, org in map.items():
        try:
            results[hid] = await _backfill_one(hid, org)
        except Exception as exc:  # noqa: BLE001 - report and keep going
            results[hid] = _err(f"{type(exc).__name__}: {exc}")
    return results


def validate_map(data) -> dict[str, str]:
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object {household_id: org_id}")
    return data


async def _main(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as fh:
            mapping = validate_map(json.load(fh))
    except (OSError, ValueError) as exc:  # includes json.JSONDecodeError
        print(f"[ERROR] {path}: {exc}", file=sys.stderr)
        return 1
    try:
        results = await backfill_auth_org_ids(mapping)
    finally:
        await engine.dispose()
        await system_engine.dispose()
    failed = 0
    for hid, r in results.items():
        failed += r["status"] == "error"
        print(f"[{r['status'].upper()}] {hid}: {r['detail']}", file=sys.stderr)
    print(json.dumps(results, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map_file", help="JSON file: {household_id: org_id}")
    sys.exit(asyncio.run(_main(parser.parse_args().map_file)))
