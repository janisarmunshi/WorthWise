# Card Payments in the Morning Email Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The morning reminder email lists each credit card payment coming due, with the statement amount, what was paid since, what is left and the estimated minimum.

**Architecture:** A new `app/services/card_dues.py` works out statement dates and figures from the ledger with the reader's `BalanceView`; `reminders.run_reminders` adds the card lines for people who can open every project, and `render` formats them.

**Tech Stack:** FastAPI services, async SQLAlchemy, Postgres RLS; pytest integration tests.

**Spec:** docs/superpowers/specs/2026-12-26-card-email-design.md

## Global Constraints

- Services flush, never commit; the digest runs in the system session as today.
- Backend tests: `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise`, `-n 4`.
- No quoted currency codes or locales in backend source (test_independence).
- Line text exactly: `{name} payment due` title; figures `statement X CUR`, `, paid Y` (only when Y > 0), `, left Z`, `, minimum ≈ M` (only with a percentage); without a statement day `owed X CUR`; several currencies: `amounts in several currencies`; overdue suffix `, overdue since <short date>`.
- Overdue window 7 days (reuse `TODO_OVERDUE_DAYS`).

## Review Focus

1. A member who cannot see hidden amounts gets only the visible part of the statement and payments (test in Task 1).
2. A project-limited member gets no card line at all (test in Task 1).
3. Statement and due days of 29–31 in short months (unit test in Task 1).
4. A refund after the statement counts as paid; a new purchase after the statement does not raise "left" (test in Task 1).
5. A card with no due day, or inactive, or a heading: no line (test in Task 1).

---

### Task 1: Card lines in the digest

**Files:**
- Create: `backend/app/services/card_dues.py`
- Modify: `backend/app/services/reminders.py` (`Due` gets the card kind; `render`; `run_reminders`)
- Test: `backend/tests/test_card_dues.py` (pure dates), `backend/tests/integration/test_reminders.py`

**Interfaces:**
- Produces: `statement_date_for(due: date, statement_day: int) -> date`; `due_dates_near(due_day: int, start: date, end: date) -> list[date]` (due dates in `[start - 7 days, end]`, month-end clamped); `async card_items(s, ctx: RequestContext, household_id, today: date, end: date) -> list[Due]` (kind `"card"`, project label "Card", amount fields carried in a `detail: str` on `Due`).

- [ ] Step 1: Unit tests `test_statement_before_due` (stmt 20, due 2027-01-05 → 2026-12-20; stmt 3, due 2027-01-05 → 2027-01-03; stmt 31, due 2027-03-05 → 2027-02-28) and `test_due_dates_clamp_to_month_end` (due day 31 in February → 28th).
- [ ] Step 2: Integration tests in test_reminders.py:
  - `test_card_payment_in_the_digest`: card with due day = today+2's day, statement day 20 days earlier; spend 3200 before the statement, pay 1000 after it, spend 450 after it → body has "Visa payment due", "statement 3,200.00", "paid 1,000.00", "left 2,200.00", "minimum ≈ 110.00" (5%).
  - `test_paid_card_is_not_listed` (paid 3200 → no line).
  - `test_card_without_statement_day_shows_owed`.
  - `test_unpaid_card_stays_a_week_overdue` (due 3 days ago → "overdue since"; due 8 days ago → nothing).
  - `test_card_lines_only_for_people_who_see_every_project` (project-limited member: no card line).
  - `test_card_amounts_follow_hidden_visibility` (split lines; editor without view_shadow sees the visible part only).
- [ ] Step 3: Run, expect FAIL.
- [ ] Step 4: Implement.
- [ ] Step 5: Run test_card_dues.py and test_reminders.py, then the full backend suite, expect PASS.
- [ ] Step 6: Commit.
