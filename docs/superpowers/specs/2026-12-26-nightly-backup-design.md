# Nightly database backup (short design)

**Why.** No regular backup runs on the server: the only copies are the ones taken before deploys,
kept with no end date. A bad update, a mistaken deletion or a broken migration found days later
could not be undone, and the privacy notice says deleted data lives on in pre-update copies "until
those copies are removed", which needs a rule.

**Decided with the user.** Copies stay on the server only for now (2026-12-26); an off-site copy can
be added later. Approach: the worker account's own crontab (no root needed), using the dump tool it
may already run as postgres.

**Design.**
1. Every night at 02:15 UTC: dump `worthwise` and `authyantra_prod` (pg_dump custom format) and tar
   the attachment folder, into `/home/worker/backups/nightly/YYYYMMDD/` (folders mode 700).
2. Each dump is checked by listing it with pg_restore (no database touched); a dump that cannot be
   listed counts as a failure.
3. Keep 14 daily copies; the copy made on the 1st of each month is also kept in `monthly/YYYYMM/`
   for 6 months.
4. Pre-update copies (`/opt/worthwise/backup-*`, `/opt/authyantra/backup-*`) older than 30 days
   are removed by the same job.
5. Refuses to run with less than 2 GB free, and never runs twice at once (flock).
6. Failure email: any failure, and a 06:00 UTC check that finds no complete copy for today, emails
   the owner through CountPanda's own mailer. The owner's address lives in a file on the server
   (`/home/worker/backups/alert-to`), never in the repo.
7. Restore drill on the 2nd of each month: the newest worthwise dump is restored into a throwaway
   database, its migration version and table counts checked, then the database is dropped; a
   failure emails the owner.
8. Not included: the `pricestream` database (not CountPanda's), an off-site copy, and the master
   key (never copied by any backup; the owner keeps their own offline copy).

**Approaches considered.** Server only (chosen for now); pull to the owner's PC; encrypted copy to
cloud storage (recommended, deferred by the user).

**Left to the builder.** Script layout, test stubs, exact log format.
