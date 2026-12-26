# CountPanda Security Batch 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the CountPanda findings of the 2026-12-27 audit that need no root: booby-trapped receipts, full-power support access, missing limits, and the low items.

**Architecture:** Small, separate fixes in the API, each with its own tests; no database change.

**Tech Stack:** FastAPI, pytest; React (axios upgrade only).

**Spec:** the audit findings as reported to and approved by the owner on 2026-12-27 (support access read-only: view everything, no changes, no vault reveal, no export). No separate design doc: each task below states the behaviour.

## Global Constraints

- The recurring worker's internal `acting_as` keeps full rights; only browser support access (`X-Act-As-Org`) becomes read-only.
- Limits are per signed-in person (single API process); the public borrower page is limited by the visitor address nginx sends in `X-Real-IP`, trusted only from 127.0.0.1.
- Error messages say what to do; they never echo library errors.

## Review Focus

1. Support access cannot change anything through an endpoint that checks only `require_household` (test in Task 2).
2. The recurring worker still posts due entries (existing tests, Task 2).
3. A restored receipt from a crafted backup is never served as HTML, and a receipt key outside the household is refused (test in Task 1).
4. A rate limit never blocks a normal day's use (limits sized generously; test in Task 3).
5. Production refuses to start with the dev sign-in bypass even when `WW_ENV` is missing (test in Task 4).

---

### Task 1: Receipts and documents served safely
**Files:** `app/services/backup.py`, `app/services/attachments.py`, `app/api/v1/transactions.py`, `app/api/v1/lendings.py`, `app/api/v1/holdings.py`, tests.
- [ ] Tests: restore drops `attachment_url`, `attachment_name`, `attachment_type` from transactions; `resolve(key, household_id)` refuses a key not under `<household_id>/`; download sends `Content-Type` only from {image/jpeg, image/png, application/pdf} by the file's first bytes, anything else `application/octet-stream` with `Content-Disposition: attachment`; the same for lending and holding documents.
- [ ] RED, implement, GREEN, commit.

### Task 2: Support access read-only
**Files:** `app/api/deps.py` (new `support` flag set for `X-Act-As-Org`; `SUPPORT_PERMISSIONS = {"report.view", "transaction.view_shadow"}`; any method other than GET/HEAD refused with 403 "Support access is read-only"), `app/api/v1/export.py` (support refused), vault reveal (refused), frontend banner text if one exists, tests.
- [ ] Tests: support can GET entries and reports with full amounts; POST/PATCH/DELETE on entries, todos, households, fx and vault reveal → 403; export → 403; act_as audit row still written; recurring worker tests unchanged and green.
- [ ] RED, implement, GREEN, commit.

### Task 3: Limits
**Files:** `app/services/rate_limit.py` (new: in-memory sliding window keyed by person or address), routers, `app/api/v1/imports.py`, nominee email sending, config, tests.
- [ ] Tests: import preview 30/hour per person and at most 5,000 rows (400 above); exports and restore 10/hour; search 120/minute; nominee changes 20/day per organisation and nominee emails 20/day per organisation; member invites 20/day; public borrower page 60/hour per visitor address; a 429 says when to try again; payee rules loaded once per preview (not per row).
- [ ] RED, implement, GREEN, commit.

### Task 4: Safe defaults and small items
**Files:** `app/core/config.py`, `app/main.py`, `app/api/deps.py`, `app/api/v1/admin_stats.py`, `app/api/v1/transactions.py`, `.env.example`, test config, `frontend/package.json` (axios).
- [ ] Tests: `env` defaults to production (local and test settings say development); the dev bypass refuses to start unless env is development or test; `/docs`, `/redoc`, `/openapi.json` off in production; API responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Strict-Transport-Security`; `/admin/signups` checks revocation; `GET /transactions` caps `limit` at 500; a bad token's 401 says "Sign in again" without library text.
- [ ] Upgrade axios to the latest 1.x; frontend suite green.
- [ ] RED, implement, GREEN, commit.

### Deploy notes (after the owner's yes)
- Backend files plus web bundle; no migration. Remove `https://marketmantra.tech` from `WW_CORS_ORIGINS` on the server (old host forwards with 308).
