# Referrals and Nominee Access Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Personal referral links with a "joined through you" count and invite prompts; nominees who can get read-only access to an owner's WorthWise on request or after owner inactivity, after a waiting period the owner chose.

**Architecture:** WorthWise only. Referrals are two `app_user` columns plus browser capture like `?src=`. Nominees are a household-scoped table; an open nominee reads the owner's organisation through a read-only request context selected by an `X-Nominee-For` header, so authYantra is untouched. The existing 15-minute timer opens due access and sends inactivity warnings. Mail goes out through stdlib `smtplib` in a thread, configured by `WW_SMTP_*` on the server.

**Tech Stack:** FastAPI, SQLAlchemy async, Postgres RLS, Alembic; React/zustand/react-query.

**Spec:** `docs/superpowers/specs/2026-12-13-referrals-and-nominees-design.md`

## Global Constraints

- Waiting periods 1, 7, 14, 30 days (default 7); inactivity 30, 60, 90, 180 days or off (default off).
- Nominee rights: read only (`report.view`, `vault.read`, `transaction.view_shadow`), all projects, full amounts; every write refused by the server.
- A nomination binds to an account only by accepting the emailed one-time link (token stored hashed).
- Removing a nominee or refusing a request closes access at once.
- Referral: first touch, only within the referred account's first day, never yourself; no rewards.
- No currency codes or locales in `app/` or `src/` (test_independence); no new Python dependency.
- Mail never blocks a request and is skipped (logged) when `WW_SMTP_HOST` is unset.

## Review Focus

1. A nominee calling any write endpoint, vault create/update/delete, or member endpoints: must be 403 (test in Task 4).
2. A nominee whose access was removed while their page is open: next request 403, and the UI drops back to their own organisation (Task 4/6).
3. Owner visits during an inactivity warning: the warning is cancelled and access does not open (Task 5).
4. Someone other than the invited person tries the accept link signed in as themselves after it was already accepted: refused (Task 3).
5. `X-Nominee-For` for an organisation where the caller is not an open nominee: 403, never the caller's own data mislabelled (Task 4).

---

### Task 1: Mail, columns, migration 0019

**Files:** Create `backend/app/services/mailer.py`, `backend/app/models/nominee.py`, `backend/migrations/versions/0019_referrals_nominees.py`. Modify `backend/app/core/config.py` (`smtp_host/port/username/password/from_addr/use_ssl`), `backend/app/models/user.py` (`last_seen_at`, `referral_code`, `referred_by_id`), `backend/app/models/__init__.py`, `backend/app/db/rls.py` (`nominee`).

**Interfaces:** `mailer.send(to: str, subject: str, body: str) -> None` (fire and forget). `Nominee(household_id, email, nominee_user_id|None, wait_days, inactivity_days|None, status: invited|ready|requested|open, token_hash|None, requested_at, opens_at, opened_at, warned_at, created_by)`.

- [ ] Steps: migration up/down on a scratch DB; ww_system SELECT on nominee; commit `feat: mail sending, referral and nominee columns (migration 0019)`.

### Task 2: Referral backend and screens

**Files:** `backend/app/api/v1/me.py` (`GET /me/referral` -> `{code, link, joined}`; `POST /me/referred-by {code}`), `frontend/src/lib/signupSource.ts` (`?ref=`), `frontend/src/App.tsx`, `frontend/src/components/Profile.tsx`, `frontend/src/components/Dashboard.tsx` (invite card). Test: `backend/tests/integration/test_referrals.py`.

- [ ] Tests: `test_referral_code_is_stable_and_counts_joins`, `test_cannot_refer_yourself_or_after_first_day`, `test_referral_sets_source_when_none`.
- [ ] Commit `feat: referral links, joined-through-you count and invite prompts`.

### Task 3: Nominee owner API and accept/request

**Files:** Create `backend/app/api/v1/nominees.py`, `backend/app/services/nominees.py`. Owner: `GET/POST /nominees`, `DELETE /nominees/{id}`, `POST /nominees/{id}/refuse` (owners only). Nominee: `POST /nominations/accept {token}`, `GET /nominations`, `POST /nominations/{id}/request`. Test: `backend/tests/integration/test_nominees.py`.

- [ ] Tests: owner-only; accept binds once; request sets `opens_at = now + wait_days` and mails owners; refuse/remove closes.
- [ ] Commit `feat: nominees - owners name them, nominees accept and request access`.

### Task 4: Read-only nominee view

**Files:** `backend/app/api/deps.py` (`X-Nominee-For`; `RequestContext.nominee`; sees all projects and full amounts; permissions limited to the nominee set; vault reveals audited). Tests in `test_nominees.py`.

- [ ] Tests: open nominee reads projects, reports, transactions, vault reveal; every write 403; not open / not nominee 403.
- [ ] Commit `feat: open nominees read the owner's books read-only`.

### Task 5: Timer

**Files:** `backend/app/services/nominees.py` (`run_due(now)`), `backend/app/services/recurring_worker.py` (call it), `get_context` stamps `last_seen_at` at most hourly.

- [ ] Tests: due request opens and mails nominee; inactivity warns then opens; owner visit cancels the warning.
- [ ] Commit `feat: nominee access opens on time; inactivity warnings`.

### Task 6: Nominee screens

**Files:** Create `frontend/src/components/Nominees.tsx` (owner list/add in Profile), `frontend/src/components/Nominations.tsx` (nominee side in Profile and accept page `/nominee?token=`), store `viewingAs`, api interceptor header, App banner and read-only tabs.

- [ ] Tests: `frontend/src/lib/__tests__/nominee.test.ts` for state labels and permission set.
- [ ] Commit `feat(ui): nominees in Profile, accept page, read-only nominee view`.

### Task 7: Simulate, then release

- [ ] Local simulation: owner adds nominee; accept link from mail; request; timer opens after waiting period (time moved in DB); nominee reads books and a vault item; write refused; owner removes, access closes. Referral link sign-up counted.
- [ ] Release after the user says deploy: SMTP settings on the server (values from the existing mail account, never printed), migration rehearsal, backend + web.
