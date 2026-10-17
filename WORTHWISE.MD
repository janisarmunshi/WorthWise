# WorthWise — Architecture & Design Document

**Product:** WorthWise — a multi-project personal finance management SaaS
**Prepared for:** Janisar
**Date:** 30 June 2026
**Status:** Draft v1 (fresh design; supersedes the earlier WorthWise client script)

---

## 1. Executive Summary

WorthWise is a SaaS that lets an individual (and their invited family/collaborators)
manage net worth and cash flow across **multiple projects** — each project being an
isolated ledger — while still seeing a **consolidated view** across projects. It supports
multi-currency accounting with dated exchange rates, a **shared chart of accounts**, an
authorization-gated **primary / shadow split** on every transaction, rich **instrument
tracking** (loans, subscriptions, VPS, domains, assets, investments, bank accounts), an
encrypted **secrets vault**, **budgets**, and a reporting suite.

Authentication is **not** rebuilt inside WorthWise. The existing **authYantra** service is a
production-grade OpenID Connect (OIDC) Identity Provider, and WorthWise is already registered
there as an OAuth2 client. WorthWise consumes it via **Authorization Code + PKCE**. A small set
of additive enhancements to authYantra (phone/OTP login, Instagram provider) covers the
remaining registration requirements.

**Stack:** FastAPI + PostgreSQL (backend), React + TypeScript (frontend), authYantra (identity).

---

## 2. Goals & Non-Goals

### Goals
- Multiple isolated **projects**; transactions belong to exactly one project.
- **Consolidated** reporting across any selection of projects.
- **Shared chart of accounts** so cross-project consolidation is apples-to-apples.
- Per-transaction **primary/shadow split** (by % or absolute), with the shadow
  portion hidden from unauthorized users.
- **Multi-currency** transactions with dated FX rates; report in default or transaction currency.
- **Instruments** with nature-specific fields (loan, subscription, VPS, domain, asset, investment, bank account, …).
- Encrypted **vault** for credentials and secure notes.
- **Budgets** allocated to projects.
- **Family / invitation** sharing and **role-based + transaction-level** permissions.
- Fast, keyboard-friendly **data entry** (Enter-acts-as-Tab), contextual **help (i) icons**.
- Modern, vibrant-but-restrained, fully **responsive** UI.
- **Security-first**: encryption at rest for sensitive fields, least-privilege access.

### Non-Goals (v1)
- Bank-feed aggregation / open-banking imports (planned later; manual + CSV import in v1).
- Tax filing or jurisdiction-specific compliance automation.
- Rebuilding identity, MFA, or social login inside WorthWise (delegated to authYantra).

---

## 3. System Architecture

```
                         ┌──────────────────────────┐
                         │        Browser (SPA)      │
                         │   React + TS + Vite        │
                         └─────────────┬─────────────┘
                                       │ HTTPS (Bearer access token)
                                       ▼
          OAuth2 Authorization Code + PKCE        ┌──────────────────────┐
   ┌──────────────────────────────────────────►  │     authYantra       │
   │  (login / consent / token / userinfo / jwks) │  OIDC Identity Provider │
   │                                              │  FastAPI + Postgres   │
   │                                              └──────────────────────┘
   │                                                       ▲
   ▼                                                       │ JWKS (verify JWT)
┌──────────────────────────┐   asyncpg / SQLAlchemy   ┌────┴──────────────┐
│   WorthWise API (FastAPI) │ ───────────────────────► │ WorthWise Postgres │
│  - projects / ledger      │                          │  (app data, vault) │
│  - instruments / vault    │                          └───────────────────┘
│  - budgets / reports      │
└──────────────────────────┘
        │
        ├── Redis (cache, rate-limit, OTP/session state, FX cache)
        └── Object storage (S3-compatible) for attachments/receipts
```

**Key decisions**

- **Separation of identity and application.** authYantra owns *who you are*; WorthWise owns
  *what you can do with your money*. WorthWise verifies authYantra-issued JWTs against the
  published JWKS and maps the subject (`sub`) to a local `app_user` record on first login
  (just-in-time provisioning).
- **Stateless API auth.** Every WorthWise API call carries a short-lived access token. WorthWise
  validates signature, `iss`, `aud` (its client_id), and expiry locally — no per-request call to
  authYantra.
- **PKCE public client** for the SPA (no client secret in the browser). The token exchange happens
  via a thin backend-for-frontend (BFF) endpoint so refresh tokens never touch JavaScript.

---

## 4. Identity & authYantra Integration

### 4.1 What authYantra already provides (verified in the repo)
- Full OIDC surface: `/.well-known/openid-configuration`, `/.well-known/jwks.json`,
  `/oauth/authorize`, `/oauth/token`, `/oauth/userinfo`, `/oauth/introspect`, `/oauth/revoke`.
- Local email + password registration/login, password reset.
- Social login: **Google** (PKCE), and a generic provider service for **Facebook (Meta)**,
  **LinkedIn**, **GitHub**; plus **Microsoft Entra ID** SSO.
- **TOTP MFA**, account lockout, manual block, rate limiting, audit logging.
- Multi-tenant org / app / endpoint / role / permission / catalog model.
- An encrypted vault for provider secrets (`crypto_service`).
- WorthWise is **already registered** as a client (`client_aHGnlanlnPqoWo1exjQlXA`,
  redirect `https://worthwise.marketyantra.com/callback`).

### 4.2 Enhancements required in authYantra
These are **additive** and backward-compatible.

1. **Mobile-number registration & login (OTP).**
   - Add to `users`: `phone` (E.164, unique, nullable), `phone_verified` (bool).
   - New flow + tables: `phone_otp_challenges` (hashed code, purpose, attempts, expires_at,
     send-rate metadata). Reuse the existing rate limiter.
   - Endpoints: `POST /auth/phone/start` (send OTP via SMS provider — Twilio/MSG91/AWS SNS,
     pluggable like the social providers), `POST /auth/phone/verify` (verify + issue tokens or
     link to current account).
   - Allow phone as a first-class identifier alongside email so a user can register/login with
     **either** without a password.

2. **Instagram login.** Instagram Basic Display is deprecated; use **Instagram via Facebook
   Login (Meta)** — add an `"instagram"` entry to the existing `PROVIDERS` dict in
   `social_auth_service.py` (same authorization-code + userinfo pattern already used for
   Facebook). No schema change needed; `social_connections.provider = 'instagram'`.

3. **Standard OIDC claims for WorthWise.** Ensure the ID/access token includes `sub`, `email`,
   `email_verified`, `phone_number`, `name`, `picture`. WorthWise keys its local user on `sub`.

> Recommendation: keep **all** auth concerns (MFA, social, lockout, password policy) in
> authYantra. WorthWise should never store passwords or social tokens.

### 4.3 Login sequence (SPA)

```
User clicks "Login" 
  → SPA generates PKCE verifier/challenge, redirects to authYantra /oauth/authorize
  → User authenticates (email | phone OTP | Google | Facebook | Instagram | …)
  → authYantra redirects back to WorthWise BFF /callback?code=…
  → BFF exchanges code+verifier at /oauth/token  → access + refresh + id tokens
  → BFF sets httpOnly, Secure, SameSite cookie (session) holding refresh token server-side
  → SPA receives short-lived access token in memory; calls WorthWise API with Bearer
  → On 401, SPA calls BFF /refresh → new access token
```

---

## 5. Core Domain Model

This section is the heart of the design. Conventions: all tables use UUID primary keys, `created_at`/`updated_at`, soft-delete via `deleted_at` where user-recoverable, and a tenant/owner scoping column for row-level security.

### 5.1 Tenancy, users, family & roles

A **"household" (tenant)** is the top-level ownership boundary. The user who signs up first
becomes the household **owner/admin**. Projects, accounts, instruments, vault, and budgets all
belong to a household — this is what makes the consolidated cross-project view and family sharing
clean.

| Table | Purpose / key columns |
|---|---|
| `app_user` | Local mirror of an authYantra identity. `id`, `auth_subject` (authYantra `sub`, unique), `email`, `phone`, `display_name`, `avatar_url`, `default_household_id`, `default_project_id`, `default_currency`, `locale`, `time_zone`. JIT-created on first login. |
| `household` | The tenant. `id`, `name`, `owner_user_id`, `base_currency`. |
| `household_member` | Links users to a household. `household_id`, `user_id`, `relationship` (`owner`/`family`/`collaborator`), `role_id`, `status` (`invited`/`active`/`suspended`), `can_view_shadow` (bool), `invited_by`, `joined_at`. |
| `role` | Household-scoped role. `id`, `household_id`, `name`, `description`, `is_system`. |
| `permission` | Catalog of capability strings (e.g. `transaction.create`, `transaction.view_shadow`, `project.manage`, `vault.read`, `report.view`, `instrument.manage`, `budget.manage`). |
| `role_permission` | role ↔ permission, optionally scoped (`scope_type` = `household`/`project`, `scope_id`). |
| `member_project_access` | Per-project overrides: `member_id`, `project_id`, `access_level` (`none`/`viewer`/`editor`/`manager`), `can_view_shadow`. |
| `invitation` | `household_id`, `email_or_phone`, `relationship`, `role_id`, `project_id` (nullable = whole household / "family"), `token_hash`, `expires_at`, `accepted_at`. |

**Family vs project invite.** Inviting "as family" creates a `household_member` with access to
**all** current and future projects (subject to role). Inviting "to a project" creates a member
plus a single `member_project_access` row. This directly satisfies: *admin can invite to a
project or add as family to allow access to all projects*.

**Authorization model (two layers):**
1. **Role → permission** (what actions you can perform).
2. **Project access + `can_view_shadow`** (where, and whether you see hidden amounts).
The effective permission = role permission ∩ project access. Transaction-level restriction is
achieved by `member_project_access` plus the shadow-visibility flag (§5.4).

### 5.2 Projects

| `project` | `id`, `household_id`, `name`, `description`, `color`/`icon`, `base_currency` (defaults to household), `is_archived`, `is_default` (per-user default lives on `app_user.default_project_id`), `sort_order`. |

All ledger rows carry `project_id`. Isolation is enforced by RLS: a query without a project
filter returns only projects the member can access; consolidated views explicitly aggregate a
**set** of accessible projects.

### 5.3 Chart of Accounts — *the recommended approach*

> **Your question: "keep the chart of accounts common — suggest if there's a better way."**

**Recommendation: a household-level (not project-level) chart of accounts, seeded from a system
template, with project-level *applicability* flags.** This is better than either a fully global
COA or a per-project COA:

- **Why household-level, not per-project:** if each project had its own COA, "Salary" in Project A
  and "Salary" in Project B would be different account IDs and consolidation would require fuzzy
  name-matching. Owning accounts at the household level means a transaction in any project points
  at the *same* `account_id`, so consolidation is a trivial `GROUP BY account_id`.
- **Why seed from a system template:** new households get a sensible standard COA instantly
  (Assets, Liabilities, Equity, Income, Expense with common sub-accounts), but can rename/extend.
- **Why keep project applicability:** some accounts only make sense in some projects. An optional
  `account_project_visibility` table (or a `project_ids[]` allow-list, empty = all) keeps each
  project's entry forms clean without fragmenting the COA.

| Table | Key columns |
|---|---|
| `coa_template` | System-seeded standard charts (e.g. "Personal", "Freelancer", "Small Business"). |
| `account` | `id`, `household_id`, `code`, `name`, `type` (`asset`/`liability`/`equity`/`income`/`expense`), `subtype`, `parent_account_id` (hierarchy), `normal_balance` (`debit`/`credit`), `currency` (nullable = multi), `is_active`, `system_locked`. **Owned by household, shared across projects.** |
| `account_project_visibility` | Optional restriction of an account to specific projects. |

This gives you "common chart of accounts" **and** clean consolidation **and** per-project tidiness.

### 5.4 Transactions & the Primary / Shadow split

WorthWise uses **double-entry-friendly** records but keeps entry simple (single-screen). Each
transaction has one or more **lines**; each line hits an account. The primary/shadow split is
modeled at the **line** level so reports stay correct.

| `transaction` | `id`, `household_id`, `project_id`, `date`, `description`, `counterparty`, `reference_no`, `currency`, `fx_rate_id` (snapshot of rate used), `status` (`draft`/`posted`/`void`), `entered_by`, `attachment_url`. |
| `transaction_line` | `id`, `transaction_id`, `account_id`, `direction` (`debit`/`credit`), `amount` (total in txn currency), `split_mode` (`none`/`percent`/`absolute`), `primary_amount`, `shadow_amount`, `memo`. Shadow visibility is **not** a per-line flag — it is decided at read time from the caller's role permission (`transaction.view_shadow`) ∩ membership/project `can_view_shadow`. |

> **Terminology note (as built):** the split is named **`primary`** (visible portion) /
> **`shadow`** (permission-gated portion). `amount = primary_amount + shadow_amount` is enforced by
> a DB `CHECK` constraint (`ck_transaction_line_split_sums_to_amount`).

**Split rules**
- User enters the **total** line amount, then chooses split mode:
  - `percent`: enter primary %; `primary = round(amount * pct)`, `shadow = amount − primary`.
  - `absolute`: enter primary amount; `shadow = amount − primary`.
- A DB **check constraint** enforces `primary_amount + shadow_amount = amount`.
- The **shadow** portion is **never sent** to a client whose member lacks
  `transaction.view_shadow` (role) **and** `can_view_shadow` on that project. For those
  users the API returns `amount = primary_amount`, `shadow_amount = null`, and the line is
  flagged `restricted: true` so the UI can show "primary view".

**Security of the shadow figure.** Two complementary controls:
1. **Application-level field redaction** (always on) — the serializer strips shadow fields
   for unauthorized members.
2. **Encryption at rest** of `shadow_amount` (and optionally `counterparty`) using the
   per-household data key (§7), so even a DB dump doesn't reveal hidden amounts to someone without
   the key. Trade-off: encrypted amounts can't be summed in SQL. Mitigation: maintain an
   **authorized-only materialized aggregate** computed in the app layer, or store a keyed HMAC
   bucket. *Recommendation for v1:* field redaction + RLS for correctness now; add column
   encryption for the shadow amount in v1.1 once the aggregate strategy is chosen (documented
   as an open question in §12).

### 5.5 Multi-currency & exchange rates

| `currency` | ISO 4217 catalog: `code`, `name`, `symbol`, `decimals`. |
| `exchange_rate` | `id`, `household_id` (null = system/global feed), `base_currency`, `quote_currency`, `rate`, `as_of_date`, `source` (`manual`/`ecb`/`openexchange`/…), `created_by`. Unique on (`base`,`quote`,`as_of_date`,`household_id`). |

- Each transaction stores its **own currency** and snapshots the `exchange_rate` row used (so
  historical reports never drift when rates are later edited).
- Reports can be rendered in **transaction currency** or **converted to a chosen reporting
  currency** using the rate *as of the transaction date* (nearest-on-or-before lookup), giving
  accurate historical conversion.
- A daily scheduled job can pull a free FX feed (ECB/OpenExchangeRates) into `exchange_rate`;
  manual entries always override for a given date.

### 5.6 Instruments — nature-specific fields

> **Your requirement:** loans, subscriptions, VPS, domains, assets, investments, bank accounts —
> each needs different fields.

**Recommendation: a hybrid "typed core + flexible attributes" model.**

- A common `instrument` base table holds shared fields and powers cross-type lists, net-worth
  roll-ups, renewal reminders, and project scoping.
- **First-class typed tables** for the instruments that drive money math and reports
  (`loan`, `subscription`, `bank_account`, `investment`, `asset`) — these need real columns for
  SQL aggregation (EMIs, balances, valuations).
- A **catalog-driven attribute store** (`instrument_type` + `instrument_attribute` with a JSON
  Schema per type) for the long tail (VPS, domain, insurance, warranty, …) so **new instrument
  types can be added without a migration** — important for a SaaS.

| Table | Key columns |
|---|---|
| `instrument` | `id`, `household_id`, `project_id`, `type_key`, `name`, `provider`/`institution`, `currency`, `status` (`active`/`closed`/`expired`), `start_date`, `end_date`, `next_renewal_date`, `linked_account_id`, `value_amount` (current value/balance for net worth), `notes`, `vault_item_id` (link to secrets). |
| `instrument_type` | `type_key`, `label`, `category`, `json_schema` (field definitions + validation + help text + UI widget hints). Seeded with VPS, domain, loan, subscription, etc.; admins can add more. |
| `instrument_attribute` | `instrument_id`, `key`, `value` (typed via the schema). Or a single JSONB `attributes` column on `instrument` validated against the type's `json_schema`. |
| `loan` | `instrument_id`, `principal`, `interest_rate`, `rate_type` (`fixed`/`floating`), `emi_amount`, `tenure_months`, `start_date`, `end_date`, `bank_name`, `outstanding`, `next_due_date`, `payment_day`. |
| `subscription` | `instrument_id`, `plan`, `billing_cycle` (`monthly`/`annual`/…), `amount`, `next_billing_date`, `auto_renew`, `provider`, `seats`. |
| `bank_account` | `instrument_id`, `account_no_enc`, `ifsc_swift`, `branch`, `account_type`, `opening_balance`, `current_balance`. |
| `investment` | `instrument_id`, `asset_class`, `units`, `avg_cost`, `current_price`, `current_value`, `maturity_date`. |
| `asset` | `instrument_id`, `category` (property/vehicle/…), `purchase_value`, `current_value`, `depreciation_method`. |

**Example — VPS** (lives in `instrument` + JSON-schema attributes): hosting provider, IP, region,
vCPU/RAM/disk ("VPS size"), OS, start/end date, renewal cost, credentials → stored as a linked
**vault item**, not in plain attributes. **Domain**: registrar, domain name, nameservers, auto-
renew, registration/expiry date, DNS provider. Each type's form is rendered dynamically from its
`json_schema` (labels, required, widget, and the **help (i) text**).

### 5.7 Vault (secrets)

| `vault_item` | `id`, `household_id`, `project_id` (nullable), `title`, `category` (`login`/`api_key`/`server`/`note`/`card`/`bank`), `username`, `secret_enc` (envelope-encrypted blob: password/keys/free notes), `url`, `custom_fields_enc`, `linked_instrument_id`, `created_by`, `last_accessed_at`. |
| `vault_access_log` | who viewed/decrypted which item and when (audit). |

- Secrets use **envelope encryption** (§7). Decryption requires both the household data key and a
  re-authentication / step-up where configured.
- Vault read is gated by `vault.read` permission and per-item project access; every reveal is
  logged.

### 5.8 Budgets

| `budget` | `id`, `household_id`, `name`, `period_type` (`monthly`/`quarterly`/`annual`/`custom`), `start_date`, `end_date`, `currency`, `status`. |
| `budget_allocation` | `budget_id`, `project_id`, `account_id` (category), `amount`, `rollover` (bool). Allocates a budget line to a **project** (and optionally a COA category). |
| Budget vs actual is computed by joining allocations to posted `transaction_line`s for the same project + account + period. |

---

## 6. API Surface (FastAPI)

REST, versioned under `/api/v1`, JSON, cursor-paginated lists, all mutating routes audited. Auth
via Bearer access token validated against authYantra JWKS. Representative endpoints:

**Session / user** — `GET /me`, `PATCH /me/preferences` (default project, currency, locale,
enter-as-tab), `GET /households`, `POST /households`.

**Members & roles** — `POST /invitations`, `POST /invitations/{token}/accept`,
`GET /members`, `PATCH /members/{id}` (role, project access, `can_view_shadow`),
`GET/POST/PATCH /roles`, `GET /permissions`.

**Projects** — `GET/POST/PATCH/DELETE /projects`, `POST /projects/{id}/archive`.

**Chart of accounts** — `GET /accounts` (tree), `POST/PATCH /accounts`,
`GET /coa-templates`, `POST /accounts/apply-template`.

**Transactions** — `GET /transactions` (filters: project(s), date range, account, currency,
text), `POST /transactions`, `PATCH /transactions/{id}`, `POST /transactions/{id}/post|void`,
`POST /transactions/import` (CSV), `GET /transactions/export`.

**FX** — `GET /currencies`, `GET /exchange-rates`, `POST /exchange-rates`,
`GET /exchange-rates/convert?from=&to=&date=&amount=`.

**Instruments** — `GET /instruments?type=&project=`, `POST /instruments`,
`GET /instrument-types` (returns JSON schema for dynamic forms), typed sub-resources for
loans/subscriptions/etc., `GET /instruments/renewals` (upcoming).

**Vault** — `GET /vault` (metadata only), `POST /vault`, `POST /vault/{id}/reveal` (step-up
auth, logged), `PATCH/DELETE /vault/{id}`.

**Budgets** — `GET/POST/PATCH /budgets`, `GET /budgets/{id}/vs-actual`.

**Reports** — `GET /reports/{key}` with query params (see §7).

---

## 7. Reports Catalog

Net worth statement (assets − liabilities, per project and consolidated, in any reporting
currency). Cash-flow statement (income vs expense by period). Income & expense by category
(COA roll-up). Project P&L and project comparison. Consolidated multi-project dashboard.
Primary-only vs full (authorized) views of any monetary report. Budget vs actual.
Loan amortization & EMI schedule and outstanding-liability summary. Subscription & renewal
calendar (upcoming charges, annualized subscription spend). Investment portfolio & asset
valuation / net-worth trend over time. Currency exposure (holdings by currency). Recurring vs
non-recurring income breakdown. Account ledger / statement and trial balance. Spending trends and
top counterparties. Vault access audit and member activity/audit log.

Every monetary report accepts: `project_ids` (one, many, or all = consolidated),
`reporting_currency`, `date_range`, and `view` (`primary` | `full`, the latter only if
authorized).

---

## 8. Security Design

Financial + secret data makes this the highest-priority concern.

- **Identity delegated** to authYantra (no passwords/social tokens in WorthWise). JWTs verified
  locally via JWKS with `iss`/`aud`/`exp` checks; short access-token TTL; refresh held server-side
  in an httpOnly cookie (BFF), never in JS.
- **Transport:** HTTPS only, HSTS, secure cookies, strict CORS to the SPA origin.
- **Encryption at rest — envelope/KMS pattern.** A master key (cloud KMS or, on a self-hosted
  VPS, an age/libsodium key loaded from the environment / secrets file) wraps a **per-household
  data key (DEK)**. Sensitive columns — vault secrets, bank account numbers, the **shadow
  split amount**, instrument credentials — are encrypted with the household DEK
  (AES-256-GCM). Rotating the master re-wraps DEKs without re-encrypting every row.
- **Row-Level Security (Postgres RLS):** every tenant table has a `household_id` policy; the app
  sets `SET app.current_household` / `app.current_user` per request, so even a query bug can't
  cross households.
- **Field-level authorization:** the shadow split and vault secrets are redacted by the
  serializer based on role + project + `can_view_shadow`, independent of RLS.
- **Step-up auth** for vault reveal and for changing security-sensitive settings (re-enter
  password / OTP / TOTP via authYantra).
- **Audit everything:** logins (authYantra), data mutations, vault reveals, permission changes.
- **Input safety:** Pydantic validation, parameterized SQL (SQLAlchemy), output encoding in React,
  Content-Security-Policy, rate limiting (Redis) on write and reveal endpoints.
- **Backups** encrypted; **PITR** on Postgres; secrets and DEK-wrapping keys backed up separately.
- **Least privilege** DB roles; migrations reviewed; dependency scanning in CI.

---

## 9. Frontend / UX Design

**Stack:** React + TypeScript + Vite, TanStack Query (server state), React Router, React Hook Form
+ Zod (forms/validation), Tailwind CSS + a component layer (shadcn/ui or Mantine), Recharts for
charts.

**Look & feel:** modern, vibrant-but-restrained. A calm neutral base (slate/zinc) with **one
vibrant accent** (teal/emerald or indigo) plus semantic colors (green income, red expense, amber
warnings). Generous spacing, rounded-2xl cards, soft shadows, subtle motion (Framer Motion),
clear typographic hierarchy. Light **and** dark mode. Not loud — vibrant accents used for actions,
balances, and charts, not whole surfaces.

**Responsive:** mobile-first; layouts reflow from multi-column dashboards to single-column;
data-dense tables collapse to cards on small screens; touch-friendly targets; safe-area aware.

**Fast, friendly data entry (explicit requirements):**
- **Enter-acts-as-Tab.** A global form behavior (toggleable in preferences) moves focus to the
  next field on Enter; the final field / explicit `Ctrl+Enter` submits. Implemented as a
  focus-manager hook over an ordered field registry so it works across inputs, selects, and the
  split controls.
- **Inline help (i) icons.** Every non-obvious field shows an `(i)` that opens a short tooltip/
  popover. Help text is **data-driven**: for instruments it comes from the type's `json_schema`,
  so help travels with the field definition.
- Smart defaults (default project, default currency, today's date), keyboard-navigable account
  pickers with type-ahead, recent/most-used accounts, duplicate-last-entry, and an "add another"
  quick-repeat on the transaction form.
- The primary/shadow split is a single compact control: a toggle (% / absolute), one input,
  and a live read-out of the resulting primary & shadow amounts.

**Information architecture:** Dashboard (consolidated) · Projects · Transactions · Accounts (COA)
· Instruments · Budgets · Vault · Reports · Members & Roles · Settings.

---

## 10. Tech Stack & Repository Layout

```
worthwise/
├── backend/                 # FastAPI service
│   ├── app/
│   │   ├── main.py
│   │   ├── core/            # config, security, jwks verify, encryption, RLS session
│   │   ├── db/              # SQLAlchemy base, session, migrations (alembic)
│   │   ├── models/          # household, project, account, transaction, instrument, vault, budget
│   │   ├── schemas/         # Pydantic v2 DTOs
│   │   ├── api/v1/          # routers (projects, transactions, instruments, vault, reports, …)
│   │   ├── services/        # ledger, fx, split, instrument-schema, vault-crypto, reporting
│   │   └── workers/         # FX fetch, renewal reminders (APScheduler/Celery)
│   ├── tests/
│   └── pyproject.toml
├── frontend/                # React + TS SPA (Vite)
│   ├── src/{app,features,components,lib,hooks,styles}
│   └── package.json
├── infra/                   # docker-compose, nginx, env templates, IaC
└── docs/                    # this document + ADRs + ER diagram + OpenAPI
```

Backend deps: `fastapi`, `uvicorn/gunicorn`, `sqlalchemy 2`, `asyncpg`, `alembic`, `pydantic v2`,
`python-jose` (JWT verify), `cryptography` (envelope encryption), `redis`, `httpx` (FX/OIDC),
`apscheduler` or `celery`. Mirrors authYantra's stack for operational consistency.

---

## 11. Delivery Roadmap (phased)

**Phase 0 — Foundations.** Repo scaffold, Docker, CI, Postgres + RLS, authYantra OIDC/PKCE login
end-to-end, JIT user + household provisioning, preferences (default project/currency,
enter-as-tab). *Plus authYantra enhancements:* phone OTP + Instagram provider.

**Phase 1 — Ledger core (your top priority).** Projects, shared chart of accounts (template seed),
transactions with primary/shadow split, consolidated multi-project view, CSV import/export.

**Phase 2 — Multi-currency.** Currency catalog, dated exchange rates, manual + feed, report-in-
currency conversion.

**Phase 3 — Instruments.** Base + typed tables (loan, subscription, bank account, investment,
asset) + schema-driven types (VPS, domain, …), renewal reminders, net-worth roll-up.

**Phase 4 — Vault, budgets & reports.** Envelope-encrypted vault with step-up + audit, budgets &
budget-vs-actual, the reporting suite and dashboard.

**Phase 5 — Collaboration & hardening.** Family/project invitations, roles & transaction-level
permissions UI, full audit views, encryption of shadow amounts, security review, load testing.

---

## 12. Open Questions

1. **Encrypting the shadow amount vs. SQL aggregation.** Field redaction is in v1; do you want
   true column encryption of the shadow figure in v1.1 (needs an app-layer aggregate or HMAC
   bucket strategy) — confirm the trade-off is acceptable.
2. **Double-entry depth.** Full double-entry (every txn balances) gives perfect reports but is
   heavier to enter. Recommendation: double-entry *under the hood* with a simplified single-screen
   entry form. Confirm.
3. **SMS provider** for phone OTP (Twilio / MSG91 / AWS SNS) — regional cost/coverage matters.
4. **FX feed** source & base currency for the free daily feed (ECB is EUR-based and free).
5. **Hosting/KMS:** self-hosted VPS (age/libsodium key) vs. a cloud KMS for the master key.
6. **Instagram:** confirm Meta app review scope is acceptable (Instagram login requires a Facebook
   app + review).
7. **Default currency & locale** assumptions (you're in IST / likely INR base?) for seed data.

---

*End of document. This is a design blueprint; no application code has been written yet. The next
step (per the agreed plan) is to scaffold the FastAPI backend with the household/project/account/
transaction core and the authYantra PKCE login.*
