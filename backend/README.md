# WorthWise — Backend (FastAPI)

Multi-project personal finance API. Identity is delegated to **authYantra** (OIDC); this service
owns projects, the shared chart of accounts, double-entry transactions (with the **primary /
shadow** amount split), instruments, vault, budgets and reports.

See `../WORTHWISE.MD` for the full architecture document.

## Status

Phase 0 + Phase 1 core scaffold:

- authYantra JWT verification (JWKS) and JIT user provisioning
- Households (tenant), projects, shared chart of accounts (template-seeded)
- Double-entry transactions with the primary/shadow split + permission-gated redaction
- Postgres Row-Level Security session plumbing
- Envelope-encryption helper for sensitive fields

> Terminology: the per-transaction amount split is modelled as **`primary_amount`** (visible to
> everyone with access) and **`shadow_amount`** (gated behind `transaction.view_shadow` +
> `can_view_shadow`). `amount = primary_amount + shadow_amount` is enforced by a DB constraint.

## Quickstart

```bash
cd backend
cp .env.example .env          # fill in DATABASE_URL, OIDC_*, MASTER_KEY
uv sync --extra dev           # create venv + install deps

# generate a master key
python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"

# run migrations (needs Postgres)
uv run alembic upgrade head

# run the API
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000/docs for the OpenAPI UI, and http://localhost:8000/health for liveness.

## ⚠️ Row-Level Security requires a non-superuser DB role

Postgres **bypasses RLS for superusers and roles with `BYPASSRLS`** — even with
`FORCE ROW LEVEL SECURITY`. The default `postgres`/compose `worthwise` role is a superuser, so the
app **must connect as a dedicated non-superuser role** in any real deployment, or tenant isolation
silently does nothing. Create one like:

```sql
CREATE ROLE ww_app LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO ww_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ww_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ww_app;
```

then point `WW_DATABASE_URL` at `ww_app`. The integration test (`tests/integration`) creates this
role and asserts cross-household isolation actually holds under it.

## Tests

```bash
uv run pytest                       # unit tests (split math, balance, redaction) — no DB needed

# integration tests (RLS isolation, seeded COA, end-to-end split) against a throwaway Postgres:
docker run -d --name ww-pg -e POSTGRES_USER=worthwise -e POSTGRES_PASSWORD=worthwise \
  -e POSTGRES_DB=worthwise -p 5442:5432 postgres:16-alpine
WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@localhost:5442/worthwise \
  uv run pytest tests/integration -q
```

The schema (tables, RLS, `ww_app` grants) is built once per test process and each test then just
truncates the tables, so the suite no longer rebuilds the database for every test. To run it in
parallel, install the dev extras and give pytest-xdist the same base URL; each worker creates and
uses its own database next to it (`<name>_gw0`, `<name>_gw1`, ...), so use a dedicated database name:

```bash
WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@localhost:5442/ww_test \
  uv run --extra dev --with "psycopg[binary]" pytest tests/integration -q -n 4
```

## Layout

```
app/
├── main.py            # FastAPI app, middleware, router mount
├── core/              # config, db/RLS session, crypto, security (JWKS)
├── db/                # declarative base, mixins, COA seed data
├── models/            # SQLAlchemy 2.0 ORM models
├── schemas/           # Pydantic v2 DTOs (with shadow redaction)
├── services/          # provisioning, ledger (double-entry + split)
└── api/v1/            # routers
```
