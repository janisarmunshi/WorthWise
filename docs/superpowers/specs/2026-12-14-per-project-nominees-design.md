# Per-project nominees: design

Date: 2026-12-14. Status: for approval.

## Why

A family's money often sits in separate projects, for example India and UAE, looked after by
different people. Today a nominee is named for the whole organization: once access opens, they
see every project. The owner wants to hand each project to the right person, so a nominee sees
only the projects they were named for (product roadmap 7.3).

## Goals

- The owner names a nominee for **all projects** or for **chosen projects**.
- After handover, a project nominee sees only their projects: entries, balances, reports,
  holdings with their documents, loans, money lent, budgets and vault items, with full
  amounts, read-only. (Templates are tools for entering entries, which needs `transaction.create`;
  no nominee has it, so no nominee sees templates. Decided 2026-12-14.)
- Vault items are released only to open nominees of the item's project (or all-projects nominees).

## Non-goals

- Managers naming nominees. **Decided: owner only**, as today.
- Encryption keys held only by people. **Decided: approach A**, today's server-held envelope
  encryption stays; the server enforces who may open an item.
- Separate waiting periods or inactivity timers per project. Each nominee keeps their own wait and
  inactivity setting; the inactivity timer still runs on the **owner's** absence.

## Anti-goals

- A project nominee seeing anything from another project, or an organization-wide vault item,
  through any screen, report, total or export.
- An existing nominee losing or gaining access because of this change.

## Approaches

1. **Reuse project access (chosen).** An open nominee stops bypassing project checks. Their
   request context reports the nominated projects as accessible at viewer level, with full
   amounts there. Everything that already narrows by project narrows for them with no new code.
2. **A nominee filter in every endpoint.** Duplicates rules that exist, easy to miss one. Rejected.

Encryption: A (server guards) chosen over B (keys held only by people). See non-goals.

## Design

### Data

- `nominee.all_projects` boolean, not null, default true. Existing rows become `true`, so
  nothing changes for anyone already set up.
- New table `nominee_project (id, household_id, nominee_id, project_id)`, unique
  `(nominee_id, project_id)`, cascade on nominee and project delete, household RLS policy like
  other household tables, `ww_app` grants, read by `ww_system` as `nominee` is.
- A nominee with `all_projects = false` whose projects are all deleted sees no project. They
  never fall back to all projects.
- Backup/restore and organization erase include `nominee_project` wherever `nominee` is handled.

### Access (backend, `app/api/deps.py`)

- `get_context` for `X-Nominee-For` loads the open nominee row with its projects and puts on the
  context `nominee_project_ids: frozenset[UUID] | None` (`None` = all projects).
- `sees_all_projects` is true for a nominee only when `nominee_project_ids is None`.
- `accessible_project_ids` returns the nominated projects for a project nominee; they count as
  viewer level only (no editor/manager), so every write check still fails, on top of the
  read-only permission set.
- `can_view_shadow(project)` and `sees_full_amounts(project)` are true for a project nominee on
  their projects only; `sees_full_amounts(None)` (all projects) is false for them.
- New `ctx.sees_org_wide` property: false for a project nominee, true for everyone else. Lists
  that show items without a project (vault, instruments, budgets; templates too, for members, since
  nominees never reach them) also require it for
  those items, and a single-item read or vault reveal of an organization-wide item is 404 for them.
- Soft-deleted projects are never counted as accessible.

### What a project nominee sees

Exactly what a viewer of those projects with full amounts sees, plus vault reveals, minus
organization-wide items. Like any member, they see the shared chart of accounts names; balances
come only from their projects' entries. Reconciliation and other all-projects views stay refused
(they require full amounts everywhere). Exports and the backup file stay owner-only.

### Owner API (`app/api/v1/nominees.py`)

- `POST /nominees` and a new `PATCH /nominees/{id}` accept `all_projects: bool` and
  `project_ids: list[UUID]`. `all_projects = false` needs at least one live project of this
  organization; unknown or deleted ids are 422.
- `GET /nominees` returns `all_projects` and the projects (id and name) for each.
- Changing the projects of an open nominee takes effect on their next request.

### Nominee side

- `GET /nominations` returns the project names for each nomination, so the nominee knows what
  they were named for. Before handover they still see only that they are named and the project
  names, nothing else.
- The read-only view's project picker lists only their projects (it reads `/projects`, which is
  already narrowed). The nominee banner names the projects.

### Emails

- The nomination email and the owner's "access opens on" email name the projects, or say
  "all projects".
- The owner's email when access opens says which projects were opened.

### Screens

- Profile, Nominees (owner): the add form gets "All projects" (default) or "Chosen projects"
  with a checkbox per project; each listed nominee shows "All projects" or the project names and
  an Edit action to change them.
- The vault and instruments forms already allow a project. The Nominees section adds one line:
  "Vault items and instruments without a project go only to all-projects nominees."

## Review focus (what tests must pin)

1. A project nominee gets 404/empty for another project's transactions, holdings, loans,
   lendings, documents and vault items, and for organization-wide vault items and instruments.
2. Report totals and account balances for a project nominee include only their projects.
3. Every write is still refused for a project nominee.
4. Existing nominees (migrated rows) still see all projects.
5. A project nominee whose projects are all deleted sees no projects, not all of them.

## Left to the builder

- Exact migration number (next free), column and index names.
- How the nominee banner lays out the project names.
- Whether `PATCH /nominees/{id}` also edits wait and inactivity (fine either way).
