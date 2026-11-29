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
    for t in NEW_TABLES:
        assert insp.has_table(t), t
    assert {"carryover_mode", "rule_stage"} <= _enums(eng)
    cols = {c["name"]: c for c in insp.get_columns("account")}
    assert not cols["opening_balance"]["nullable"]
    pcol = {c["name"]: c for c in insp.get_columns("transaction")}["payee_id"]
    assert pcol["nullable"]
    pol = _policies(eng)
    for t in RLS_TABLES:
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
                                         THEN l.amount ELSE -l.amount END)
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
                SELECT COALESCE(SUM(l.amount) FILTER (WHERE l.direction = 'debit'), 0),
                       COALESCE(SUM(l.amount) FILTER (WHERE l.direction = 'credit'), 0)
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
                text("SELECT a.code, l.direction::text, l.amount FROM transaction_line l "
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
