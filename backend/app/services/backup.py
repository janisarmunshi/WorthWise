"""A full backup of one organization's books as a JSON file, and restoring it into a new, empty organization.

The backup holds every table of the books, so it is generic: rows are copied table by table in dependency
order. Restoring gives every row a new id and points every link (including ids inside JSON such as the
lines of a repeating entry) at the new rows. People are not part of a backup: rows that named who
entered something are credited to the person restoring. Vault secrets are never included; they are
encrypted with the original organization's own key.

A transaction line's hidden part is stored encrypted for its own line and organization, so the
file never carries ``hidden_enc``: it carries ``amount``, ``primary_amount`` and ``shadow_amount``
in clear, as files always have. Restore checks that they add up and seals the hidden part again
for the new organization and the new line id. Every older file restores the same way.

Reminder setups (``debtor``) come back switched off, credited to nobody: the person restoring
switches each one on again. A file from before the setups carries a loan's contacts and stops on
its ``lending`` row; restore turns them into the loan account's setup (switched off too). The
organisation's reminder levels and wording (``debt_reminder_settings``) come back as saved, checked
as the settings screen checks them.

The queue's rows a backup keeps are reminder history only: money lent (``lending_reminder``)
and reminders to people who owe you (``debt_reminder``), sent or failed, never who sent them,
the address used or the error text. Restore points them at the restored loan or setup and
rebuilds their keys, so a step that went is never sent again.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, DateTime, Enum, Numeric, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import UUID as PGUUID

import app.models  # noqa: F401  (register every table)
from app.api.deps import RequestContext
from app.db.base import Base
from app.models.enums import SplitMode
from app.models.household import Household
from app.services.hidden_amounts import open_hidden, seal, session_key

FORMAT = "worthwise-backup-2"
LINES = "transaction_line"
NOT_ADDING_UP = "a transaction line's amounts don't add up"
# in the order they can be restored (each table only links to tables above it, or to itself)
TABLES = [
    "project", "todo_folder", "todo", "account", "rule", "payee", "exchange_rate", "instrument", "budget",
    "plan_month", "plan_line", "plan_override",
    "goal", "holding", "holding_price", "loan", "reconciliation", "recurring_entry", "transaction_template",
    "transaction", "transaction_line", "holding_trade", "loan_installment", "lending", "debtor",
    "debt_reminder_settings", "lending_entry",
    "lending_reminder", "notification",
    "account_project_visibility",
]
# the queue's rows a backup keeps: money-lent and debt reminder history only (never to-do or
# subscription alerts), without who sent it, the address used or the error text (it could quote
# the address)
LENDING_KIND = "lending_reminder"
DEBT_KIND = "debt_reminder"
# each kept kind, and the table its rows' subject_id points at
HISTORY_SUBJECT = {LENDING_KIND: "lending", DEBT_KIND: "debtor"}
KEPT_STATUSES = ("sent", "failed")
# a send that was never confirmed may have gone out: it is kept as sent, so it is never sent twice after a restore
UNCONFIRMED = "sending"
# holding_document and lending_document are left out: a backup file carries no files
# so a restored entry has no receipt either: these columns are never taken from a (user-editable) file
NO_FILES = {"transaction": ("attachment_url", "attachment_name", "attachment_type")}
# never written to a backup file, never taken from one: a card's statement password is sealed with
# this organisation's own key, which a restored organisation does not have
NEVER_EXPORTED = {"account": ("statement_password_enc",)}
NEVER_RESTORED = {**NO_FILES, "account": NEVER_EXPORTED["account"]}
RESTORE_NOTES = ["Statement passwords saved on cards are not in backups; save them again on each card."]
# tables without a household_id column, reached through a parent table
PARENT = {"transaction_line": ("transaction_id", "transaction"), "account_project_visibility": ("account_id", "account")}
PEOPLE = "app_user"


def _table(name: str):
    return Base.metadata.tables[name]


def _plain(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if hasattr(v, "value") and not isinstance(v, (Decimal,)):  # enum
        return v.value
    return str(v)


async def dump(ctx: RequestContext) -> dict:
    hh = (await ctx.db.execute(select(Household).where(Household.id == ctx.household_id))).scalar_one()
    tables: dict[str, list[dict]] = {}
    ids: dict[str, set] = {}
    live_projects: set = set()
    for name in TABLES:
        t = _table(name)
        if name in PARENT:
            col, parent = PARENT[name]
            stmt = select(t).where(t.c[col].in_(ids.get(parent, set()) or {uuid.uuid4()}))
        else:
            stmt = select(t).where(t.c.household_id == ctx.household_id)
        rows = [dict(r._mapping) for r in (await ctx.db.execute(stmt))]
        if name == "project":
            live_projects = {r["id"] for r in rows if r.get("deleted_at") is None}
        elif name == "todo_folder":  # Only me folders never leave the server: the owner downloads this file
            rows = [r for r in rows if r["project_id"] is not None and r["project_id"] in live_projects]
        elif name == "todo":
            rows = [r for r in rows if r["folder_id"] in ids.get("todo_folder", set())]
        elif name == "notification":
            rows = [{**r, "user_id": None, "to_address": None, "last_error": None,
                     **({"status": "sent", "sent_at": r["sent_at"] or r["send_at"]} if r["status"] == UNCONFIRMED else {})}
                    for r in rows if r["kind"] in HISTORY_SUBJECT and r["channel"] != "inapp"
                    and r["status"] in (*KEPT_STATUSES, UNCONFIRMED)
                    and r["subject_id"] in ids.get(HISTORY_SUBJECT[r["kind"]], set())]
        if "id" in t.c:
            ids[name] = {r["id"] for r in rows}
        if name == LINES:
            rows = [_line_in_clear(ctx, r) for r in rows]
        if name in NEVER_EXPORTED:
            rows = [{k: v for k, v in r.items() if k not in NEVER_EXPORTED[name]} for r in rows]
        tables[name] = [{k: _plain(v) for k, v in r.items()} for r in rows]
    return {
        "format": FORMAT,
        "exported_at": datetime.now(UTC).isoformat(),
        "household": {"name": hh.name, "base_currency": hh.base_currency,
                      "fiscal_year_start_month": hh.fiscal_year_start_month, "lock_date": _plain(hh.lock_date)},
        "tables": tables,
    }


def _line_in_clear(ctx: RequestContext, row: dict) -> dict:
    """A line as the file carries it: the hidden part in clear, never the sealed blob."""
    row = dict(row)
    stored = row.pop("hidden_enc", None)
    hidden = Decimal("0.0000")
    if stored is not None:
        hidden = open_hidden(session_key(ctx.db), row["id"], stored)
    row["amount"] = row["primary_amount"] + hidden
    row["shadow_amount"] = hidden
    return row


def _restored_line(ctx: RequestContext, new: dict, row: dict) -> dict:
    """Check a file's line adds up and seal its hidden part for the new line id."""
    try:
        primary = Decimal(str(row["primary_amount"]))
        hidden = Decimal(str(row.get("shadow_amount") or 0))
        full = Decimal(str(row["amount"])) if row.get("amount") is not None else primary + hidden
    except (KeyError, ArithmeticError, ValueError):
        raise RestoreError(NOT_ADDING_UP) from None
    if not (primary.is_finite() and hidden.is_finite() and full.is_finite()):
        raise RestoreError(NOT_ADDING_UP)
    if hidden < 0 or primary < 0 or primary + hidden != full:
        raise RestoreError(NOT_ADDING_UP)
    try:
        new["hidden_enc"] = seal(session_key(ctx.db), new["id"], hidden)
    except ArithmeticError:
        raise RestoreError(NOT_ADDING_UP) from None
    if new["hidden_enc"] is not None and new.get("split_mode", SplitMode.none) is SplitMode.none:
        raise RestoreError("a transaction line has a hidden part but no split")
    return new


async def erase(session, household_id: uuid.UUID) -> None:
    """Delete an organization and all its books, for good (its owner erased their account).

    The books go first, children before parents, because some links refuse a delete while rows still point
    at them; everything else hangs off the household and goes with it. The session's row-level security
    must already be set to this household and its owner.
    """
    for name in reversed(TABLES):
        t = _table(name)
        if name in PARENT:
            col, parent = PARENT[name]
            p = _table(parent)
            await session.execute(
                delete(t).where(t.c[col].in_(select(p.c.id).where(p.c.household_id == household_id)))
            )
        else:
            await session.execute(delete(t).where(t.c.household_id == household_id))
    result = await session.execute(delete(Household).where(Household.id == household_id))
    if result.rowcount != 1:
        raise RuntimeError(f"could not erase household {household_id}")


class RestoreError(ValueError):
    pass


def _convert(col, value: Any) -> Any:
    if value is None:
        return None
    typ = col.type
    if isinstance(typ, PGUUID):
        return uuid.UUID(str(value))
    if isinstance(typ, Enum) and typ.enum_class is not None:
        return typ.enum_class(value)
    if isinstance(typ, DateTime):
        return datetime.fromisoformat(value) if isinstance(value, str) else value
    if isinstance(typ, Date):
        return date.fromisoformat(value) if isinstance(value, str) else value
    if isinstance(typ, Numeric):
        return Decimal(str(value))
    return value


def _remap_json(value: Any, idmap: dict[str, str]) -> Any:
    """Ids inside JSON (e.g. the account of each line of a repeating entry) point at the new rows."""
    if isinstance(value, dict):
        return {k: _remap_json(v, idmap) for k, v in value.items()}
    if isinstance(value, list):
        return [_remap_json(v, idmap) for v in value]
    if isinstance(value, str) and value in idmap:
        return idmap[value]
    return value


async def is_empty(ctx: RequestContext) -> bool:
    for name in ("project", "transaction", "recurring_entry", "loan", "holding", "budget", "goal"):
        t = _table(name)
        n = (await ctx.db.execute(select(func.count()).select_from(t).where(t.c.household_id == ctx.household_id))).scalar_one()
        if n:
            return False
    return True


def _lending_stops(row: dict) -> dict:
    """A backup from before 0028 has one stop (``stopped_at``, ``stopped_email``): keep it under the
    address it came from, or, from before 0026, under the loan's contact email."""
    if "stops" in row or not row.get("stopped_at"):
        return row
    address = row.get("stopped_email") or row.get("contact_email")
    return {**row, "stops": {address: row["stopped_at"]}} if address else row


# what a lending row carried before the reminder setups (0042)
_OLD_CONTACTS = (
    "contact_email", "contact_phone", "whatsapp_consent_at", "stops", "borrower_link_version",
)


def _old_loan_setups(lendings: list[dict], debtors: list[dict]) -> list[dict]:
    """Setups (file rows, switched off) for loans whose contacts a file from before 0042 kept on the
    lending row, unless the file has a setup for that account already."""
    have = {str(d.get("account_id")) for d in debtors}
    now = datetime.now(UTC).isoformat()
    out = []
    for row in lendings:
        if str(row.get("account_id")) in have:
            continue
        if not (any(row.get(k) for k in _OLD_CONTACTS) or row.get("reminder_mode") == "auto"):
            continue
        out.append({
            "id": str(uuid.uuid4()), "household_id": row.get("household_id"),
            "account_id": row.get("account_id"),
            "name": (row.get("person") or "")[:200] or "Borrower",
            "email": row.get("contact_email"),
            "phone": row.get("contact_phone"),
            "whatsapp_consent_at": row.get("whatsapp_consent_at"),
            "stops": row.get("stops") or {}, "link_version": row.get("borrower_link_version") or 0,
            "enabled": False, "term_days": 0, "owed_since": None, "hold_level": None,
            "raised_level": None,
            "paused_until": None, "ended_for": None, "ended_noted": False, "set_up_by": None,
            "created_at": now, "updated_at": now,
        })
        have.add(str(row.get("account_id")))
    return out


def _check_transfers(rows: list[dict]) -> None:
    """A transfer between currencies is two entries in two currencies; half of one could never be
    changed again."""
    halves: dict[str, list[str]] = {}
    for row in rows:
        if row.get("transfer_id"):
            halves.setdefault(str(row["transfer_id"]), []).append(str(row.get("currency")))
    if any(len(c) != 2 or c[0] == c[1] for c in halves.values()):
        raise RestoreError("a transfer between currencies in this file is missing one of its sides")


def _free_folder_name(name: str, taken: set[str]) -> str:
    """``name``, or ``name 2``, ``name 3``… when it is already taken (case ignored); remembers the choice."""
    candidate, n = name, 2
    while candidate.lower() in taken:
        suffix = f" {n}"
        candidate, n = name[: 60 - len(suffix)] + suffix, n + 1
    taken.add(candidate.lower())
    return candidate


def _debt_step(row: dict) -> tuple[int, int] | None:
    """A debt reminder's level and repeat number, or None when the file's row does not hold them."""
    try:
        level, n = int(str(row.get("stage"))), int(str(row.get("stage_number")))
    except (TypeError, ValueError):
        return None
    return (level, n) if 0 <= level <= 3 and n >= 1 else None


def _kept_reminder(row: dict, restored: dict[str, set[str]]) -> bool:
    """Only reminder history for a loan or setup restored from the same file is kept from the
    queue's rows."""
    kind = row.get("kind")
    if not (kind in HISTORY_SUBJECT and row.get("status") in KEPT_STATUSES
            and str(row.get("subject_id")) in restored.get(HISTORY_SUBJECT[kind], set())
            and bool(row.get("for_date")) and bool(row.get("stage"))
            and row.get("channel") in ("email", "whatsapp")):
        return False
    return kind != DEBT_KIND or _debt_step(row) is not None


def _restored_reminder(new: dict, row: dict, idmap: dict[str, str]) -> dict:
    """A history row pointed at the restored loan or setup, its key rebuilt (a retry's ``:{row id}``
    dropped), without who sent it, where or the error text."""
    from app.services import debt_reminders, lending_reminders

    subject = idmap[str(row["subject_id"])]
    for_date = date.fromisoformat(str(row["for_date"])[:10])
    if row["kind"] == DEBT_KIND:
        level, n = _debt_step(row)
        key = debt_reminders.dedupe_key(subject, for_date, level, n, row["channel"])
    else:
        key = lending_reminders.dedupe_key(
            subject, for_date, row["stage"], row.get("stage_number"), row["channel"]
        )
    return {**new, "subject_id": uuid.UUID(subject), "user_id": None, "to_address": None,
            "last_error": None, "dedupe_key": key}


def _keep_history(history: dict[str, dict], rows: list[dict]) -> None:
    """Add rows by key; when two share one (a failed try and its retry), the send is kept."""
    for r in rows:
        had = history.get(r["dedupe_key"])
        if had is None or (had["status"] != "sent" and r["status"] == "sent"):
            history[r["dedupe_key"]] = r


def _restored_settings(new: dict, row: dict) -> dict:
    """The levels and wording as the settings screen would save them (no levels: the defaults);
    a file whose levels that screen would refuse is refused."""
    from pydantic import ValidationError

    from app.schemas.debt_reminders import SettingsIn

    heads_up, levels = row.get("heads_up", True), row.get("levels")
    if not isinstance(heads_up, bool):
        raise RestoreError("the reminder levels in this file are not valid")
    new["heads_up"] = heads_up
    if levels is None:
        new["levels"] = None
        return new
    try:
        checked = SettingsIn.model_validate({"heads_up": heads_up, "levels": levels})
    except ValidationError:
        raise RestoreError("the reminder levels in this file are not valid") from None
    new["levels"] = [
        {"start_days": lv.start_days, "every_days": None if i == 0 else lv.every_days,
         "max_count": lv.max_count, "subject": (lv.subject or "").strip() or None,
         "body": (lv.body or "").strip() or None}
        for i, lv in enumerate(checked.levels)
    ]
    return new


def _history_from_old_rows(reminders: list[dict]) -> dict[str, dict]:
    """A backup from before the queue holds automatic reminders only as lending_reminder rows: they become
    queue history too, so the loan shows them and no stage goes out twice."""
    from app.services.lending_reminders import dedupe_key

    out: dict[str, dict] = {}
    for r in reminders:
        if r.get("how") != "auto" or r.get("status") not in KEPT_STATUSES:
            continue
        key = dedupe_key(r["lending_id"], r["for_due_on"], r["stage"], r.get("overdue_number"), r["channel"])
        at = r.get("created_at") or datetime.now(UTC)
        out[key] = {
            "id": uuid.uuid4(), "household_id": r["household_id"], "kind": LENDING_KIND, "subject_id": r["lending_id"],
            "channel": r["channel"], "user_id": None, "to_address": None, "dedupe_key": key, "for_date": r["for_due_on"],
            "stage": r["stage"], "stage_number": r.get("overdue_number"), "send_at": at, "status": r["status"],
            "attempts": 1, "last_error": None,  # old error text could quote an address "sent_at": at if r["status"] == "sent" else None,
            "created_at": at, "updated_at": at,
        }
    return out


async def restore(ctx: RequestContext, data: dict) -> dict[str, int]:
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("tables"), dict):
        raise RestoreError("this is not a CountPanda backup file")
    if not await is_empty(ctx):
        raise RestoreError("restore only works into a new, empty organization")

    _check_transfers(data["tables"].get("transaction") or [])

    source = dict(data["tables"])
    lendings = [_lending_stops(r) for r in source.get("lending") or [] if isinstance(r, dict)]
    debtors = [r for r in source.get("debtor") or [] if isinstance(r, dict)]
    source["lending"] = lendings
    source["debtor"] = debtors + _old_loan_setups(lendings, debtors)

    # the chart of accounts a new organization starts with is replaced by the backup's
    vis = _table("account_project_visibility")
    acc = _table("account")
    own_accounts = select(acc.c.id).where(acc.c.household_id == ctx.household_id)
    await ctx.db.execute(delete(vis).where(vis.c.account_id.in_(own_accounts)))
    await ctx.db.execute(delete(acc).where(acc.c.household_id == ctx.household_id))
    # reminder levels saved before restoring (they don't make it non-empty) give way to the file's
    drs = _table("debt_reminder_settings")
    await ctx.db.execute(delete(drs).where(drs.c.household_id == ctx.household_id))

    idmap: dict[str, str] = {}  # old id (text) -> new id (text), across all tables
    tables_of: dict[str, set[str]] = {}
    for name in TABLES:
        for row in source.get(name, []) or []:
            if "id" in row and row["id"]:
                idmap[str(row["id"])] = str(uuid.uuid4())
                tables_of.setdefault(name, set()).add(str(row["id"]))

    transfers: dict[str, str] = {}  # both halves of a transfer get the same new link
    # every restored folder becomes the restoring person's, and one person's folder names are unique
    tf = _table("todo_folder")
    folder_names = {
        n.lower() for n in (
            await ctx.db.execute(select(tf.c.name).where(tf.c.household_id == ctx.household_id, tf.c.created_by == ctx.user.id))
        ).scalars()
    }

    counts: dict[str, int] = {}
    history: dict[str, dict] = {}  # reminder history for the queue, by key
    restored: dict[str, set[str]] = {}  # old ids (text) of the rows restored, by table
    deferred: list[tuple[Any, str, str, str]] = []  # (table, column, new row id, new target id)
    for name in TABLES:
        t = _table(name)
        rows_out = []
        for row in source.get(name, []) or []:
            if name == "notification" and not _kept_reminder(row, restored):
                continue
            if name == "debt_reminder_settings" and rows_out:
                continue  # one per organisation
            new: dict[str, Any] = {}
            skip = False
            for col in t.columns:
                if col.name not in row:
                    continue
                v = row[col.name]
                if col.name == "id":
                    v = idmap[str(v)]
                elif col.name == "household_id":
                    v = str(ctx.household_id)
                elif name == "transaction" and col.name == "transfer_id" and v is not None:
                    v = transfers.setdefault(str(v), str(uuid.uuid4()))
                elif col.foreign_keys:
                    target = next(iter(col.foreign_keys)).column.table.name
                    if target == PEOPLE:
                        if col.name == "assignee_id":  # a to-do's or a subscription's
                            v = None  # the people it was for are not in the new organization
                        else:
                            v = str(ctx.user.id) if v is not None else None
                    elif v is not None:
                        mapped = idmap.get(str(v)) if str(v) in tables_of.get(target, set()) else None
                        if mapped is None:
                            if not col.nullable:
                                skip = True
                                break
                            v = None
                        elif target == name:  # link to the same table: filled in once every row exists
                            deferred.append((t, col.name, idmap[str(row["id"])], mapped))
                            v = None
                        else:
                            v = mapped
                elif col.type.__class__.__name__ in ("JSON", "JSONB"):
                    v = _remap_json(v, idmap)
                new[col.name] = _convert(col, v)
            if not skip and name == "todo_folder":
                new["name"] = _free_folder_name(new.get("name") or "Folder", folder_names)
            if not skip and name == LINES:
                new.pop("hidden_enc", None)  # never taken from a file: sealed again below
                new = _restored_line(ctx, new, row)
            if not skip and name == "notification":
                new = _restored_reminder(new, row, idmap)
            if not skip and name == "lending" and new.get("reminder_mode") == "auto":
                # "on" lives on the setup now, and a restore brings it back off
                new["reminder_mode"] = "manual"
            if not skip and name == "debtor":
                new["enabled"], new["set_up_by"] = False, None
            if not skip and name == "debt_reminder_settings":
                new = _restored_settings(new, row)
            if not skip:
                for col in NEVER_RESTORED.get(name, ()):
                    new[col] = None
                rows_out.append(new)
                if row.get("id"):
                    restored.setdefault(name, set()).add(str(row["id"]))
        if name == "lending_reminder":
            history = _history_from_old_rows(rows_out)
        elif name == "notification":
            _keep_history(history, rows_out)
            rows_out = list(history.values())
        if rows_out:
            await ctx.db.execute(insert(t), rows_out)
        counts[name] = len(rows_out)

    for t, col, row_id, target in deferred:
        await ctx.db.execute(update(t).where(t.c.id == uuid.UUID(row_id)).values({col: uuid.UUID(target)}))

    h = data.get("household") or {}
    hh = (await ctx.db.execute(select(Household).where(Household.id == ctx.household_id))).scalar_one()
    if h.get("base_currency"):
        hh.base_currency = h["base_currency"]
    if h.get("fiscal_year_start_month"):
        hh.fiscal_year_start_month = int(h["fiscal_year_start_month"])
    if h.get("lock_date"):
        hh.lock_date = date.fromisoformat(h["lock_date"])
    await ctx.db.flush()
    return counts
