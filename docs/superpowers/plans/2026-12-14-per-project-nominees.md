# Per-project nominees Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner names each nominee for all projects or for chosen projects; after handover a project nominee reads only those projects, read-only, with full amounts there.

**Architecture:** An open nominee stops bypassing project checks. `get_context` loads the nominee's projects onto `RequestContext.nominee_project_ids` (`None` = all), and the existing project-access methods (`accessible_project_ids`, `can_view_shadow`, `sees_full_amounts`, `balance_view`) answer from it, so every screen that already narrows by project narrows for them. Items without a project (vault, instruments, budgets, templates) need a new `ctx.sees_org_wide`.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, PostgreSQL row-level security; React + TanStack Query; pytest integration tests, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-14-per-project-nominees-design.md`

## Global Constraints

- Only owners name or change nominees (`_owner(ctx)` in `app/api/v1/nominees.py`); never managers.
- Vault encryption is unchanged (server-held envelope keys); access is enforced by the server only.
- Existing nominee rows get `all_projects = true`: no one gains or loses access on upgrade.
- A project nominee whose projects are all deleted sees **no** project, never all of them.
- Nominee permissions stay `NOMINEE_PERMISSIONS` (read only); project nominees count as `viewer` level only.
- Integration tests: `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/ww_test2 ./.venv/Scripts/python.exe -m pytest ... -p no:logging` from `backend/`; 127.0.0.1, never `localhost`; never two runs on one database.
- No quoted currency codes outside `app/db/seed.py` in app code (test independence check).
- Nominees are not part of the backup file; organization erase cascades through `nominee`. `nominee_project` needs no backup/erase code, only `ondelete="CASCADE"` foreign keys.

## Review Focus

1. A project nominee asking for another project's transaction, holding, loan, lending, document or vault item by id: 404 (Task 3 test `test_project_nominee_cannot_read_other_projects`).
2. Report totals, account balances and `/projects` for a project nominee include only their projects (Task 3 test `test_project_nominee_sees_only_their_projects`).
3. Organization-wide vault items and instruments: hidden from lists and 404 by id for a project nominee, visible to an all-projects nominee (Task 3 test `test_org_wide_items_only_for_all_projects_nominees`).
4. Every write still 403 for a project nominee, including on their own project (Task 3 test `test_project_nominee_cannot_write`).
5. All nominated projects deleted: `/projects` is empty and transactions list is empty, not everything (Task 3 test `test_deleted_projects_do_not_widen_access`).

---

### Task 1: Nominee projects in the database

**Files:**
- Create: `backend/migrations/versions/0023_nominee_projects.py`
- Modify: `backend/app/models/nominee.py`, `backend/app/models/__init__.py`, `backend/app/db/rls.py`
- Test: `backend/tests/integration/test_nominees.py`

**Interfaces:**
- Produces: `Nominee.all_projects: Mapped[bool]` (server default true); `NomineeProject(id, household_id, nominee_id, project_id)` table `nominee_project`, unique `(nominee_id, project_id)`, FKs `nominee.id` and `project.id` with `ondelete="CASCADE"`, `household.id` cascade; `Nominee.projects` relationship to `NomineeProject` (`lazy="selectin"`, `cascade="all, delete-orphan"`).

- [ ] **Step 1: Write the failing test** in `test_nominees.py`:

```python
async def test_existing_nominee_defaults_to_all_projects(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails)
    row = next(n for n in (await client.get(f"{API}/nominees", headers=own)).json() if n["id"] == nominee_id)
    assert row["all_projects"] is True and row["projects"] == []
```

- [ ] **Step 2:** Run it: `pytest tests/integration/test_nominees.py::test_existing_nominee_defaults_to_all_projects`. Expected: FAIL (KeyError `all_projects`).
- [ ] **Step 3:** Migration `0023_nominee_projects` (revises `0022_cards_payment_account`): add `nominee.all_projects boolean not null server_default true`; create `nominee_project`; enable RLS with `household_scoped_policy_sql("nominee_project")`; grant `ww_app` SELECT/INSERT/UPDATE/DELETE and `ww_system` SELECT, as `0021_portfolio_depth` does for its tables. Downgrade drops both. Register `"nominee_project"` in `HOUSEHOLD_SCOPED_TABLES` and the model in `app/models/__init__.py`.
- [ ] **Step 4:** Add `all_projects` and `projects: list[{id, name}]` to `NomineeRead` and fill them in `_read` (Task 2 completes the API; here only the read side so the test passes).
- [ ] **Step 5:** Rehearse the migration on a scratch database: upgrade head, downgrade -1, upgrade head. Run the test: PASS. Run `test_nominees.py`: all pass.
- [ ] **Step 6: Commit** `feat(nominees): nominee projects table and all-projects flag (migration 0023)`.

### Task 2: Owner chooses projects; nominee and emails show them

**Files:**
- Modify: `backend/app/api/v1/nominees.py`, `backend/app/services/nominees.py`
- Test: `backend/tests/integration/test_nominees.py`

**Interfaces:**
- Consumes: Task 1 model.
- Produces: `NomineeIn.all_projects: bool = True`, `NomineeIn.project_ids: list[uuid.UUID] = []`; `NomineeUpdate(all_projects: bool, project_ids: list[uuid.UUID])`; `PATCH /nominees/{id}` (owner only) returns `NomineeRead`; `NomineeRead.all_projects: bool`, `NomineeRead.projects: list[ProjectRef]` with `ProjectRef(id: uuid.UUID, name: str)`; `NominationRead.all_projects: bool`, `NominationRead.project_names: list[str]`; `svc.scope_label(all_projects: bool, names: list[str]) -> str` returning `"all projects"` or the names joined with `", "`; `mail_nomination(..., scope: str)`, `mail_request_to_owner(..., scope: str)`, `mail_opened(email, org, scope: str)`.

- [ ] **Step 1: Write the failing tests:**

```python
async def test_owner_names_a_nominee_for_chosen_projects(env, mails):
    r = await client.post(f"{API}/nominees", json={"email": email, "all_projects": False, "project_ids": [india]}, headers=own)
    assert r.status_code == 201 and r.json()["projects"] == [{"id": india, "name": "India"}]
    assert "India" in next(b for to, _s, b in mails if to == email)
    bad = await client.post(f"{API}/nominees", json={"email": "z@example.com", "all_projects": False, "project_ids": []}, headers=own)
    assert bad.status_code == 422
    foreign = await client.post(f"{API}/nominees", json={"email": "w@example.com", "all_projects": False, "project_ids": [str(uuid.uuid4())]}, headers=own)
    assert foreign.status_code == 422

async def test_owner_changes_projects_and_it_applies_next_request(env, mails):
    # open nominee for India; PATCH to UAE; next /projects shows ["UAE"]
    ...
    assert (await client.patch(f"{API}/nominees/{nid}", json={"all_projects": False, "project_ids": [uae]}, headers=editor)).status_code == 403

async def test_nominee_sees_the_project_names_before_handover(env, mails):
    mine = (await client.get(f"{API}/nominations", headers=nom)).json()
    assert mine[0]["all_projects"] is False and mine[0]["project_names"] == ["India"]
```

- [ ] **Step 2:** Run them: FAIL.
- [ ] **Step 3:** Implement: a shared `_set_projects(ctx, n, all_projects, project_ids)` that, when `all_projects` is false, requires at least one id and that every id is a live project of `ctx.household_id` (422 `"choose at least one project of this organization"` otherwise), then replaces `n.projects`. Use it in `add_nominee` and the new `PATCH`. `_read` returns projects sorted by name. `svc.mine` also returns project names (read under the system session; `ww_system` has SELECT on `nominee_project` from Task 1 and on `project`); `accept` and `request_access` fill `all_projects`/`project_names` too.
- [ ] **Step 4:** Emails: build `scope` with `scope_label`; the nomination email says "for {scope} of {org}", the owner's "opens on" email and `mail_opened` name the scope. `run_due` loads the scope per row under its system session.
- [ ] **Step 5:** Run `test_nominees.py`: all pass.
- [ ] **Step 6: Commit** `feat(nominees): owners choose a nominee's projects; nominees and emails name them`.

### Task 3: A project nominee reads only their projects

**Files:**
- Modify: `backend/app/api/deps.py`, `backend/app/api/v1/vaults.py`, `backend/app/api/v1/instruments.py`, `backend/app/api/v1/budgets.py`, `backend/app/api/v1/templates.py`
- Test: `backend/tests/integration/test_nominees.py`

**Interfaces:**
- Consumes: `Nominee.all_projects`, `Nominee.projects` (Task 1); `all_projects`/`project_ids` on `POST /nominees` (Task 2).
- Produces: `RequestContext.nominee_project_ids: frozenset[uuid.UUID] | None = None` (meaningful only when `nominee` is true; `None` = all projects); `RequestContext.sees_org_wide -> bool` (false only for a nominee with `nominee_project_ids is not None`).

Test helper (add to `test_nominees.py`): `async def _open_nominee(client, own, nom, nom_sub, mails, **extra) -> dict` that nominates with `extra` (e.g. `all_projects=False, project_ids=[...]`), requests, runs `run_due` past `opens_at`, and returns the `X-Nominee-For` headers. It sets projects through `POST /nominees` (Task 2).

- [ ] **Step 1: Write the failing tests** (world: owner with projects "India" and "UAE", one posted entry in each, a holding, loan and vault item in each, one vault item and one instrument with no project):

```python
async def test_project_nominee_sees_only_their_projects(env, mails):
    # nominee for India only
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=view)).json()] == ["India"]
    assert {t["project_id"] for t in (await client.get(f"{API}/transactions", headers=view)).json()} == {india}
    # balance sheet total equals the owner's balance sheet with project_ids=[india]
    ...

async def test_project_nominee_cannot_read_other_projects(env, mails):
    for url in (f"/transactions/{uae_txn}", f"/holdings/{uae_holding}", f"/loans/{uae_loan}",
                f"/lendings/{uae_lending}", f"/vaults/{uae_vault}", f"/vaults/{uae_vault}/reveal"):
        assert (await client.get(f"{API}{url}", headers=view)).status_code == 404  # reveal: use its real method

async def test_org_wide_items_only_for_all_projects_nominees(env, mails):
    assert org_vault not in ids(await client.get(f"{API}/vaults", headers=project_view))
    assert (await client.get(f"{API}/vaults/{org_vault}", headers=project_view)).status_code == 404
    assert org_instrument not in ids(await client.get(f"{API}/instruments", headers=project_view))
    assert org_vault in ids(await client.get(f"{API}/vaults", headers=all_view))

async def test_project_nominee_cannot_write(env, mails):
    assert (await client.post(f"{API}/transactions", json=entry_in(india), headers=view)).status_code == 403

async def test_deleted_projects_do_not_widen_access(env, mails):
    # owner deletes India (the nominee's only project)
    assert (await client.get(f"{API}/projects", headers=view)).json() == []
    assert (await client.get(f"{API}/transactions", headers=view)).json() == []
```

Use the real routes and methods of each endpoint (check `app/api/v1/*.py`; the vault reveal is not a GET). Each `...` above is an exact assertion the implementer writes against the seeded world.

- [ ] **Step 2:** Run them. Expected: FAIL (the nominee sees both projects).
- [ ] **Step 3:** In `get_context`'s nominee branch, load the open nominee row (`select(Nominee)` already filtered by household, user and `status == "open"`) and pass `nominee_project_ids=None if n.all_projects else frozenset(p.project_id for p in n.projects)`.
- [ ] **Step 4:** In `RequestContext`: `sees_all_projects` is true for a nominee only when `nominee_project_ids is None`; `accessible_project_ids` returns `set(nominee_project_ids)` for a project nominee when `min_level` is `None` or `viewer`, and `set()` above viewer; `can_view_shadow(p)` for a project nominee is `p in nominee_project_ids` (and `can_view_shadow()` with no project is true, so per-project checks decide); `_shadow_everywhere` is false for a project nominee; add `sees_org_wide`. Deleted projects: `balance_view` already selects live projects; check `/projects` and transaction lists filter `deleted_at` (they do) so an id of a deleted project grants nothing.
- [ ] **Step 5:** In vault, instrument, budget and template list and single-item reads, replace `x.project_id is None or ctx.can_access_project(...)` with `(ctx.sees_org_wide if x.project_id is None else ctx.can_access_project(x.project_id))`; single-item reads return 404 on false. Grep `project_id is None` under `app/api/v1` to find every spot.
- [ ] **Step 6:** Run the five tests: PASS. Run `test_nominees.py`, `test_member_access.py`, `test_balance_visibility.py`, `test_portfolio_depth.py`, `test_lendings.py`: all pass.
- [ ] **Step 7: Commit** `feat(nominees): a project nominee reads only their projects`.

### Task 4: Screens

**Files:**
- Modify: `frontend/src/lib/api.ts`, `frontend/src/components/Nominees.tsx`, `frontend/src/components/Nominations.tsx`, `frontend/src/components/NomineeBanner.tsx`, `frontend/src/lib/nominee.ts`
- Test: `frontend/src/lib/__tests__/nominee.test.ts`

**Interfaces:**
- Consumes: Task 2 API shapes.
- Produces: `NomineeRow.all_projects: boolean`, `NomineeRow.projects: { id: string; name: string }[]`; `Nomination.all_projects: boolean`, `Nomination.project_names: string[]`; `wwApi.addNominee(body)` with `all_projects` and `project_ids`; `wwApi.updateNominee(id, { all_projects, project_ids })`; `scopeText(allProjects: boolean, names: string[]): string` in `lib/nominee.ts` returning `'All projects'` or the names joined with `', '`.

- [ ] **Step 1: Write the failing test:**

```ts
it('describes a nominee scope', () => {
  expect(scopeText(true, [])).toBe('All projects')
  expect(scopeText(false, ['India', 'UAE'])).toBe('India, UAE')
})
```

- [ ] **Step 2:** `npx vitest run src/lib/__tests__/nominee.test.ts`: FAIL.
- [ ] **Step 3:** Nominees form: a radio pair "All projects" (default) / "Chosen projects"; with chosen, one checkbox per project from `wwApi.listProjects` (query key `['projects']` under `useOrgKey`, as elsewhere); Add is disabled until at least one is ticked. Each listed nominee shows `scopeText(...)` and an Edit button opening the same choice inline, saved with `updateNominee`. Add the line "Vault items and instruments without a project go only to all-projects nominees." Nominations: show `scopeText` under the organization name. Banner: "You are viewing {name} ({scope}) as a nominee." using the matching nomination.
- [ ] **Step 4:** `npx tsc --noEmit -p .` clean; `npx vitest run`: all pass.
- [ ] **Step 5: Commit** `feat(ui): choose a nominee's projects; nominees see which projects`.

### Task 5: Whole-branch check

- [ ] **Step 1:** Full backend suite on one test database: all pass (was 451 plus the new tests).
- [ ] **Step 2:** Frontend: `npx tsc --noEmit -p .` and `npx vitest run`: all pass.
- [ ] **Step 3:** Local run in a browser: owner names a nominee for one project; nominee accepts, requests; move `opens_at` in the database and run the timer; nominee sees one project, its vault item, not the other project or the organization-wide vault item.
- [ ] **Step 4:** Review the whole diff (superpowers:requesting-code-review), fix findings, commit.
