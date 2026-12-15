# Shadow Amounts Encrypted at Rest: Design

Date: 2026-12-15. Status: draft for approval.

## Why

A transaction line can carry a hidden ("shadow") part that only some members may see. The app already keeps it from people who aren't allowed to see it: API responses, balances, reports, ledgers and exports use the visible part for them.

The database itself still holds the hidden part in plain form. The owner wants it unreadable to **anyone holding a leaked database dump or a stolen backup file**.

## Goals

- In a database dump or a backup file, the hidden part of a line cannot be read or worked out from that line alone.
- People allowed to see hidden amounts see exactly the figures they see today, on every screen, report, export and email.
- People not allowed to see them get exactly what they get today.
- The deploy backups on the server stop shipping the key beside the data.

## Non-goals

- Protection against someone who gets into the running server. The master key is in the server's settings file, so they can decrypt. Moving the key into a separate key service is a later project.
- Encrypting other amounts, names or descriptions. Visible amounts stay plain.
- Encrypting the whole dump file. Option 3's "encrypt the dumps with an off-server key" was not chosen; only its "don't store the key beside the dump" part was.
- Changing who may see hidden amounts, or how splits are entered.

## Anti-goals (would make this a failure even if it technically works)

- Any total, balance or report figure changing for any user after the migration.
- A hidden amount reaching a restricted member through a new path, such as an error message, a log line or timing.
- Losing data: a line whose hidden part can no longer be decrypted.

## Constraints and facts this design rests on

- **Columns today:** `transaction_line` has `amount` (full), `primary_amount` (visible) and `shadow_amount` (hidden).
  - The check constraint `split_sums_to_amount` enforces full = visible + hidden.
  - The check constraint `amounts_non_negative` keeps all three non-negative.
  - `split_mode` records how the split was chosen (`none`, `percent` or `absolute`). It doesn't store the percentage.
- **Keys** (`app/core/crypto.py`):
  - Each organisation (household) has its own data key, stored on the `household` row, wrapped by `WW_MASTER_KEY`.
  - `encrypt_field` / `decrypt_field` do AES-256-GCM with optional associated data. The vault already uses this as `enc1:` + blob, bound to `vault:{id}` (`app/services/vault_secrets.py`). This design reuses the same pattern.
- **Who sees full amounts** (`app/services/balances.py`):
  - `visible_amount(view)` picks `amount` for projects where the caller sees full amounts, and `primary_amount` elsewhere.
  - Balances, reports (`services/reporting/query.py` and its callers), the ledger (`services/ledger_view.py`), bank reconciliation (`services/reconciliation.py`, `api/v1/reconciliation.py`), opening balances (`services/opening.py`), the CSV export (`api/v1/export.py`) and imports (`api/v1/imports.py`) all read these columns. Most of them add up in SQL.
- **Copying lines:**
  - `services/txn_lifecycle.py` copies the split when an entry is reversed or corrected.
  - The in-app backup and restore (`services/backup.py`) copies `transaction_line` rows generically into a new organisation.
- **Unaffected:** recurring entries and templates never carry hidden parts.
- **Timer role:** the 15-minute timer runs as `ww_system` (read-only, bypasses RLS). Nothing it does today reads hidden amounts.
- **Server backups:** there are no scheduled database backups. The only dumps are the deploy-time folders `/opt/worthwise/backup-*/`. Five of them contain `env.bak` or `env.before-*`, copies of the settings file holding `WW_MASTER_KEY`.

## Approaches considered

1. **Encrypt the hidden part only (chosen).** Visible amounts stay plain and are still added up in SQL. The hidden part becomes one encrypted value per line, and full totals are visible totals plus the decrypted hidden parts.
   - Moderate change, mostly confined to how full totals are computed.
2. **Encrypt every amount.** A dump reveals no figures, and the one-sided split gap closes (see below). But every total moves from SQL into the app.
   - Large rewrite, slower reports, highest bug risk.
   - Rejected because visible amounts aren't secret.
3. **Encrypt the backup files, not columns.** No app change, but no protection for a dump taken with database credentials.
   - Rejected as the main approach; its key-placement fix is adopted.

The owner chose approach 1 plus the backup fix.

## The design

### Storage

- Drop `amount` and `shadow_amount` from `transaction_line`. Keep `primary_amount` and `split_mode` as they are.
- Add `hidden_enc TEXT NULL`:
  - `NULL` means the line has no hidden part, so its full amount is `primary_amount`.
  - Otherwise it holds `enc1:` + `encrypt_field(org data key, str(hidden), aad=f"line:{household_id}:{line_id}")`. The hidden amount is a 4-decimal string, as the `Numeric(20,4)` column holds it today.
  - Binding to the line and organisation stops someone with write access from moving a blob onto another line, where it would decrypt.
- Replace the old check constraints:
  - `primary_amount >= 0` stays.
  - A line with `split_mode = 'none'` must have `hidden_enc IS NULL`.
  - Hidden > 0 and the sum can no longer be checked by the database. They are enforced where lines are written (see "One write path").
- **Split with a zero hidden part (my call):** `compute_split` allows a split that leaves nothing hidden, such as 100% visible.
  - Such a line keeps its `split_mode` and gets `hidden_enc = NULL`; a stored hidden value is always > 0.
  - This keeps today's behaviour: these lines can still be saved, reversed, corrected and imported.
- **Builder's call:** whether to keep the column name `primary_amount` or rename it. Keeping it is the default; it avoids churn.

**Known disclosure (accepted).** A dump shows which lines have a hidden part (`hidden_enc` is not null), just not how much. Encrypting a dummy value on every line would hide this, but would force every full-amount total out of SQL. That is approach 2's cost, for little gain. This was my call.

### One read helper for full amounts

Today the decision "full or visible?" is the SQL expression `visible_amount(view)`. After the change:

- **Visible-only callers** (restricted members, any project outside `view.full_amount_project_ids`): unchanged. SQL sums `primary_amount`.
- **Full-amount callers:** SQL sums `primary_amount` with the same grouping as today. Then one shared service function fetches, for the same filter, the rows with `hidden_enc IS NOT NULL` in full-amount projects, along with the same group keys. It decrypts each hidden part and adds it into the matching group.
  - Every call site that today sums `visible_amount(view)` goes through this helper. That covers balances (4 queries), the reports query, ledger totals and running balances, and reconciliation sums.
  - Line-by-line readers (ledger rows, transaction detail, CSV export, imports' duplicate check, `opening.py`) decrypt per line.
- Decryption looks up and unwraps the organisation's data key once per request, then reuses it.
- **Builder's call:** the exact helper shape, such as returning a `dict[group_key, Decimal]` adjustment versus wrapping the query.

**Expected cost.** Only split lines are decrypted, and splits are a minority of lines. AES-GCM decryption takes microseconds. No report should get noticeably slower; the plan should include a timing check on a seeded organisation with many split lines.

### One write path

All places that create lines go through one function, which:

- computes the split with the existing `compute_split`;
- checks hidden > 0 when the split mode isn't `none`, and that visible + hidden = full;
- writes `primary_amount` and `hidden_enc`.

That covers new entries, edits, imports, reverse and correct (`txn_lifecycle.py`), and loans/holdings, which create unsplit lines today.

Re-encryption happens per new line. Reversing an entry creates new line ids, so the hidden part is decrypted and encrypted again for each new line. Blobs are never copied.

`TransactionLine` keeps Python-side `amount` and `shadow_amount` attributes, filled when the line is loaded for a full-amount caller, so the API schemas (`schemas/transaction.py`) and `has_hidden_amounts` change little.

- `has_hidden_amounts` becomes `hidden_enc is not None`, so it needs no decryption.

### In-app backup and restore (`services/backup.py`)

The download is the owner's own copy of their data, so it is not this design's target. But restore copies rows into a new organisation with a new data key and new line ids, so the blobs would not decrypt there.

- The download carries hidden amounts decrypted, exactly as today's file carries `shadow_amount`.
- Restore re-encrypts each hidden part with the new organisation's key and the new line ids.
- Old backup files hold `amount` and `shadow_amount`, and restore must keep accepting them.

The restore test is extended to cover split lines in both the old and the new file format.

### Migration (0027)

1. Add `hidden_enc`.
2. For every line with `shadow_amount > 0`, encrypt it with its organisation's data key and write `hidden_enc`.
   - This runs in Python inside the migration, using `WW_MASTER_KEY` from the environment. Alembic on the server already loads the same `.env`.
   - An organisation without a data key gets one generated and wrapped first, the same way `services/provisioning.py` does for new organisations. The vault code assumes the key exists, so after this every organisation has one. (My call.)
3. Check every converted line decrypts back to the same value. If any doesn't, stop the migration.
4. Drop the old constraints, `amount` and `shadow_amount`. Add the new constraints.

The downgrade reverses this: it decrypts, restores both columns and the old constraints.

The migration must fail loudly, before changing anything, if `WW_MASTER_KEY` is missing.

The rehearsal on a copy of the live database must show every report, balance and ledger figure for an owner and for a restricted member identical before and after. The plan should add a comparison script for this.

### Backup fix (server practice, not app code)

- **Deploy backups stop copying the settings file.** From now on, `backup-*` folders hold only the database dump, the code and the web files. When `.env` must change, it is backed up once to a separate root-only file (`/opt/worthwise/env-backups/`), never into a folder next to a dump.
- **Existing copies are removed** from the five old backup folders. This is a deletion on the server, and needs the owner's yes when we get there.
- **Old dumps are deleted after a clean week (owner decided).** Every dump taken before this release holds hidden amounts in plain form, so the protection only covers new dumps while they exist.
  - The pre-migration dump taken at this deploy is kept for one week so a rollback stays possible.
  - After the release has run cleanly for a week, all `backup-*` dumps from before it, including the pre-migration one, are deleted. This needs the owner's yes at the time.
- **Keys are not replaced (owner decided).** The settings-file copies sat on the same server as the live settings file, so anyone who could read them could already read the live key. No backup folder was ever copied off the server.
- **The master key gets an off-server copy held by the owner,** for example in their password manager.
  - Once hidden amounts are encrypted, losing `WW_MASTER_KEY` means losing them for good, so a copy that exists only on the server is a single point of failure.
  - I can't put it there; the owner copies it themselves.
  - **The deploy is held until the owner confirms the copy is saved.**
- The deploy memory note is updated so future deploys follow this.

**Builder's calls the reviewer raised:**
- The transaction list's exact-amount search (`api/v1/transactions.py`) must match full amounts only for full-amount callers, decrypting the candidate split lines.
- Ledger running balances across pages go through the same helper.
- The in-app backup file gets a format version bump.

### Known limits that stay

- **One-sided splits.** Debits and credits balance on full amounts. If only one side of an entry has a hidden part, the plain visible amounts of the other side give the total, and the hidden part is total minus visible. A dump reader can work this out, just as a restricted member can today (ruling R12).
  - **Entry form warning (owner decided):** when only one side of an entry is split, the entry form shows a short note saying the hidden part can be worked out from the other side, and suggesting splitting both sides. It is a warning only; saving is not blocked.
  - **Builder's call:** the exact wording and placement, following the form's existing hint style.
- **Reconciliation balances.** Statement balances saved by reconciliation are stored in plain form. Between two reconciliations of an account, the change in statement balance against the visible amounts gives the total hidden amount on that account in that period. A dump reader can work this out; it is the same kind of leak as one-sided splits.
- Visible amounts, names and descriptions remain readable in a dump.
- Someone with access to the running server can still decrypt.

## Testing

- **Unit tests:**
  - encrypt and decrypt round trip;
  - a blob moved to another line or organisation fails to decrypt;
  - every write path rejects an invalid split.
- **Integration tests, using the existing suites:**
  - every balance, report, ledger, reconciliation and export figure for full and restricted callers is unchanged, given split entries on one side and on both sides;
  - reverse and correct of a split entry;
  - imports with a split;
  - backup and restore of split lines in both the old and the new file format.
- **Dump test:** after the migration, no plain hidden figure appears in a `pg_dump` of the test database. The plan can check this by searching the dump for the seeded hidden values.
- **Migration:** up, down and up on a copy of live data, plus the before/after figure comparison.
- **Web test:** the entry form shows the one-sided split note when only one side is split, and hides it when both sides or neither are split.
