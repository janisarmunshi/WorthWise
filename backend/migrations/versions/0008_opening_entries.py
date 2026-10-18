"""opening balances become posted opening entries against 3100 Opening Balance

For every household:

* ensure the opening-balance equity account (code ``3100``; else created under ``3000``; else
  top-level with the chart's code algorithm) and mark it ``system_locked``;
* pick the oldest active project, or create "Personal" when the household has none;
* for every account with a non-zero ``opening_balance`` (inactive accounts included) post an
  ``is_opening`` transaction dated the account's creation date: the amount on the account's
  normal side and the opposite side on the equity account (a negative balance flips the sides);
* zero the column and verify: every other account's balance (``opening_balance + net`` before,
  ``net`` after) is unchanged, the equity account moved by exactly the offsets, and posted debits
  equal credits. Any mismatch raises and the whole migration rolls back.

Production runs migrations as the non-superuser schema owner under FORCE ROW LEVEL SECURITY, so
FORCE is lifted on the tables read and written here for the duration of the data changes (inside
this migration's transaction) and restored afterwards, as 0004 does. App services that need a
request context are not used: everything is plain SQL on the migration connection.

Created rows are recorded in ``_ww_migration_created`` (``txn:``, ``project:``, ``account:`` and
``locked:`` for an existing 3100 this revision locked) so ``downgrade()`` removes exactly them and
restores each account's ``opening_balance`` from its still-current converted entry.

Revision ID: 0008_opening_entries
Revises: 0007_phase1_ledger
Create Date: 2026-10-18
"""
# ruff: noqa: E501

from __future__ import annotations

import uuid
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

from app.services.account_codes import next_child_code, next_top_level_code

revision = "0008_opening_entries"
down_revision = "0007_phase1_ledger"
branch_labels = None
depends_on = None

MARKER = "_ww_migration_created"
TABLES = ("household", "project", "account", "transaction", "transaction_line")
OPENING_CODE = "3100"
OPENING_NAME = "Opening Balance"
EQUITY_HEADING_CODE = "3000"
ZERO = Decimal("0")


def _record(bind, obj: str) -> None:
    bind.execute(sa.text(f"INSERT INTO {MARKER} (revision, object) VALUES (:r, :o)"), {"r": revision, "o": obj})


def _recorded(bind) -> list[str]:
    return [r[0] for r in bind.execute(sa.text(f"SELECT object FROM {MARKER} WHERE revision = :r"), {"r": revision})]


def _lift_force(bind, tables=TABLES) -> list[str]:
    """``NO FORCE`` on each table that has FORCE ROW LEVEL SECURITY; returns those tables."""
    forced = []
    for table in tables:
        is_forced = bind.execute(
            sa.text("SELECT relforcerowsecurity FROM pg_class WHERE oid = to_regclass(:t)"), {"t": f'public."{table}"'}
        ).scalar()
        if is_forced:
            forced.append(table)
            op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
    return forced


def _restore_force(forced: list[str]) -> None:
    for table in forced:
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')


def _references_to(bind, table: str) -> list[tuple[str, str]]:
    """``(referencing table, column)`` for every foreign key pointing at ``table``."""
    return [
        (rel, col)
        for rel, col in bind.execute(
            sa.text(
                """
                SELECT c.conrelid::regclass::text, a.attname
                FROM pg_constraint c
                JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
                WHERE c.contype = 'f' AND c.confrelid = to_regclass(:t)
                """
            ),
            {"t": f'public."{table}"'},
        ).all()
    ]


def _is_referenced(bind, refs: list[tuple[str, str]], obj_id: uuid.UUID) -> bool:
    return any(
        bind.execute(sa.text(f'SELECT 1 FROM {rel} WHERE "{col}" = :i LIMIT 1'), {"i": obj_id}).first()
        for rel, col in refs
    )


def _opposite(direction: str) -> str:
    return "credit" if direction == "debit" else "debit"


def _nets(bind, household_id) -> dict[uuid.UUID, Decimal]:
    """Net of posted, non-deleted lines per account, on the account's normal side."""
    rows = bind.execute(
        sa.text(
            """
            SELECT a.id,
                   COALESCE(SUM(CASE WHEN l.direction::text = a.normal_balance::text THEN l.amount ELSE -l.amount END), 0)
            FROM account a
            JOIN transaction_line l ON l.account_id = a.id
            JOIN "transaction" t ON t.id = l.transaction_id
            WHERE a.household_id = :h AND t.household_id = :h AND t.status = 'posted' AND t.deleted_at IS NULL
            GROUP BY a.id
            """
        ),
        {"h": household_id},
    ).all()
    return {r[0]: Decimal(r[1]) for r in rows}


def _posted_totals(bind, household_id) -> tuple[Decimal, Decimal]:
    debit, credit = bind.execute(
        sa.text(
            """
            SELECT COALESCE(SUM(l.amount) FILTER (WHERE l.direction = 'debit'), 0),
                   COALESCE(SUM(l.amount) FILTER (WHERE l.direction = 'credit'), 0)
            FROM transaction_line l JOIN "transaction" t ON t.id = l.transaction_id
            WHERE t.household_id = :h AND t.status = 'posted' AND t.deleted_at IS NULL
            """
        ),
        {"h": household_id},
    ).one()
    return Decimal(debit), Decimal(credit)


def _ensure_equity(bind, household_id, accounts) -> tuple[uuid.UUID, str]:
    """The opening-balance equity account's (id, normal side), created or locked if needed."""
    by_code = [a for a in accounts if a.code == OPENING_CODE and a.type == "equity"]
    named = sorted(
        (a for a in accounts if a.type == "equity" and a.system_locked and a.name == OPENING_NAME),
        key=lambda a: a.created_at,
    )
    found = by_code[0] if by_code else (named[0] if named else None)
    if found is not None:
        if not found.system_locked:
            bind.execute(sa.text("UPDATE account SET system_locked = true WHERE id = :i"), {"i": found.id})
            _record(bind, f"locked:{found.id}")
        return found.id, found.normal_balance

    used = {a.code for a in accounts}
    parent = next((a for a in accounts if a.code == EQUITY_HEADING_CODE and a.type == "equity"), None)
    code = next_child_code(parent.code, used) if parent is not None else next_top_level_code("3", used)
    new_id = uuid.uuid4()
    bind.execute(
        sa.text(
            """
            INSERT INTO account (id, household_id, code, name, type, normal_balance, parent_account_id,
                                 currency, is_active, system_locked, opening_balance)
            VALUES (:i, :h, :c, :n, 'equity', 'credit', :p, NULL, true, true, 0)
            """
        ),
        {"i": new_id, "h": household_id, "c": code, "n": OPENING_NAME, "p": parent.id if parent else None},
    )
    _record(bind, f"account:{new_id}")
    return new_id, "credit"


def _project_for(bind, household_id) -> uuid.UUID:
    pid = bind.execute(
        sa.text(
            """
            SELECT id FROM project
            WHERE household_id = :h AND NOT is_archived AND deleted_at IS NULL
            ORDER BY created_at, id LIMIT 1
            """
        ),
        {"h": household_id},
    ).scalar()
    if pid is not None:
        return pid
    pid = uuid.uuid4()
    bind.execute(
        sa.text("INSERT INTO project (id, household_id, name, is_archived, sort_order) VALUES (:i, :h, 'Personal', false, 0)"),
        {"i": pid, "h": household_id},
    )
    _record(bind, f"project:{pid}")
    return pid


def _convert_household(bind, household_id, base_currency: str) -> None:
    accounts = bind.execute(
        sa.text(
            """
            SELECT id, code, name, type::text AS type, normal_balance::text AS normal_balance, currency,
                   opening_balance, system_locked, created_at, created_at::date AS created_on
            FROM account WHERE household_id = :h
            """
        ),
        {"h": household_id},
    ).all()
    equity_id, equity_normal = _ensure_equity(bind, household_id, accounts)
    to_convert = [a for a in accounts if Decimal(a.opening_balance) != ZERO]
    if not to_convert:
        return
    if any(a.id == equity_id for a in to_convert):
        raise RuntimeError(
            f"opening balance conversion: the opening-balance equity account has its own opening balance in household {household_id}"
        )

    before = _nets(bind, household_id)
    project_id = _project_for(bind, household_id)
    equity_shift = ZERO
    for a in to_convert:
        amount = Decimal(a.opening_balance)
        side = a.normal_balance if amount > 0 else _opposite(a.normal_balance)
        value = abs(amount)
        txn_id = uuid.uuid4()
        bind.execute(
            sa.text(
                """
                INSERT INTO "transaction" (id, household_id, project_id, date, description, currency, status,
                                           entered_by, is_opening)
                VALUES (:i, :h, :p, :d, 'Opening balance', :c, 'posted', NULL, true)
                """
            ),
            {"i": txn_id, "h": household_id, "p": project_id, "d": a.created_on, "c": (a.currency or base_currency)},
        )
        for sort_order, (account_id, direction) in enumerate(((a.id, side), (equity_id, _opposite(side)))):
            bind.execute(
                sa.text(
                    """
                    INSERT INTO transaction_line (id, transaction_id, account_id, direction, amount, split_mode,
                                                  primary_amount, shadow_amount, sort_order)
                    VALUES (:i, :t, :a, CAST(:d AS entry_direction), :v, 'none', :v, 0, :s)
                    """
                ),
                {"i": uuid.uuid4(), "t": txn_id, "a": account_id, "d": direction, "v": value, "s": sort_order},
            )
        equity_shift += value if _opposite(side) == equity_normal else -value
        _record(bind, f"txn:{txn_id}")

    bind.execute(
        sa.text("UPDATE account SET opening_balance = 0 WHERE household_id = :h AND opening_balance <> 0"),
        {"h": household_id},
    )

    after = _nets(bind, household_id)
    ok = all(
        after.get(a.id, ZERO) == Decimal(a.opening_balance) + before.get(a.id, ZERO)
        for a in accounts
        if a.id != equity_id
    )
    ok = ok and after.get(equity_id, ZERO) == before.get(equity_id, ZERO) + equity_shift
    debit, credit = _posted_totals(bind, household_id)
    if not ok or debit != credit:
        raise RuntimeError(f"opening balance conversion changed balances for household {household_id}")


def upgrade() -> None:
    bind = op.get_bind()
    op.execute(f"CREATE TABLE IF NOT EXISTS {MARKER} (revision text NOT NULL, object text NOT NULL)")
    forced = _lift_force(bind)
    households = bind.execute(sa.text("SELECT id, base_currency FROM household ORDER BY created_at, id")).all()
    for household_id, base_currency in households:
        _convert_household(bind, household_id, base_currency)
    _restore_force(forced)


def downgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(MARKER):
        return
    created = _recorded(bind)
    by_kind: dict[str, list[uuid.UUID]] = {}
    for obj in created:
        kind, _, value = obj.partition(":")
        by_kind.setdefault(kind, []).append(uuid.UUID(value))
    # Every table with a foreign key to a project or account is read below, so FORCE is lifted on
    # those too (an owner under FORCE RLS would otherwise see no referencing rows).
    project_refs = _references_to(bind, "project")
    account_refs = _references_to(bind, "account")
    extra = sorted({rel.strip('"') for rel, _ in project_refs + account_refs} - set(TABLES))
    forced = _lift_force(bind, (*TABLES, *extra))

    txn_ids = by_kind.get("txn", [])
    if txn_ids:
        # Restore the column from each converted entry that is still current (posted, not
        # deleted); one voided later (an edited opening balance) no longer counts in any balance.
        bind.execute(
            sa.text(
                """
                UPDATE account a
                SET opening_balance = a.opening_balance + s.signed
                FROM (
                    SELECT l.account_id,
                           SUM(CASE WHEN l.direction::text = acc.normal_balance::text THEN l.amount ELSE -l.amount END) AS signed
                    FROM transaction_line l
                    JOIN "transaction" t ON t.id = l.transaction_id
                    JOIN account acc ON acc.id = l.account_id
                    WHERE t.id = ANY(:ids) AND l.sort_order = 0 AND t.status = 'posted' AND t.deleted_at IS NULL
                    GROUP BY l.account_id
                ) s
                WHERE a.id = s.account_id
                """
            ),
            {"ids": txn_ids},
        )
        bind.execute(sa.text("DELETE FROM transaction_line WHERE transaction_id = ANY(:ids)"), {"ids": txn_ids})
        bind.execute(sa.text('DELETE FROM "transaction" WHERE id = ANY(:ids)'), {"ids": txn_ids})
    # A created "Personal" project or equity account is removed only while nothing references
    # it: any row in any table with a foreign key to it (transactions and lines, member grants,
    # templates, budgets, account visibility, instruments, vaults, users' defaults, child
    # accounts, ...) means it has been used since the upgrade, so it is kept. Checking every FK
    # also avoids a silent ON DELETE CASCADE removing someone's data.
    for account_id in by_kind.get("account", []):
        if not _is_referenced(bind, account_refs, account_id):
            bind.execute(sa.text("DELETE FROM account WHERE id = :i"), {"i": account_id})
    for project_id in by_kind.get("project", []):
        if not _is_referenced(bind, project_refs, project_id):
            bind.execute(sa.text("DELETE FROM project WHERE id = :i"), {"i": project_id})
    for account_id in by_kind.get("locked", []):
        bind.execute(sa.text("UPDATE account SET system_locked = false WHERE id = :i"), {"i": account_id})
    _restore_force(forced)

    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    if bind.execute(sa.text(f"SELECT count(*) FROM {MARKER}")).scalar_one() == 0:
        op.drop_table(MARKER)
