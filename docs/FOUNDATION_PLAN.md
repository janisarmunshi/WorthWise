# WorthWise Foundation Implementation Plan

Status: Phase 1 through Phase 5 foundation plan, ready for implementation.

This document turns the approved direction into an executable backlog. It is intentionally scoped
to the foundation module because the product must be built module by module, not as a broad demo.

## Source Of Truth

- Product name: WorthWise.
- Current repo folder: `wothWise`.
- Identity provider: `authYantra`.
- WorthWise owns finance, tenancy, projects, ledgers, instruments, vault, budgets, reports, and
  application permissions.
- AuthYantra owns authentication, MFA, social login, password reset, OAuth/OIDC, and session token
  issuance.

## Current Implementation Baseline

Existing WorthWise backend:

- FastAPI application with versioned `/api/v1` router.
- Async SQLAlchemy 2.x models.
- PostgreSQL RLS helper functions and policies.
- authYantra JWT/JWKS resource-server verification.
- Local `app_user` mirror provisioned from authYantra `sub`.
- Household tenant boundary.
- Projects.
- Household-scoped shared chart of accounts.
- Roles and member/project access.
- Currency catalog and exchange rates.
- Double-entry transactions with primary/shadow split.
- Field redaction for shadow amounts.
- Unit tests for ledger and redaction.
- PostgreSQL integration tests for RLS and split behavior.

Existing WorthWise frontend:

- React 19 + TypeScript + Vite.
- TanStack Query, Zustand, Tailwind, lucide-react.
- Minimal operational screens for local dev login, households, accounts, and transactions.

Existing AuthYantra capabilities to reuse:

- OIDC discovery, authorization code, token, userinfo, JWKS, introspection, and revocation.
- Email/password registration and login.
- Password reset.
- Refresh token rotation and logout.
- MFA/TOTP.
- Google OAuth.
- Generic social OAuth for Facebook, LinkedIn, GitHub.
- Microsoft Entra ID.
- Organizations, roles, permissions, audit logs, API keys, webhooks.

## Phase 1 - Requirement Analysis

The foundation module must satisfy these product requirements before additional finance modules
start:

- Users authenticate through authYantra, not WorthWise-local passwords.
- WorthWise verifies authYantra access tokens locally through JWKS.
- A WorthWise `app_user` row is created or refreshed from token claims on every authenticated
  request.
- A user can create at least one household/workspace tenant.
- Household data must be isolated by PostgreSQL RLS.
- A household has projects.
- Projects are the ledger isolation boundary.
- A household has one shared chart of accounts.
- Transactions are double-entry under the hood.
- Primary/shadow transaction amounts are redacted unless the user is authorized.
- Migrations must be deployable through Alembic.
- Local development remains possible without a running authYantra through explicit dev auth only.

Out of scope for this foundation module:

- Vault.
- Instruments.
- Budgets.
- Reports beyond ledger validation.
- OCR and AI categorization.
- Notifications.
- Bank feeds.
- Full frontend redesign.

## Phase 2 - Functional Design

Foundation user journeys:

1. User signs in through authYantra.
2. WorthWise receives a bearer access token and verifies it.
3. WorthWise provisions or refreshes `app_user`.
4. User creates a household if none exists.
5. Household creation seeds currencies, default roles, wrapped DEK, and standard chart of accounts.
6. User creates projects inside the household.
7. User posts balanced transactions inside a project.
8. API redacts shadow amounts for users without effective shadow permission.

Authorization layers:

- Token validity: authYantra-issued JWT, verified by issuer, audience, expiry, and signature.
- Tenant membership: `household_member` row.
- Role permission: currently a role-level permission string array.
- Project access: `member_project_access` overrides.
- Field visibility: `transaction.view_shadow` plus member/project `can_view_shadow`.

## Phase 3 - Database Design

Foundation tables:

- `app_user`
- `household`
- `role`
- `household_member`
- `member_project_access`
- `project`
- `currency`
- `exchange_rate`
- `account`
- `account_project_visibility`
- `transaction`
- `transaction_line`

Important constraints:

- `app_user.auth_subject` unique.
- `role.household_id + role.name` unique.
- `household_member.household_id + household_member.user_id` unique.
- `member_project_access.member_id + member_project_access.project_id` unique.
- `account.household_id + account.code` unique.
- `account_project_visibility.account_id + account_project_visibility.project_id` unique.
- `exchange_rate.household_id + base_currency + quote_currency + as_of_date` unique.
- `transaction_line.primary_amount + transaction_line.shadow_amount = transaction_line.amount`.
- All monetary split amounts are non-negative.

RLS policy notes:

- Most tenant tables are isolated by `household_id = app_current_household()`.
- `household` is visible to its owner or members.
- `household_member` lets users see their own membership rows before selecting a household.
- `exchange_rate` also allows `household_id IS NULL` so global/system rates can be read.

## Phase 4 - API Design

Existing foundation endpoints:

- `GET /api/v1/me`
- `PATCH /api/v1/me/preferences`
- `GET /api/v1/households`
- `POST /api/v1/households`
- `GET /api/v1/projects`
- `POST /api/v1/projects`
- `PATCH /api/v1/projects/{project_id}`
- `POST /api/v1/projects/{project_id}/archive`
- `GET /api/v1/accounts`
- `POST /api/v1/accounts`
- `GET /api/v1/transactions`
- `POST /api/v1/transactions`
- `GET /api/v1/transactions/{txn_id}`
- `POST /api/v1/transactions/{txn_id}/post`
- `POST /api/v1/transactions/{txn_id}/void`
- FX endpoints under `/api/v1`.

Foundation API hardening backlog:

- Add consistent cursor pagination before high-volume modules.
- Add audit logging for all mutating routes.
- Add idempotency keys for transaction creation and imports.
- Enforce project access level explicitly on project-scoped routes.
- Add structured error response shape.
- Add API tests for permission failures and shadow redaction.

## Phase 5 - Frontend Design

The current frontend is useful for exercising the backend but is not the target SaaS shell.

Foundation frontend backlog:

- Replace dev-token login with authYantra authorization code + PKCE flow.
- Add a backend-for-frontend refresh/session endpoint so refresh tokens do not live in JavaScript.
- Introduce React Router app sections.
- Add app shell navigation for Dashboard, Projects, Transactions, Accounts, Reports, Settings.
- Add React Hook Form and Zod before rebuilding transaction entry.
- Add a reusable data table and form field system.
- Add light/dark theme.

## Dependency-Ranked Backlog

1. Alembic baseline migration for current schema.
2. RLS helper correction for global exchange rates.
3. AuthYantra OIDC claim contract validation.
4. WorthWise BFF session and PKCE callback design.
5. AuthYantra phone OTP design and implementation.
6. AuthYantra Instagram provider support.
7. WorthWise audit log model and service.
8. Explicit project access enforcement on all project-scoped routes.
9. Cursor pagination and standard API errors.
10. Production frontend auth flow.
11. Frontend app shell.
12. Ledger hardening: transaction edit, reverse, numbering, opening balances, reconciliation.

