# Transfers Between Currencies Implementation Plan

> **For agentic workers:** execute with superpowers:executing-plans (native: one session, tests first, one fresh reviewer at the end).

**Goal:** one form saves money sent in one currency and received in another as two linked entries.

**Architecture:** a new service, `app/services/currency_transfer.py`, builds both halves and acts on both. Each half is an ordinary balanced `Transaction`; they share `transaction.transfer_id`. The existing void and reverse endpoints hand a linked entry to the service. Reports need no change.

**Tech stack:** FastAPI, SQLAlchemy async, Alembic, Postgres; React 19, TanStack Query, vitest.

**Spec:** docs/superpowers/specs/2026-12-21-currency-transfer-design.md

## Global constraints

- System account keys: `currency_exchange` (equity, "Currency exchange", locked) and `exchange_gain_loss` (expense, "Exchange loss and gain", unlocked).
- Default descriptions: "Currency transfer sent", "Currency transfer received".
- Both halves saved in one request transaction, same date, always posted, `split_mode = none`.
- A person without the other project never gets its project, account, currency, amount, fee, rate or entry id, in a response, history, activity or error.
- No merge, no deploy, no push.

## Task 1: schema and system accounts

Files: migration `0030_currency_transfer.py`; `models/transaction.py`, `models/account.py`, `schemas/account.py`; `services/system_accounts.py` (new); `services/headings.py`; `api/v1/accounts.py`; `services/backup.py`. Tests: `tests/integration/test_currency_transfer.py`, `test_migrations.py`.

- `transaction.transfer_id uuid null`, unique `(transfer_id, currency)` where not null (at most one half per currency).
- `account.system_key varchar(40) null`, unique `(household_id, system_key)` where not null.
- `ensure_currency_exchange(db, household_id)` and `ensure_exchange_gain_loss(db, household_id) -> Account`: find by key, else adopt (fee account only, by name), else create. An advisory lock per household stops two requests both creating. New codes skip the template add-on codes, so a later "Family" or "Business" template still fits.
- `assert_posting_accounts(..., allow_exchange=False)` refuses the Currency exchange account everywhere entries, templates, rules and loans are saved. It cannot be given sub-accounts.
- Restore gives each `transfer_id` a new value, the same for both halves.

## Task 2: transfer service and endpoints

Files: `services/currency_transfer.py`, `schemas/transaction.py`, `api/v1/transactions.py`.

- `POST /currency-transfers` and `POST /transactions/{id}/correct-transfer`, body `CurrencyTransferCreate{date, description?, notes?, reference_no?, payee_id?, sent: Side, arrived: Side, fee=0}`, `Side{project_id, account_id, currency, amount}`, unknown fields refused. Return `{sent, arrived}`.
- `TransactionRead` gains `is_transfer: bool` and `transfer_other_id` (null unless the reader can open the other half's project).
- `other_half(ctx, txn)`: the partner, or 403 `TRANSFER_LOCKED` when the caller has no entry rights on it.
- Void and reverse act on both halves. The typed void reason stays on the half it was typed on; the other says "currency transfer cancelled". Reversals are a linked pair too.
- The ordinary correct endpoint refuses a transfer (409).

## Task 3: form

Files: `lib/transfer.ts`, `lib/api.ts`, `lib/accounts.ts`, `components/CurrencyTransferForm.tsx` (new), `TransactionForm.tsx`, `TransactionDetail.tsx`, `Transactions.tsx`.

- Picking two accounts with different fixed currencies in Transfer opens the two-currency form, keeping what was chosen. A link in Transfer opens it for accounts with no fixed currency.
- Shows: total leaving, rate received, day's rate and cost (from `/exchange-rates/convert`), and the shared-description note when projects differ.
- Detail: a "Currency transfer" label, a link to the other half when allowed, Correct and Duplicate open the two-currency form; both are hidden when the other half is not visible.

## Task 4: words and full check

- Update the article line and the "not supported yet" message. Full backend and frontend suites, build, real-browser check of the form, fresh review, fixes.

## Review focus

- Same transfer submitted twice at once on a new organization: both succeed, one of each system account.
- Restoring a backup beside the original organization: no clash on the unique index.
- Very small amounts: anything that rounds to zero is refused.
- An archived project, or one the person can only view, on either side: refused, nothing saved.
- Voiding a reversal brings both halves back, never one.
