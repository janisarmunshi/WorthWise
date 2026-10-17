# Running WorthWise locally (no Docker)

Full stack = **FastAPI backend** + **React frontend**, both native.

## Prerequisites
- **Python 3.12** (`python --version`)
- **PostgreSQL 17** running locally (service `postgresql-x64-17`); know your `postgres` superuser password
- **Node.js 18+** (`node -v`) for the frontend
- `psql` is at `C:\Program Files\PostgreSQL\17\bin\psql.exe` (add to PATH or use the full path)

---

## 1) Backend  (`wothWise/backend`)

### One-time setup
```bash
cd wothWise/backend

# a) Python venv + dependencies
python -m venv .venv
.venv\Scripts\activate                      # PowerShell/CMD
# (Git Bash: source .venv/Scripts/activate)
pip install -r requirements.txt             # pinned deps
pip install -e .                            # install the app package itself

# b) Create the database + a NON-superuser role (RLS needs non-superuser)
#    Enter the postgres password when prompted (or set PGPASSWORD).
psql -U postgres -h 127.0.0.1 -c "CREATE ROLE worthwise LOGIN PASSWORD 'worthwise';"
psql -U postgres -h 127.0.0.1 -c "CREATE DATABASE worthwise OWNER worthwise;"
psql -U postgres -h 127.0.0.1 -d worthwise -c "ALTER SCHEMA public OWNER TO worthwise;"

# c) .env already exists (WW_ENV=development, WW_DATABASE_URL→worthwise role,
#    WW_MASTER_KEY set). If missing, copy .env.example and fill those in.

# d) Create tables + RLS policies (also re-run after model changes)
python -m scripts.dev_bootstrap
```

> `dev_bootstrap` creates tables straight from the SQLAlchemy models — fastest path for local
> dev. A real Alembic migration chain now exists too (`migrations/versions/0001_foundation_baseline.py`);
> to exercise that path instead, run `alembic upgrade head` (needs `WW_DATABASE_URL_SYNC` in `.env`).

### Run it (day-to-day)
```bash
cd wothWise/backend
.venv\Scripts\activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8011 --reload
```
- API:      http://127.0.0.1:8011
- Swagger:  http://127.0.0.1:8011/docs
- Health:   http://127.0.0.1:8011/health

> **Local auth:** there is no authYantra locally. A dev bypass is enabled when
> `WW_ENV=development`: send `Authorization: Bearer dev:<name>:<name>@example.com`.
> The frontend does this for you.

---

## 2) Frontend  (`wothWise/frontend`)

> Node projects use **`package.json`** (+ `package-lock.json`) as their requirements
> manifest — there is no `requirements.txt` for JS. `npm install` reads them.

### One-time
```bash
cd wothWise/frontend
npm install
```

### Run it
```bash
cd wothWise/frontend
npm run dev
```
- App: http://localhost:5175  (Vite dev server; proxies `/api` → the backend on :8011)

Open the app, "sign in" with a name like **alice** (or **bob** to see tenant
isolation), pick/create a household, then use the **Transactions** and
**Accounts** tabs.

---

## 3) Tests  (`wothWise/backend`)
```bash
cd wothWise/backend
.venv\Scripts\activate

# unit tests (split math, balance, redaction) — no DB needed
pytest

# integration tests (RLS isolation, seeded COA) — need a throwaway Postgres, e.g.:
#   docker run -d --name ww-pg -e POSTGRES_USER=worthwise -e POSTGRES_PASSWORD=worthwise \
#     -e POSTGRES_DB=worthwise -p 5442:5432 postgres:16-alpine
$env:WW_TEST_DATABASE_URL = "postgresql+asyncpg://worthwise:worthwise@localhost:5442/worthwise"   # PowerShell
pytest tests/integration -q
```

---

## Ports
| Component | URL |
|----------|-----|
| Backend (FastAPI) | http://127.0.0.1:8011 |
| Frontend (Vite)   | http://localhost:5175 |
| PostgreSQL 17     | 127.0.0.1:5432 (db `worthwise`) |

## Troubleshooting
- **`cors_origins` SettingsError** — `WW_CORS_ORIGINS` in `.env` must be a JSON array, e.g. `["http://localhost:5175"]`.
- **RLS "not a member" / insert errors** — ensure the app role is **not** a superuser (superusers bypass RLS, hiding bugs). Re-run `python -m scripts.dev_bootstrap`.
- **Frontend can't reach API** — confirm the backend is on **:8011** (the Vite proxy target in `vite.config.ts`).
