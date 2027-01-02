"""Alembic chain tests against throwaway databases (gated on WW_TEST_DATABASE_URL).

Each test creates its own ``ww_mig_<uuid>`` database; the shared ``worthwise`` DB is untouched.
"""

from __future__ import annotations

import os
import uuid
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401
from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql
from app.core.config import settings
from app.db.base import Base

TEST_DB_URL = os.getenv("WW_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

NEW_TABLES = ["category_budget", "payee", "rule", "instrument", "vault"]
RLS_TABLES = ["category_budget", "payee", "rule", "instrument", "vault"]
ENUMS = ["carryover_mode", "rule_stage"]
PROD_RLS = ["category_budget", "payee", "rule"]
# 0035 drops the envelope budget table and its enum again, so the latest schema has the other four
HEAD_TABLES = [t for t in NEW_TABLES if t != "category_budget"]
REV_0002 = "0002_add_budget_table"


def _cfg() -> Config:
    return Config("alembic.ini")


def _head() -> str:
    return ScriptDirectory.from_config(_cfg()).get_current_head()


@pytest.fixture
def db_url(monkeypatch):
    base = make_url(TEST_DB_URL).set(drivername="postgresql+psycopg")
    name = f"ww_mig_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setattr(settings, "database_url_sync", url)
    try:
        yield url
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _make_non_superuser_owner(eng) -> str:
    """Hand the schema and every object in it to a new NOSUPERUSER NOBYPASSRLS login role, like
    the production `worthwise` role, and return that role's name (drop it with
    ``_drop_db_and_owner``)."""
    owner = f"ww_mig_owner_{uuid.uuid4().hex[:8]}"
    with eng.begin() as c:
        c.execute(text(f"CREATE ROLE {owner} LOGIN PASSWORD 'pw' NOSUPERUSER NOBYPASSRLS"))
        c.execute(text(f"ALTER SCHEMA public OWNER TO {owner}"))
        c.execute(text(f"""
            DO $$ DECLARE r record; BEGIN
              FOR r IN SELECT c.relname, c.relkind FROM pg_class c
                       WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r','S','v') LOOP
                EXECUTE format('ALTER %s %I OWNER TO {owner}',
                               CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW' ELSE 'TABLE' END, r.relname);
              END LOOP;
              FOR r IN SELECT t.typname FROM pg_type t
                       WHERE t.typnamespace = 'public'::regnamespace AND t.typtype = 'e' LOOP
                EXECUTE format('ALTER TYPE %I OWNER TO {owner}', r.typname);
              END LOOP;
              FOR r IN SELECT p.oid::regprocedure AS sig FROM pg_proc p
                       WHERE p.pronamespace = 'public'::regnamespace LOOP
                EXECUTE format('ALTER FUNCTION %s OWNER TO {owner}', r.sig);
              END LOOP;
            END $$;
        """))
    return owner


def _drop_db_and_owner(db_url: str, owner: str | None) -> None:
    admin = create_engine(make_url(TEST_DB_URL).set(drivername="postgresql+psycopg"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{make_url(db_url).database}" WITH (FORCE)'))
        if owner is not None:
            c.execute(text(f"DROP ROLE IF EXISTS {owner}"))
    admin.dispose()


def _version(eng) -> str:
    with eng.connect() as c:
        return c.execute(text("select version_num from alembic_version")).scalar_one()


def _policies(eng) -> dict[str, int]:
    with eng.connect() as c:
        rows = c.execute(text("select tablename, count(*) from pg_policies group by 1")).all()
    return {t: n for t, n in rows}


def _enums(eng) -> set[str]:
    with eng.connect() as c:
        return {r[0] for r in c.execute(text("select typname from pg_type where typtype='e'"))}


def _assert_full_schema(eng) -> None:
    insp = inspect(eng)
    for t in HEAD_TABLES:
        assert insp.has_table(t), t
    assert not insp.has_table("category_budget")
    assert "rule_stage" in _enums(eng) and "carryover_mode" not in _enums(eng)
    cols = {c["name"]: c for c in insp.get_columns("account")}
    assert not cols["opening_balance"]["nullable"]
    pcol = {c["name"]: c for c in insp.get_columns("transaction")}["payee_id"]
    assert pcol["nullable"]
    pol = _policies(eng)
    for t in HEAD_TABLES:
        assert pol.get(t) == 1, (t, pol)


def test_fresh_upgrade_head(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        _assert_full_schema(eng)
        assert _version(eng) == _head()
        # downgrade removes what 0003 created
        command.downgrade(cfg, REV_0002)
        insp = inspect(eng)
        for t in NEW_TABLES:
            assert not insp.has_table(t), t
        assert not {"carryover_mode", "rule_stage"} & _enums(eng)
        assert "opening_balance" not in {c["name"] for c in insp.get_columns("account")}
        assert "payee_id" not in {c["name"] for c in insp.get_columns("transaction")}
        assert insp.has_table("budget")
        # re-upgrade works
        command.upgrade(cfg, "head")
        _assert_full_schema(eng)
    finally:
        eng.dispose()


def test_upgrade_on_ahead_of_chain_db(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0002)
    eng = create_engine(db_url)
    try:
        Base.metadata.create_all(eng)  # production-like: schema ahead of the chain
        with eng.begin() as c:  # production also has the envelope table the models no longer describe
            c.execute(text("CREATE TYPE carryover_mode AS ENUM ('rollover', 'reset')"))
            c.execute(text(
                "CREATE TABLE category_budget (id uuid PRIMARY KEY, household_id uuid NOT NULL REFERENCES household(id) ON DELETE CASCADE, "
                "account_id uuid NOT NULL REFERENCES account(id) ON DELETE CASCADE, period varchar(7) NOT NULL, allocated numeric(20,4) NOT NULL, "
                "carryover_mode carryover_mode NOT NULL, hold_for_next_month boolean NOT NULL, "
                "created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now())"))
        # ...and the two columns on pre-existing tables were added by manual ALTERs
        with eng.begin() as c:
            c.execute(text("ALTER TABLE account ADD COLUMN opening_balance numeric(20,4) NOT NULL DEFAULT 0"))
            c.execute(text("ALTER TABLE transaction ADD COLUMN payee_id uuid REFERENCES payee(id) ON DELETE SET NULL"))
        # production already has RLS on these three (installed manually); instrument/vault none
        with eng.begin() as c:
            for stmt in GUC_FUNCTIONS:
                c.execute(text(stmt))
            for t in PROD_RLS:
                for stmt in household_scoped_policy_sql(t):
                    c.execute(text(stmt))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        _assert_full_schema(eng)
        # downgrade must not remove pre-existing objects, including production's policies
        command.downgrade(cfg, REV_0002)
        pol = _policies(eng)
        for t in PROD_RLS:
            assert pol.get(t) == 1, (t, pol)
        for t in ("instrument", "vault"):
            assert t not in pol, (t, pol)
        insp = inspect(eng)
        for t in NEW_TABLES:
            assert insp.has_table(t), t
        assert {"carryover_mode", "rule_stage"} <= _enums(eng)
        assert "opening_balance" in {c["name"] for c in insp.get_columns("account")}
        assert "payee_id" in {c["name"] for c in insp.get_columns("transaction")}
    finally:
        eng.dispose()


REV_0003 = "0003_catchup"


def _assert_central_iam(eng) -> None:
    insp = inspect(eng)
    col = {c["name"]: c for c in insp.get_columns("household")}["auth_org_id"]
    assert not col["nullable"]
    uniques = [u["column_names"] for u in insp.get_unique_constraints("household")]
    assert ["auth_org_id"] in uniques
    assert insp.has_table("audit_log")
    assert insp.has_table("token_revocation")
    pol = _policies(eng)
    assert pol.get("audit_log") == 1, pol
    assert "token_revocation" not in pol, pol
    assert {c["name"] for c in insp.get_columns("audit_log")} >= {
        "id", "household_id", "actor_sub", "action", "method", "path", "target_org_id", "created_at",
    }
    assert insp.get_pk_constraint("token_revocation")["constrained_columns"] == ["sub", "org_id"]


def test_central_iam_schema_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        assert _version(eng) == _head()
        _assert_central_iam(eng)
        command.downgrade(cfg, REV_0003)
        assert _version(eng) == REV_0003
        insp = inspect(eng)
        assert not insp.has_table("audit_log")
        assert not insp.has_table("token_revocation")
        assert "auth_org_id" not in {c["name"] for c in insp.get_columns("household")}
        command.upgrade(cfg, "head")
        _assert_central_iam(eng)
    finally:
        eng.dispose()


def test_existing_household_gets_placeholder_auth_org_id(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0003)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            uid, h1, h2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
                {"i": uid, "s": "sub-1"},
            )
            for h, n in ((h1, "A"), (h2, "B")):
                c.execute(
                    text("INSERT INTO household (id, name, owner_user_id, base_currency) VALUES (:i, :n, :o, 'USD')"),
                    {"i": h, "n": n, "o": uid},
                )
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            vals = c.execute(text("SELECT auth_org_id FROM household")).scalars().all()
        assert len(vals) == 2 and None not in vals and len(set(vals)) == 2
        _assert_central_iam(eng)
    finally:
        eng.dispose()


def test_placeholder_backfill_as_non_superuser_owner_under_forced_rls(db_url):
    """Production: migrations run as the non-superuser schema owner and household has FORCE RLS.

    The placeholder UPDATE must still reach every row (it used to match none, so the NOT NULL
    step failed), and FORCE RLS must be back in place afterwards.
    """
    from app.db.rls import SPECIAL_POLICIES

    cfg = _cfg()
    command.upgrade(cfg, REV_0003)
    owner = None
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            for stmt in GUC_FUNCTIONS:
                c.execute(text(stmt))
            for stmt in SPECIAL_POLICIES:
                c.execute(text(stmt))
            uid, h1 = uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
                {"i": uid, "s": "sub-rls"},
            )
            c.execute(
                text("INSERT INTO household (id, name, owner_user_id, base_currency) VALUES (:i, 'A', :o, 'USD')"),
                {"i": h1, "o": uid},
            )
        owner = _make_non_superuser_owner(eng)
        owner_url = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)
        settings.database_url_sync = owner_url  # db_url fixture's monkeypatch restores it
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            vals = c.execute(text("SELECT auth_org_id FROM household")).scalars().all()
            forced = c.execute(text("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'household'")).scalar_one()
        assert len(vals) == 1 and None not in vals
        assert forced is True
        assert _version(eng) == _head()
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


def test_upgrade_ahead_of_chain_keeps_central_iam_on_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0002)
    eng = create_engine(db_url)
    try:
        Base.metadata.create_all(eng)  # creates audit_log/token_revocation (household pre-exists)
        with eng.begin() as c:  # production's manual ALTER
            c.execute(text("ALTER TABLE household ADD COLUMN auth_org_id uuid NOT NULL DEFAULT gen_random_uuid()"))
            c.execute(text("ALTER TABLE household ALTER COLUMN auth_org_id DROP DEFAULT"))
            c.execute(text("ALTER TABLE household ADD CONSTRAINT uq_household_auth_org_id UNIQUE (auth_org_id)"))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        command.downgrade(cfg, REV_0003)
        insp = inspect(eng)
        assert insp.has_table("audit_log") and insp.has_table("token_revocation")
        assert "auth_org_id" in {c["name"] for c in insp.get_columns("household")}
    finally:
        eng.dispose()


REV_0004 = "0004_central_iam"


def _member_cols(eng) -> set[str]:
    return {c["name"] for c in inspect(eng).get_columns("household_member")}


def test_member_org_role_column_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        assert "org_role" in _member_cols(eng)
        command.downgrade(cfg, REV_0004)
        assert "org_role" not in _member_cols(eng)
        command.upgrade(cfg, "head")
        assert "org_role" in _member_cols(eng)
    finally:
        eng.dispose()


def test_member_org_role_preexisting_is_kept_on_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0002)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # production's manual ALTER, ahead of the chain
            c.execute(text("ALTER TABLE household_member ADD COLUMN org_role varchar(32)"))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        command.downgrade(cfg, REV_0004)
        assert "org_role" in _member_cols(eng)
    finally:
        eng.dispose()


REV_0005 = "0005_member_org_role"


def _household_active_col(eng):
    return {c["name"]: c for c in inspect(eng).get_columns("household")}.get("is_active")


def test_household_is_active_column_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0005)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # a pre-existing household gets the default
            uid, hid = uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
                {"i": uid, "s": "sub-a"},
            )
            c.execute(
                text("INSERT INTO household (id, name, owner_user_id, base_currency, auth_org_id) VALUES (:i, :n, :o, :c, gen_random_uuid())"),
                {"i": hid, "n": "H", "o": uid, "c": "USD"},
            )
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        col = _household_active_col(eng)
        assert col is not None and not col["nullable"]
        assert str(col["type"]).upper() == "BOOLEAN"
        assert "true" in str(col["default"]).lower()
        with eng.connect() as c:
            assert c.execute(text("SELECT is_active FROM household")).scalar_one() is True
        command.downgrade(cfg, REV_0005)
        assert _household_active_col(eng) is None
        command.upgrade(cfg, "head")
        assert _household_active_col(eng) is not None
    finally:
        eng.dispose()


def test_household_is_active_preexisting_is_kept_on_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0005)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # production's manual ALTER, ahead of the chain
            c.execute(text("ALTER TABLE household ADD COLUMN is_active boolean NOT NULL DEFAULT true"))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        command.downgrade(cfg, REV_0005)
        assert _household_active_col(eng) is not None
    finally:
        eng.dispose()


REV_0006 = "0006_household_is_active"


def test_phase1_schema_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        tcols = {c["name"] for c in insp.get_columns("transaction")}
        assert {"notes", "replaces_id", "reversal_of_id", "voided_at", "voided_by",
                "void_reason", "is_opening", "attachment_name", "attachment_type"} <= tcols
        assert {"details", "transaction_id"} <= {c["name"] for c in insp.get_columns("audit_log")}
        assert "lock_date" in {c["name"] for c in insp.get_columns("household")}
        assert insp.has_table("transaction_template")
        assert _policies(eng).get("transaction_template") == 1
        command.downgrade(cfg, REV_0006)
        insp = inspect(eng)
        assert not insp.has_table("transaction_template")
        assert "notes" not in {c["name"] for c in insp.get_columns("transaction")}
        command.upgrade(cfg, "head")
    finally:
        eng.dispose()


REV_0007 = "0007_phase1_ledger"
_LEDGER_TABLES = ("household", "project", "account", "transaction", "transaction_line")


def _seed_0007_household(c, *, with_project: bool, openings: dict[str, tuple[str, str, str, bool]]) -> dict:
    """A household with the seeded chart plus extra accounts carrying an ``opening_balance``.

    ``openings`` maps a new code to ``(parent code, name, opening_balance, is_active)``. With a
    project, one posted transaction (Dr 5300 / Cr 1110, 120) is added. Returns
    ``{"household": id, "project": id | None, "codes": {code: account id}}``.
    """
    from app.db.seed import PERSONAL_COA_TEMPLATE

    uid, hid = uuid.uuid4(), uuid.uuid4()
    c.execute(
        text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
        {"i": uid, "s": f"sub-{hid.hex[:8]}"},
    )
    c.execute(
        text("INSERT INTO household (id, name, owner_user_id, base_currency, auth_org_id) VALUES (:i, 'H', :o, 'INR', gen_random_uuid())"),
        {"i": hid, "o": uid},
    )
    rows = [(code, name, t.value, nb.value, parent, "0", True) for code, name, t, nb, parent in PERSONAL_COA_TEMPLATE]
    for code, (parent, name, opening, active) in openings.items():
        ptype = next(r for r in rows if r[0] == parent)
        rows.append((code, name, ptype[2], ptype[3], parent, opening, active))
    codes: dict[str, uuid.UUID] = {}
    for code, name, type_, nb, parent, opening, active in rows:
        codes[code] = uuid.uuid4()
        c.execute(
            text(
                "INSERT INTO account (id, household_id, code, name, type, normal_balance, parent_account_id, "
                "is_active, system_locked, opening_balance) VALUES (:i, :h, :c, :n, :t, :nb, :p, :a, false, :ob)"
            ),
            {"i": codes[code], "h": hid, "c": code, "n": name, "t": type_, "nb": nb,
             "p": codes[parent] if parent else None, "a": active, "ob": opening},
        )
    pid = None
    if with_project:
        pid = uuid.uuid4()
        c.execute(
            text("INSERT INTO project (id, household_id, name, is_archived, sort_order) VALUES (:i, :h, 'Home', false, 0)"),
            {"i": pid, "h": hid},
        )
        tid = uuid.uuid4()
        c.execute(
            text('INSERT INTO "transaction" (id, household_id, project_id, date, currency, status, is_opening) '
                 "VALUES (:i, :h, :p, '2026-03-01', 'INR', 'posted', false)"),
            {"i": tid, "h": hid, "p": pid},
        )
        for n, (code, direction) in enumerate((("5300", "debit"), ("1110", "credit"))):
            c.execute(
                text("INSERT INTO transaction_line (id, transaction_id, account_id, direction, amount, split_mode, "
                     "primary_amount, shadow_amount, sort_order) VALUES (:i, :t, :a, :d, 120, 'none', 120, 0, :s)"),
                {"i": uuid.uuid4(), "t": tid, "a": codes[code], "d": direction, "s": n},
            )
    return {"household": hid, "project": pid, "codes": codes}


def _ledger_balances(eng, household_id) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    """``{account_id: (opening_balance column, net of posted lines on the normal side)}``."""
    with eng.connect() as c:
        rows = c.execute(
            text(
                """
                SELECT a.id, a.opening_balance,
                       COALESCE(SUM(CASE WHEN l.direction::text = a.normal_balance::text
                                         THEN l.primary_amount ELSE -l.primary_amount END)
                                FILTER (WHERE t.id IS NOT NULL), 0)
                FROM account a
                LEFT JOIN transaction_line l ON l.account_id = a.id
                LEFT JOIN "transaction" t
                       ON t.id = l.transaction_id AND t.status = 'posted' AND t.deleted_at IS NULL
                WHERE a.household_id = :h
                GROUP BY a.id, a.opening_balance
                """
            ),
            {"h": household_id},
        ).all()
    return {r[0]: (Decimal(r[1]), Decimal(r[2])) for r in rows}


def _posted_totals(eng, household_id) -> tuple[Decimal, Decimal]:
    with eng.connect() as c:
        d, cr = c.execute(
            text(
                """
                SELECT COALESCE(SUM(l.primary_amount) FILTER (WHERE l.direction = 'debit'), 0),
                       COALESCE(SUM(l.primary_amount) FILTER (WHERE l.direction = 'credit'), 0)
                FROM transaction_line l JOIN "transaction" t ON t.id = l.transaction_id
                WHERE t.household_id = :h AND t.status = 'posted' AND t.deleted_at IS NULL
                """
            ),
            {"h": household_id},
        ).one()
    return Decimal(d), Decimal(cr)


_STANDARD_OPENINGS = {
    "1130": ("1100", "Wallet", "500", True),
    "2110": ("2100", "Visa", "2000", True),  # credit-normal
    "1140": ("1100", "Old Purse", "300", False),  # inactive
}


def _assert_0008_converts(eng, cfg, seeded: dict, *, owner_url: str | None = None) -> None:
    hid, codes = seeded["household"], seeded["codes"]
    before = _ledger_balances(eng, hid)
    expected = {a: ob + net for a, (ob, net) in before.items()}
    equity = codes["3100"]

    if owner_url is not None:
        settings.database_url_sync = owner_url  # db_url fixture's monkeypatch restores it
    command.upgrade(cfg, "head")
    assert _version(eng) == _head()

    after = _ledger_balances(eng, hid)
    assert all(ob == 0 for ob, _ in after.values())
    for account_id, (_, net) in after.items():
        if account_id != equity:
            assert net == expected[account_id], account_id
    # 3100 carries the offsets: Cr 500 (asset), Dr 2000 (liability), Cr 300 (inactive asset).
    assert after[equity][1] == expected[equity] + Decimal("500") - Decimal("2000") + Decimal("300")
    debits, credits = _posted_totals(eng, hid)
    assert debits == credits
    with eng.connect() as c:
        openings = c.execute(
            text('SELECT id, description, project_id, entered_by FROM "transaction" '
                 "WHERE household_id = :h AND is_opening AND status = 'posted'"),
            {"h": hid},
        ).all()
        locked = c.execute(text("SELECT system_locked FROM account WHERE id = :i"), {"i": equity}).scalar_one()
    assert len(openings) == 3
    assert {o.description for o in openings} == {"Opening balance"}
    assert {o.project_id for o in openings} == {seeded["project"]}
    assert {o.entered_by for o in openings} == {None}
    assert locked is True

    command.downgrade(cfg, REV_0007)
    assert _ledger_balances(eng, hid) == before
    with eng.connect() as c:
        n = c.execute(text('SELECT count(*) FROM "transaction" WHERE is_opening')).scalar_one()
        locked = c.execute(text("SELECT system_locked FROM account WHERE id = :i"), {"i": equity}).scalar_one()
    assert n == 0
    assert locked is False


def test_0008_converts_opening_balances(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0007)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            seeded = _seed_0007_household(c, with_project=True, openings=_STANDARD_OPENINGS)
        _assert_0008_converts(eng, cfg, seeded)
        # Re-upgrading after the downgrade converts again, exactly once.
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            n = c.execute(text('SELECT count(*) FROM "transaction" WHERE is_opening')).scalar_one()
        assert n == 3
    finally:
        eng.dispose()


def test_0008_creates_project_when_missing(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0007)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            seeded = _seed_0007_household(
                c,
                with_project=False,
                openings={"1130": ("1100", "Wallet", "750", True), "1140": ("1100", "Overdrawn", "-40", True)},
            )
            # No 3000/3100 at all: the equity account is created top-level.
            hid = seeded["household"]
            c.execute(text("DELETE FROM account WHERE code IN ('3100', '3200') AND household_id = :h"), {"h": hid})
            c.execute(text("DELETE FROM account WHERE code = '3000' AND household_id = :h"), {"h": hid})
        before = _ledger_balances(eng, hid)
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            projects = c.execute(text("SELECT name FROM project WHERE household_id = :h"), {"h": hid}).scalars().all()
            equity = c.execute(
                text("SELECT code, type::text, parent_account_id, system_locked FROM account "
                     "WHERE household_id = :h AND name = 'Opening Balance'"),
                {"h": hid},
            ).one()
            lines = c.execute(
                text("SELECT a.code, l.direction::text, l.primary_amount FROM transaction_line l "
                     'JOIN "transaction" t ON t.id = l.transaction_id JOIN account a ON a.id = l.account_id '
                     "WHERE t.household_id = :h AND t.is_opening ORDER BY a.code, l.direction::text"),
                {"h": hid},
            ).all()
        assert projects == ["Personal"]
        assert equity.code == "3100" and equity.type == "equity"
        assert equity.parent_account_id is None and equity.system_locked is True
        # The negative opening balance flips the sides.
        assert [(code, d, Decimal(a)) for code, d, a in lines] == [
            ("1130", "debit", Decimal("750")),
            ("1140", "credit", Decimal("40")),
            ("3100", "credit", Decimal("750")),
            ("3100", "debit", Decimal("40")),
        ]
        after = _ledger_balances(eng, hid)
        for account_id, (ob, net) in before.items():
            assert after[account_id] == (Decimal("0"), ob + net)
        debits, credits = _posted_totals(eng, hid)
        assert debits == credits

        command.downgrade(cfg, REV_0007)
        assert _ledger_balances(eng, hid) == before
        with eng.connect() as c:
            assert c.execute(text("SELECT count(*) FROM project")).scalar_one() == 0
            assert c.execute(text("SELECT count(*) FROM account WHERE name = 'Opening Balance'")).scalar_one() == 0
    finally:
        eng.dispose()


def test_0008_as_non_superuser_owner(db_url):
    """Production runs 0008 as the non-superuser schema owner under FORCE row-level security."""
    cfg = _cfg()
    command.upgrade(cfg, REV_0007)
    owner = None
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            seeded = _seed_0007_household(c, with_project=True, openings=_STANDARD_OPENINGS)
        owner = _make_non_superuser_owner(eng)
        owner_url = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)
        _assert_0008_converts(eng, cfg, seeded, owner_url=owner_url)
        with eng.connect() as c:
            forced = dict(
                c.execute(
                    text("SELECT relname, relforcerowsecurity FROM pg_class "
                         "WHERE relname = ANY(:t) AND relnamespace = 'public'::regnamespace"),
                    {"t": list(_LEDGER_TABLES)},
                ).all()
            )
        # FORCE is back where the chain put it; transaction_line never had it.
        assert forced == {
            "household": True, "project": True, "account": True, "transaction": True, "transaction_line": False,
        }
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


def test_0008_downgrade_keeps_created_objects_still_in_use(db_url):
    """A created "Personal" project / 3100 that something references survives the downgrade
    (checked over every FK, as the non-superuser owner under FORCE RLS)."""
    cfg = _cfg()
    command.upgrade(cfg, REV_0007)
    owner = None
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            seeded = _seed_0007_household(c, with_project=False, openings={"1130": ("1100", "Wallet", "750", True)})
            hid = seeded["household"]
            c.execute(text("DELETE FROM account WHERE code IN ('3100', '3200', '3000') AND household_id = :h"), {"h": hid})
        owner = _make_non_superuser_owner(eng)
        settings.database_url_sync = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "0034_monthly_plan")  # brings back the (empty) envelope table 0035 drops
        with eng.begin() as c:  # used after the upgrade: a template in Personal, a budget on 3100
            pid = c.execute(text("SELECT id FROM project WHERE household_id = :h"), {"h": hid}).scalar_one()
            equity = c.execute(
                text("SELECT id FROM account WHERE household_id = :h AND name = 'Opening Balance'"), {"h": hid}
            ).scalar_one()
            c.execute(
                text("INSERT INTO transaction_template (id, household_id, project_id, name, lines) "
                     "VALUES (:i, :h, :p, 'T', '[]'::jsonb)"),
                {"i": uuid.uuid4(), "h": hid, "p": pid},
            )
            c.execute(
                text("INSERT INTO category_budget (id, household_id, account_id, period, allocated, carryover_mode, "
                     "hold_for_next_month) VALUES (:i, :h, :a, '2026-10', 0, 'reset', false)"),
                {"i": uuid.uuid4(), "h": hid, "a": equity},
            )
        command.downgrade(cfg, REV_0007)
        with eng.connect() as c:
            assert c.execute(text("SELECT count(*) FROM project WHERE id = :i"), {"i": pid}).scalar_one() == 1
            assert c.execute(text("SELECT count(*) FROM account WHERE id = :i"), {"i": equity}).scalar_one() == 1
            assert c.execute(text("SELECT count(*) FROM transaction_template")).scalar_one() == 1
            assert c.execute(text("SELECT count(*) FROM category_budget")).scalar_one() == 1
            assert c.execute(text('SELECT count(*) FROM "transaction" WHERE is_opening')).scalar_one() == 0
        assert _ledger_balances(eng, hid)[seeded["codes"]["1130"]] == (Decimal("750"), Decimal("0"))
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


REV_0008 = "0008_opening_entries"


def test_0009_up_down_up_backfills_projects_cash_flag_and_catalog(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0008)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            # 0001-0008 create the pre-0009 shape (project.base_currency nullable)
            uid, hid, pid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, 'sub-9', false, true)"),
                {"i": uid},
            )
            c.execute(
                text("INSERT INTO household (id, name, owner_user_id, base_currency, auth_org_id) VALUES (:i, 'H', :o, 'USD', gen_random_uuid())"),
                {"i": hid, "o": uid},
            )
            c.execute(
                text("INSERT INTO project (id, household_id, name, is_archived, sort_order) VALUES (:i, :h, 'P', false, 0)"),
                {"i": pid, "h": hid},
            )
            c.execute(
                text(
                    "INSERT INTO account (id, household_id, code, name, type, normal_balance, is_active, system_locked, opening_balance) "
                    "VALUES (gen_random_uuid(), :h, '1100', 'Cash & Bank', 'asset', 'debit', true, false, 0)"
                ),
                {"h": hid},
            )
        for _ in range(2):
            command.upgrade(cfg, "head")
            with eng.connect() as c:
                assert c.execute(text("SELECT base_currency FROM project")).scalar_one() == "USD"
                assert c.execute(text("SELECT is_cash FROM account WHERE code = '1100'")).scalar_one() is True
                assert c.execute(text("SELECT decimals FROM currency WHERE code = 'GHS'")).scalar_one() == 2
            command.downgrade(cfg, REV_0008)
            assert "project_rate" not in {c["name"] for c in inspect(eng).get_columns("transaction")}
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
    finally:
        eng.dispose()


REV_0026 = "0026_lending_stopped_email"


def _line_rows(eng, household_id) -> dict[uuid.UUID, tuple]:
    """``{line id: (amount, primary_amount, shadow_amount, split_mode)}`` at revision 0026."""
    with eng.connect() as c:
        rows = c.execute(
            text(
                "SELECT l.id, l.amount, l.primary_amount, l.shadow_amount, l.split_mode::text FROM transaction_line l "
                'JOIN "transaction" t ON t.id = l.transaction_id WHERE t.household_id = :h'
            ),
            {"h": household_id},
        ).all()
    return {r[0]: (Decimal(r[1]), Decimal(r[2]), Decimal(r[3]), r[4]) for r in rows}


def _seed_0026_with_split(db_url) -> tuple[dict, uuid.UUID, uuid.UUID]:
    """A household at 0026 (no data key) with a plain entry (120) and a split one (100 = 70 + 30).
    Returns ``(seeded, split line id, plain line id)``."""
    cfg = _cfg()
    command.upgrade(cfg, REV_0007)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            seeded = _seed_0007_household(c, with_project=True, openings={})
        command.upgrade(cfg, REV_0026)
        hid, codes = seeded["household"], seeded["codes"]
        split_id = uuid.uuid4()
        with eng.begin() as c:
            assert c.execute(text("SELECT wrapped_dek FROM household WHERE id = :h"), {"h": hid}).scalar_one() is None
            tid = uuid.uuid4()
            c.execute(
                text('INSERT INTO "transaction" (id, household_id, project_id, date, currency, status, is_opening) '
                     "VALUES (:i, :h, :p, '2026-03-02', 'INR', 'posted', false)"),
                {"i": tid, "h": hid, "p": seeded["project"]},
            )
            for n, (lid, code, direction) in enumerate(((split_id, "5300", "debit"), (uuid.uuid4(), "1110", "credit"))):
                c.execute(
                    text("INSERT INTO transaction_line (id, transaction_id, account_id, direction, amount, split_mode, "
                         "primary_amount, shadow_amount, sort_order) VALUES (:i, :t, :a, :d, 100, 'absolute', 70, 30, :s)"),
                    {"i": lid, "t": tid, "a": codes[code], "d": direction, "s": n},
                )
            plain_id = c.execute(
                text("SELECT l.id FROM transaction_line l JOIN \"transaction\" t ON t.id = l.transaction_id "
                     "WHERE t.household_id = :h AND l.shadow_amount = 0 LIMIT 1"),
                {"h": hid},
            ).scalar_one()
    finally:
        eng.dispose()
    return seeded, split_id, plain_id


def _line_key(eng, household_id):
    from app.core.crypto import unwrap_dek
    from app.services.hidden_amounts import LineKey

    with eng.connect() as c:
        wrapped = c.execute(text("SELECT wrapped_dek FROM household WHERE id = :h"), {"h": household_id}).scalar_one()
    assert wrapped is not None
    return LineKey(household_id=household_id, dek=unwrap_dek(wrapped))


def test_0027_encrypts_and_downgrades(db_url):
    """Run as the non-superuser schema owner under FORCE row-level security, like production."""
    from app.services.hidden_amounts import open_hidden

    seeded, split_id, plain_id = _seed_0026_with_split(db_url)
    hid = seeded["household"]
    cfg = _cfg()
    owner = None
    eng = create_engine(db_url)
    try:
        before = _line_rows(eng, hid)
        assert before[split_id] == (Decimal("100"), Decimal("70"), Decimal("30"), "absolute")
        owner = _make_non_superuser_owner(eng)
        settings.database_url_sync = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)

        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        cols = {c["name"] for c in inspect(eng).get_columns("transaction_line")}
        assert "hidden_enc" in cols and not {"amount", "shadow_amount"} & cols
        key = _line_key(eng, hid)
        with eng.connect() as c:
            stored = dict(c.execute(text("SELECT id, hidden_enc FROM transaction_line")).all())
            checks = {r[0] for r in c.execute(text(
                "SELECT conname FROM pg_constraint WHERE conrelid = 'transaction_line'::regclass AND contype = 'c'"))}
            forced = dict(c.execute(text(
                "SELECT relname, relforcerowsecurity FROM pg_class WHERE relname = ANY(:t) "
                "AND relnamespace = 'public'::regnamespace"), {"t": ["household", "transaction"]}).all())
        assert stored[split_id].startswith("enc1:")
        assert open_hidden(key, split_id, stored[split_id]) == Decimal("30.0000")
        assert stored[plain_id] is None
        assert {f"ck_transaction_line_{n}" for n in ("amounts_non_negative", "hidden_only_when_split")} <= checks
        assert "ck_transaction_line_split_sums_to_amount" not in checks
        assert forced == {"household": True, "transaction": True}
        with pytest.raises(IntegrityError):  # a line without a split cannot carry a hidden part
            with eng.begin() as c:
                c.execute(text("UPDATE transaction_line SET hidden_enc = 'enc1:x' WHERE id = :i"), {"i": plain_id})

        command.downgrade(cfg, REV_0026)
        assert _version(eng) == REV_0026
        assert _line_rows(eng, hid) == before
        cols = {c["name"] for c in inspect(eng).get_columns("transaction_line")}
        assert "hidden_enc" not in cols
        with eng.connect() as c:
            checks = {r[0] for r in c.execute(text(
                "SELECT conname FROM pg_constraint WHERE conrelid = 'transaction_line'::regclass AND contype = 'c'"))}
            assert c.execute(text("SELECT wrapped_dek FROM household WHERE id = :h"), {"h": hid}).scalar_one()
        assert {f"ck_transaction_line_{n}" for n in ("split_sums_to_amount", "amounts_non_negative")} <= checks
        assert "ck_transaction_line_hidden_only_when_split" not in checks

        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        with eng.connect() as c:
            again = c.execute(text("SELECT hidden_enc FROM transaction_line WHERE id = :i"), {"i": split_id}).scalar_one()
        assert open_hidden(_line_key(eng, hid), split_id, again) == Decimal("30.0000")
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


def test_0027_gives_every_org_a_key(db_url):
    seeded, _, _ = _seed_0026_with_split(db_url)
    command.upgrade(_cfg(), "head")
    eng = create_engine(db_url)
    try:
        key = _line_key(eng, seeded["household"])
        assert len(key.dek) == 32
    finally:
        eng.dispose()


def test_0027_refuses_without_master_key(db_url, monkeypatch):
    seeded, _, _ = _seed_0026_with_split(db_url)
    monkeypatch.setattr(settings, "master_key", "")
    with pytest.raises(Exception, match="WW_MASTER_KEY"):
        command.upgrade(_cfg(), "head")
    eng = create_engine(db_url)
    try:
        assert _version(eng) == REV_0026
        cols = {c["name"] for c in inspect(eng).get_columns("transaction_line")}
        assert {"amount", "shadow_amount"} <= cols and "hidden_enc" not in cols
        with eng.connect() as c:
            assert c.execute(text("SELECT wrapped_dek FROM household WHERE id = :h"),
                             {"h": seeded["household"]}).scalar_one() is None
    finally:
        eng.dispose()


def test_0027_refuses_a_master_key_that_does_not_open_stored_keys(db_url, monkeypatch):
    """A working but different WW_MASTER_KEY must stop both directions before any change. Run as
    the non-superuser owner under FORCE row-level security, where ``household`` reads are filtered."""
    import base64

    from app.core.crypto import generate_dek, wrap_dek

    seeded, _, _ = _seed_0026_with_split(db_url)
    hid = seeded["household"]
    cfg = _cfg()
    key_a = settings.master_key
    key_b = base64.b64encode(os.urandom(32)).decode()
    owner = None
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # a second org, without entries, already has a data key wrapped with key A
            uid = uuid.uuid4()
            c.execute(text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) "
                           "VALUES (:i, :s, false, true)"), {"i": uid, "s": f"sub-{uid.hex[:8]}"})
            c.execute(text("INSERT INTO household (id, name, owner_user_id, base_currency, auth_org_id, wrapped_dek) "
                           "VALUES (:i, 'K', :o, 'INR', gen_random_uuid(), :w)"),
                      {"i": uuid.uuid4(), "o": uid, "w": wrap_dek(generate_dek())})
        before = _line_rows(eng, hid)
        owner = _make_non_superuser_owner(eng)
        monkeypatch.setattr(settings, "database_url_sync",
                            make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False))

        monkeypatch.setattr(settings, "master_key", key_b)
        with pytest.raises(Exception, match="WW_MASTER_KEY does not match the stored keys; nothing was changed"):
            command.upgrade(cfg, "head")
        assert _version(eng) == REV_0026
        cols = {c["name"] for c in inspect(eng).get_columns("transaction_line")}
        assert {"amount", "shadow_amount"} <= cols and "hidden_enc" not in cols
        assert _line_rows(eng, hid) == before
        with eng.connect() as c:
            assert c.execute(text("SELECT wrapped_dek FROM household WHERE id = :h"), {"h": hid}).scalar_one() is None
            forced = c.execute(text("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'household' "
                                    "AND relnamespace = 'public'::regnamespace")).scalar_one()
        assert forced is True

        monkeypatch.setattr(settings, "master_key", key_a)
        command.upgrade(cfg, "head")
        monkeypatch.setattr(settings, "master_key", key_b)
        with pytest.raises(Exception, match="WW_MASTER_KEY does not match the stored keys; nothing was changed"):
            command.downgrade(cfg, REV_0026)
        assert _version(eng) == _head()
        cols = {c["name"] for c in inspect(eng).get_columns("transaction_line")}
        assert "hidden_enc" in cols and not {"amount", "shadow_amount"} & cols
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


REV_0027 = "0027_hidden_amounts_at_rest"
REV_0028 = "0028_lending_stops"


def test_0028_keeps_each_stop_under_its_address_and_downgrades(db_url):
    """A stop with its address, a stop from before 0026 (no address: the contact email is used), a
    stop with no address at all (dropped), and no stop."""
    seeded, _, _ = _seed_0026_with_split(db_url)
    hid, codes = seeded["household"], seeded["codes"]
    cfg = _cfg()
    command.upgrade(cfg, REV_0027)
    eng = create_engine(db_url)
    loans = {k: uuid.uuid4() for k in ("addressed", "legacy", "nowhere", "never")}
    rows = {
        "addressed": ("now@x.com", "2026-12-01 10:00+00", "old@x.com"),
        "legacy": ("ravi@x.com", "2026-12-02 10:00+00", None),
        "nowhere": (None, "2026-12-03 10:00+00", None),
        "never": ("asha@x.com", None, None),
    }
    try:
        with eng.begin() as c:
            for key, (email, at, stopped_email) in rows.items():
                c.execute(
                    text("INSERT INTO lending (id, household_id, project_id, account_id, person, currency, lent_on, "
                         "contact_email, stopped_at, stopped_email) "
                         "VALUES (:i, :h, :p, :a, :n, 'INR', '2026-01-01', :e, :t, :s)"),
                    {"i": loans[key], "h": hid, "p": seeded["project"], "a": codes["1110"], "n": key,
                     "e": email, "t": at, "s": stopped_email},
                )
        command.upgrade(cfg, REV_0028)
        with eng.connect() as c:
            stops = dict(c.execute(text("SELECT person, stops FROM lending WHERE household_id = :h"), {"h": hid}).all())
            assert "stopped_at" not in {col["name"] for col in inspect(eng).get_columns("lending")}
        assert set(stops["addressed"]) == {"old@x.com"}
        assert stops["addressed"]["old@x.com"].startswith("2026-12-01T10:00:00")
        assert set(stops["legacy"]) == {"ravi@x.com"}
        assert stops["nowhere"] == {} and stops["never"] == {}

        with eng.begin() as c:   # a second stop on the first loan, for the current address
            c.execute(text("""UPDATE lending SET stops = stops || '{"now@x.com": "2026-12-05T10:00:00+00:00"}'::jsonb
                              WHERE id = :i"""), {"i": loans["addressed"]})
        command.downgrade(cfg, REV_0027)
        with eng.connect() as c:
            back = {r[0]: (r[1], r[2]) for r in c.execute(text(
                "SELECT person, stopped_email, stopped_at FROM lending WHERE household_id = :h"), {"h": hid})}
        assert back["addressed"][0] == "now@x.com"          # the current address wins
        assert back["legacy"][0] == "ravi@x.com" and back["legacy"][1] is not None
        assert back["never"] == (None, None)
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
    finally:
        eng.dispose()


REV_0038 = "0038_statement_layouts"


def _ensure_ww_system(db_url: str) -> None:
    admin = create_engine(make_url(TEST_DB_URL).set(drivername="postgresql+psycopg"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') "
            "THEN CREATE ROLE ww_system NOLOGIN BYPASSRLS; END IF; "
            "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$"))
    admin.dispose()


def test_notification_queue_upgrade_and_downgrade(db_url):
    _ensure_ww_system(db_url)
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        assert insp.has_table("notification")
        with eng.connect() as c:
            assert c.execute(text("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'notification'")).scalar_one()
            privs = {p: c.execute(text(f"SELECT has_table_privilege('ww_system', 'notification', '{p}')")).scalar_one()
                     for p in ("SELECT", "INSERT", "UPDATE", "DELETE")}
        assert privs == {"SELECT": True, "INSERT": False, "UPDATE": False, "DELETE": False}
        cols = {c["name"] for c in insp.get_columns("app_user")}
        assert {"whatsapp_number", "whatsapp_opt_in_at", "todo_alert_email", "todo_alert_whatsapp"} <= cols
        command.downgrade(cfg, REV_0038)
        insp = inspect(eng)
        assert not insp.has_table("notification")
        cols = {c["name"] for c in insp.get_columns("app_user")}
        assert not {"whatsapp_number", "whatsapp_opt_in_at", "todo_alert_email", "todo_alert_whatsapp"} & cols
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
    finally:
        eng.dispose()


REV_0039 = "0039_notification_queue"
REV_0040 = "0040_lending_history_to_queue"


def test_lending_history_copied_on_upgrade_and_back_on_downgrade(db_url):
    """Automatic reminders already sent or failed become queue history (never waiting); prepared ones stay
    where they are; on the way back, what the queue sent since is copied back so the old sender skips it."""
    _ensure_ww_system(db_url)
    seeded, _, _ = _seed_0026_with_split(db_url)
    hid, codes = seeded["household"], seeded["codes"]
    cfg = _cfg()
    command.upgrade(cfg, REV_0039)
    eng = create_engine(db_url)
    lid = uuid.uuid4()
    owner = None
    try:
        with eng.begin() as c:
            c.execute(text("INSERT INTO lending (id, household_id, project_id, account_id, person, currency, lent_on, due_on, "
                           "contact_email, reminder_mode) VALUES (:i, :h, :p, :a, 'Ravi', 'INR', '2026-01-01', '2026-12-20', "
                           "'ravi@example.com', 'auto')"),
                      {"i": lid, "h": hid, "p": seeded["project"], "a": codes["1110"]})
            for how, stage, n, status, err in (("auto", "before", None, "sent", None), ("auto", "overdue", 1, "failed", "550 ravi@example.com refused"),
                                               ("manual", "due", None, "prepared", None)):
                c.execute(text("INSERT INTO lending_reminder (id, household_id, lending_id, channel, how, stage, overdue_number, "
                               "status, error, for_due_on, created_at) VALUES (gen_random_uuid(), :h, :l, 'email', :how, :st, :n, "
                               ":s, :e, '2026-12-20', '2026-12-17 04:00+00')"),
                          {"h": hid, "l": lid, "how": how, "st": stage, "n": n, "s": status, "e": err})
        owner = _make_non_superuser_owner(eng)
        settings.database_url_sync = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)
        command.upgrade(cfg, REV_0040)
        with eng.connect() as c:
            rows = c.execute(text("SELECT kind, subject_id, dedupe_key, stage, stage_number, for_date, status, attempts, "
                                  "last_error, sent_at IS NOT NULL, user_id, to_address FROM notification ORDER BY stage")).all()
            forced = c.execute(text("SELECT relname, relforcerowsecurity FROM pg_class WHERE relname IN "
                                    "('notification', 'lending_reminder', 'lending')")).all()
            kept = c.execute(text("SELECT count(*) FROM lending_reminder")).scalar_one()
        assert [tuple(r) for r in rows] == [
            ("lending_reminder", lid, f"lending:{lid}:2026-12-20:before:0:email", "before", None, __import__("datetime").date(2026, 12, 20),
             "sent", 1, None, True, None, None),
            ("lending_reminder", lid, f"lending:{lid}:2026-12-20:overdue:1:email", "overdue", 1, __import__("datetime").date(2026, 12, 20),
             "failed", 1, None, False, None, None),  # old error text could quote the address: not copied
        ]
        assert dict(forced) == {"notification": True, "lending_reminder": True, "lending": True}
        assert kept == 3  # the old rows stay as they were
        assert "ravi@example.com" not in str([tuple(r) for r in rows])

        with eng.begin() as c:  # the queue sends the "due" stage after the upgrade
            c.execute(text("ALTER TABLE notification NO FORCE ROW LEVEL SECURITY"))
            c.execute(text("INSERT INTO notification (id, household_id, kind, subject_id, channel, dedupe_key, for_date, stage, "
                           "send_at, status, attempts, sent_at) VALUES (gen_random_uuid(), :h, 'lending_reminder', :l, 'email', "
                           ":k, '2026-12-20', 'due', '2026-12-20 04:00+00', 'sent', 1, '2026-12-20 04:00+00')"),
                      {"h": hid, "l": lid, "k": f"lending:{lid}:2026-12-20:due:0:email"})
            c.execute(text("ALTER TABLE notification FORCE ROW LEVEL SECURITY"))
        command.downgrade(cfg, REV_0039)
        with eng.connect() as c:
            left = c.execute(text("SELECT count(*) FROM notification WHERE kind = 'lending_reminder'")).scalar_one()
            auto = c.execute(text("SELECT stage, coalesce(overdue_number, 0), status FROM lending_reminder WHERE how = 'auto' "
                                  "ORDER BY stage")).all()
            forced = c.execute(text("SELECT relname, relforcerowsecurity FROM pg_class WHERE relname IN "
                                    "('notification', 'lending_reminder', 'lending')")).all()
        assert left == 0
        assert [tuple(r) for r in auto] == [("before", 0, "sent"), ("due", 0, "sent"), ("overdue", 1, "failed")]
        assert dict(forced) == {"notification": True, "lending_reminder": True, "lending": True}
        command.upgrade(cfg, REV_0040)
        assert _version(eng) == REV_0040
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


REV_0041 = "0041_subscription_alerts"


def test_subscription_alerts_upgrade_and_downgrade(db_url):
    _ensure_ww_system(db_url)
    cfg = _cfg()
    command.upgrade(cfg, REV_0041)
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        assert "assignee_id" in {c["name"] for c in insp.get_columns("recurring_entry")}
        fks = [fk for fk in insp.get_foreign_keys("recurring_entry") if fk["constrained_columns"] == ["assignee_id"]]
        assert fks and fks[0]["referred_table"] == "app_user" and fks[0]["options"].get("ondelete") == "SET NULL"
        cols = {c["name"]: c for c in insp.get_columns("app_user")}
        assert {"subscription_alert_email", "subscription_alert_whatsapp"} <= cols.keys()
        assert not cols["subscription_alert_email"]["nullable"]
        command.downgrade(cfg, REV_0040)
        insp = inspect(eng)
        assert "assignee_id" not in {c["name"] for c in insp.get_columns("recurring_entry")}
        assert not {"subscription_alert_email", "subscription_alert_whatsapp"} & {c["name"] for c in insp.get_columns("app_user")}
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
    finally:
        eng.dispose()


REV_0042 = "0042_debt_reminders"
LOAN_COLS = "person, reminder_mode, contact_email, contact_phone, stops, borrower_link_version, whatsapp_consent_at"


def _ensure_ww_app(db_url: str) -> None:
    admin = create_engine(make_url(TEST_DB_URL).set(drivername="postgresql+psycopg"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') "
            "THEN CREATE ROLE ww_app NOSUPERUSER NOBYPASSRLS; END IF; "
            "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$"))
    admin.dispose()


def _seed_loans_0041(db_url: str, loans: dict[str, dict]) -> tuple[dict, dict[str, uuid.UUID]]:
    """A household at 0041 with one loan per entry of ``loans`` (each on its own receivable account):
    ``{key: {column: value}}``; a ``finished`` key also gets overdue stages 1-6 sent for its due date."""
    seeded, _, _ = _seed_0026_with_split(db_url)
    hid, codes = seeded["household"], seeded["codes"]
    command.upgrade(_cfg(), REV_0041)
    accounts = sorted(codes.values())
    ids = {k: uuid.uuid4() for k in loans}
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            creator = c.execute(text("SELECT owner_user_id FROM household WHERE id = :h"), {"h": hid}).scalar_one()
            for n, (key, cols) in enumerate(loans.items()):
                cols = {"due_on": "2026-06-01", "reminder_mode": "manual", **cols}
                names = ", ".join(cols)
                values = ", ".join(f"CAST(:{k} AS jsonb)" if k == "stops" else f":{k}" for k in cols)
                c.execute(text(f"INSERT INTO lending (id, household_id, project_id, account_id, person, currency, lent_on, "
                               f"created_by, {names}) VALUES (:i, :h, :p, :a, :n, 'INR', '2026-01-01', :u, {values})"),
                          {"i": ids[key], "h": hid, "p": seeded["project"], "a": accounts[n], "n": key, "u": creator, **cols})
                if key == "finished":
                    for stage_number in range(1, 7):
                        c.execute(text(
                            "INSERT INTO notification (id, household_id, kind, subject_id, channel, dedupe_key, for_date, "
                            "stage, stage_number, send_at, status, attempts, sent_at) VALUES (gen_random_uuid(), :h, "
                            "'lending_reminder', :l, 'email', :k, :d, 'overdue', :s, '2026-07-01 04:00+00', 'sent', 1, "
                            "'2026-07-01 04:00+00')"),
                            {"h": hid, "l": ids[key], "k": f"lending:{ids[key]}:{cols['due_on']}:overdue:{stage_number}:email",
                             "d": cols["due_on"], "s": stage_number})
    finally:
        eng.dispose()
    return seeded, ids


def _loan_rows(eng, hid) -> dict[str, tuple]:
    with eng.connect() as c:
        return {r[0]: tuple(r[1:]) for r in c.execute(
            text(f"SELECT {LOAN_COLS} FROM lending WHERE household_id = :h"), {"h": hid})}


def test_debt_reminders_upgrade_and_downgrade(db_url):
    """Loans with a contact or automatic reminders get a setup on their account (switched on for automatic
    ones) holding the loan's contacts; a loan whose six overdue reminders all went out moves over ended;
    downgrade puts every value back."""
    import datetime as dt

    _ensure_ww_system(db_url)
    _ensure_ww_app(db_url)
    seeded, ids = _seed_loans_0041(db_url, {
        "auto": {"reminder_mode": "auto", "due_on": (dt.date.today() - dt.timedelta(days=10)).isoformat(),
                 "contact_email": "ravi@example.com", "contact_phone": "+919800000001",
                 "whatsapp_consent_at": "2026-11-02 10:00+00", "borrower_link_version": 3,
                 "stops": '{"old@example.com": "2026-10-01T10:00:00+00:00"}'},
        "manual": {"contact_email": "asha@example.com"},
        "off": {"reminder_mode": "off"},
        "finished": {"reminder_mode": "auto", "contact_email": "dev@example.com", "due_on": "2026-05-01"},
    })
    hid = seeded["household"]
    cfg = _cfg()
    eng = create_engine(db_url)
    owner = None
    try:
        before = _loan_rows(eng, hid)
        owner = _make_non_superuser_owner(eng)
        settings.database_url_sync = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)
        command.upgrade(cfg, REV_0042)
        assert _version(eng) == REV_0042
        with eng.connect() as c:
            debtors = {r[0]: r for r in c.execute(text(
                "SELECT l.person, d.name, d.enabled, d.email, d.phone, d.whatsapp_consent_at, d.stops, d.link_version, "
                "d.ended_for, d.ended_noted, d.set_up_by = l.created_by, d.household_id = l.household_id "
                "FROM debtor d JOIN lending l ON l.account_id = d.account_id")).all()}
            modes = dict(c.execute(text("SELECT person, reminder_mode FROM lending")).all())
            forced = dict(c.execute(text("SELECT relname, relforcerowsecurity FROM pg_class WHERE relname IN "
                                         "('debtor', 'debt_reminder_settings', 'lending')")).all())
            privs = {(role, t, p): c.execute(text(f"SELECT has_table_privilege('{role}', '{t}', '{p}')")).scalar_one()
                     for role in ("ww_app", "ww_system") for t in ("debtor", "debt_reminder_settings")
                     for p in ("SELECT", "INSERT", "UPDATE", "DELETE")}
            policies = _policies(eng)
        lending_cols = {col["name"] for col in inspect(eng).get_columns("lending")}

        assert set(debtors) == {"auto", "manual", "finished"}
        auto = debtors["auto"]
        assert auto[1:8] == ("auto", True, "ravi@example.com", "+919800000001",
                             dt.datetime(2026, 11, 2, 10, tzinfo=dt.UTC), {"old@example.com": "2026-10-01T10:00:00+00:00"}, 3)
        assert auto[8:] == (None, False, True, True)
        assert debtors["manual"][2] is False and debtors["manual"][3] == "asha@example.com"
        assert debtors["finished"][2] is True and debtors["finished"][8:10] == (dt.date(2026, 5, 1), True)
        assert modes == {"auto": "manual", "manual": "manual", "off": "off", "finished": "manual"}
        assert forced == {"debtor": True, "debt_reminder_settings": True, "lending": True}
        assert policies.get("debtor") == 1 and policies.get("debt_reminder_settings") == 1
        assert all(privs[("ww_app", t, p)] for t in ("debtor", "debt_reminder_settings")
                   for p in ("SELECT", "INSERT", "UPDATE", "DELETE"))
        assert {k[1:]: v for k, v in privs.items() if k[0] == "ww_system"} == {
            (t, p): p == "SELECT" for t in ("debtor", "debt_reminder_settings") for p in ("SELECT", "INSERT", "UPDATE", "DELETE")}
        assert not {"contact_phone", "contact_email", "stops", "borrower_link_version", "whatsapp_consent_at"} & lending_cols

        command.downgrade(cfg, REV_0041)
        assert _version(eng) == REV_0041
        assert _loan_rows(eng, hid) == before
        insp = inspect(eng)
        assert not insp.has_table("debtor") and not insp.has_table("debt_reminder_settings")
        with eng.connect() as c:
            assert c.execute(text("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'lending'")).scalar_one()
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
    finally:
        eng.dispose()
        _drop_db_and_owner(db_url, owner)


def test_finished_loans_move_over_ended(db_url):
    """A loan whose six overdue reminders all went out stays quiet: ended for its due date, and already
    noted so no morning note goes for an ending from before the upgrade."""
    import datetime as dt

    _ensure_ww_system(db_url)
    _ensure_ww_app(db_url)
    seeded, ids = _seed_loans_0041(db_url, {
        "finished": {"reminder_mode": "auto", "contact_email": "dev@example.com", "due_on": "2026-05-01"},
    })
    cfg = _cfg()
    command.upgrade(cfg, REV_0042)
    eng = create_engine(db_url)
    try:
        with eng.connect() as c:
            rows = c.execute(text("SELECT enabled, ended_for, ended_noted, hold_level, raised_level, paused_until "
                                  "FROM debtor")).all()
        assert [tuple(r) for r in rows] == [(True, dt.date(2026, 5, 1), True, None, None, None)]
    finally:
        eng.dispose()


def test_auto_loans_past_the_old_schedule_move_over_ended(db_url):
    """The old schedule's last stage runs until 7 * (6 + 1) = 49 days after the due date. An automatic loan
    already past that window comes over ended (whatever its history), so a debtor the old sender had gone
    quiet on is not woken up; one still inside the window carries on."""
    import datetime as dt

    _ensure_ww_system(db_url)
    _ensure_ww_app(db_url)
    today = dt.date.today()
    past, inside = today - dt.timedelta(days=60), today - dt.timedelta(days=20)
    seeded, ids = _seed_loans_0041(db_url, {
        "dormant": {"reminder_mode": "auto", "contact_email": "old@example.com", "due_on": past.isoformat()},
        "running": {"reminder_mode": "auto", "contact_email": "new@example.com", "due_on": inside.isoformat()},
    })
    command.upgrade(_cfg(), REV_0042)
    eng = create_engine(db_url)
    try:
        with eng.connect() as c:
            rows = {r[0]: tuple(r[1:]) for r in c.execute(text(
                "SELECT d.name, d.enabled, d.ended_for, d.ended_noted FROM debtor d"))}
        assert rows == {"dormant": (True, past, True), "running": (True, None, False)}
    finally:
        eng.dispose()


def test_loan_with_only_a_stop_keeps_it(db_url):
    """A loan whose email was cleared but that kept a stop still gets a setup holding that stop, so
    adding the address back never wakes reminders up; downgrade puts the loan back as it was."""
    _ensure_ww_system(db_url)
    _ensure_ww_app(db_url)
    seeded, ids = _seed_loans_0041(db_url, {
        "stopped": {"borrower_link_version": 2, "stops": '{"gone@example.com": "2026-10-01T10:00:00+00:00"}'},
        "plain": {},
    })
    hid = seeded["household"]
    cfg = _cfg()
    eng = create_engine(db_url)
    try:
        before = _loan_rows(eng, hid)
        command.upgrade(cfg, REV_0042)
        with eng.connect() as c:
            rows = {r[0]: tuple(r[1:]) for r in c.execute(text(
                "SELECT d.name, d.enabled, d.email, d.phone, d.stops, d.link_version FROM debtor d"))}
        assert rows == {"stopped": (False, None, None, {"gone@example.com": "2026-10-01T10:00:00+00:00"}, 2)}
        command.downgrade(cfg, REV_0041)
        assert _loan_rows(eng, hid) == before
    finally:
        eng.dispose()


REV_0043 = "0043_notification_centre"


def test_notification_centre_tables_and_downgrade(db_url):
    """0043 adds announcements, read records, the in-app channel and the person's switches; downgrade
    removes them (dropping in-app rows first so the old channel check can return)."""
    _ensure_ww_system(db_url)
    _ensure_ww_app(db_url)
    cfg = _cfg()
    command.upgrade(cfg, REV_0043)
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        assert insp.has_table("announcement") and insp.has_table("announcement_read")
        assert "read_at" in {c["name"] for c in insp.get_columns("notification")}
        user_cols = {c["name"] for c in insp.get_columns("app_user")}
        assert {"todo_alert_inapp", "subscription_alert_inapp", "promo_off_at"} <= user_cols
        pol = _policies(eng)
        assert "announcement" not in pol and "announcement_read" not in pol
        with eng.connect() as c:
            grants = {r[0] for r in c.execute(text(
                "SELECT privilege_type FROM information_schema.role_table_grants "
                "WHERE grantee = 'ww_app' AND table_name = 'announcement_read'"))}
        assert {"SELECT", "INSERT", "UPDATE", "DELETE"} <= grants
        command.downgrade(cfg, REV_0042)
        insp = inspect(eng)
        assert not insp.has_table("announcement") and not insp.has_table("announcement_read")
        assert "read_at" not in {c["name"] for c in insp.get_columns("notification")}
        assert "promo_off_at" not in {c["name"] for c in insp.get_columns("app_user")}
        command.upgrade(cfg, "head")
    finally:
        eng.dispose()


def test_production_system_grants_match_the_migrations(db_url):
    """tests/integration/system_role.py copies what ww_system may touch; it must stay what the migrations grant."""
    from tests.integration.system_role import GRANTED_AT_SERVER_SETUP, PRODUCTION_SYSTEM_GRANTS

    _ensure_ww_system(db_url)
    command.upgrade(_cfg(), "head")
    eng = create_engine(db_url)
    try:
        with eng.connect() as c:
            rows = c.execute(text(
                "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                "WHERE grantee = 'ww_system' AND table_schema = 'public'")).all()
    finally:
        eng.dispose()
    granted: dict[str, set[str]] = {}
    for table, privilege in rows:
        granted.setdefault(table, set()).add(privilege)
    assert granted == {t: set(p) for t, p in PRODUCTION_SYSTEM_GRANTS.items() if t not in GRANTED_AT_SERVER_SETUP}