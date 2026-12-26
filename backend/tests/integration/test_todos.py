"""To-dos: folders with Only me or project visibility, a default folder per person, quick add, assigning.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.integration.helpers import TEST_DB_URL

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def test_todo_tables_have_row_security(env):
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        rows = (await s.execute(text(
            "SELECT tablename FROM pg_policies WHERE tablename IN ('todo_folder','todo','todo_pref')"))).scalars().all()
    assert sorted(rows) == ["todo", "todo_folder", "todo_pref"]


# ---- helpers -------------------------------------------------------------------------------------

import re  # noqa: E402
import uuid  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

from app.services import mailer  # noqa: E402
from app.services.nominees import run_due  # noqa: E402
from tests.integration.helpers import API, auth, set_org_currency, signed  # noqa: E402

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage",
         "vault.read", "vault.manage", "transaction.view_shadow", "budget.manage"]
EDITOR = ["transaction.create", "report.view"]
SHARE = "Its {n} to-do{s} will become visible to everyone who can open {p}."


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


class World:
    pass


async def _world(client) -> World:
    """An owner, an admin, and members ed (editor on Home), vi (viewer on Home) and out (no access)."""
    w = World()
    w.org = uuid.uuid4()
    tag = uuid.uuid4().hex[:6]
    w.subs = {k: f"{k}-{tag}" for k in ("own", "adm", "ed", "vi", "out")}
    w.own = auth(signed(w.subs["own"], org_id=w.org, org_role="owner", permissions=OWNER))
    w.adm = auth(signed(w.subs["adm"], org_id=w.org, org_role="admin", permissions=OWNER))
    w.ed = auth(signed(w.subs["ed"], org_id=w.org, org_role="editor", permissions=EDITOR))
    w.vi = auth(signed(w.subs["vi"], org_id=w.org, org_role="editor", permissions=EDITOR))
    w.out = auth(signed(w.subs["out"], org_id=w.org, org_role="editor", permissions=EDITOR))
    await set_org_currency(client, w.own)
    w.home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=w.own)).json()["id"]
    w.shop = (await client.post(f"{API}/projects", json={"name": "Shop"}, headers=w.own)).json()["id"]
    w.ids = {}
    for k in ("own", "adm", "ed", "vi", "out"):
        me = await client.get(f"{API}/me", headers=getattr(w, k))
        assert me.status_code == 200, me.text
        w.ids[k] = me.json()["id"]
    await _grant(client, w, "ed", w.home, "editor")
    await _grant(client, w, "vi", w.home, "viewer")
    return w


async def _grant(client, w, who, project, level):
    r = await client.patch(f"{API}/members/{w.subs[who]}/access",
                           json={"project_access": [{"project_id": project, "access_level": level}]}, headers=w.own)
    assert r.status_code == 200, r.text


async def _folder(client, h, name, project=None):
    r = await client.post(f"{API}/todo-folders", json={"name": name, "project_id": project}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _todo(client, h, title, folder=None, **extra):
    body = {"title": title, **extra}
    if folder:
        body["folder_id"] = folder
    r = await client.post(f"{API}/todos", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _acting(org):
    return auth(signed(f"padm-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), product_admin=True), **{"X-Act-As-Org": str(org)})


async def _open_nominee(client, w, mails, **extra):
    """An all-projects nominee whose access has opened, reading this organization."""
    sub = f"nom-{uuid.uuid4().hex[:6]}"
    nom = auth(signed(sub, org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    await set_org_currency(client, nom)
    email = f"{sub}@example.com"
    r = await client.post(f"{API}/nominees", json={"email": email, **extra}, headers=w.own)
    assert r.status_code == 201, r.text
    body = next(b for to, _s, b in mails if to == email and "nominee?token=" in b)
    token = re.search(r"nominee\?token=([A-Za-z0-9_-]+)", body).group(1)
    assert (await client.post(f"{API}/nominations/accept", json={"token": token}, headers=nom)).status_code == 200
    req = await client.post(f"{API}/nominations/{r.json()['id']}/request", headers=nom)
    await run_due(datetime.fromisoformat(req.json()["opens_at"]) + timedelta(seconds=1))
    view = {**nom, "X-Nominee-For": str(w.org)}
    assert (await client.get(f"{API}/projects", headers=view)).status_code == 200
    return view


# ---- who sees what -------------------------------------------------------------------------------

async def test_only_me_is_hidden_from_everyone_else(env, mails):
    client, _, _ = env
    w = await _world(client)
    mine = await _folder(client, w.ed, "Private")
    t = await _todo(client, w.ed, "Visit Sharmistha Masi", mine, due_on=datetime.now(UTC).date().isoformat())
    nominee = await _open_nominee(client, w, mails)
    for other in (w.own, w.adm, w.vi, _acting(w.org), nominee):
        refused = 403 if "X-Act-As-Org" in other else 404  # support can never change anything
        assert (await client.get(f"{API}/todos", params={"folder_id": mine}, headers=other)).status_code == 404
        assert (await client.patch(f"{API}/todo-folders/{mine}", json={"name": "x"}, headers=other)).status_code == refused
        assert (await client.delete(f"{API}/todo-folders/{mine}", params={"tasks": "delete"}, headers=other)).status_code == refused
        assert (await client.patch(f"{API}/todos/{t['id']}", json={"done": True}, headers=other)).status_code == refused
        assert (await client.delete(f"{API}/todos/{t['id']}", headers=other)).status_code == refused
        assert (await client.post(f"{API}/todos", json={"title": "x", "folder_id": mine}, headers=other)).status_code == refused
        listed = await client.get(f"{API}/todo-folders", headers=other)
        assert mine not in [f["id"] for f in (listed.json() if listed.status_code == 200 else [])]
        soon = await client.get(f"{API}/todos", params={"due_soon": "true", "today": datetime.now(UTC).date().isoformat()}, headers=other)
        assert "Sharmistha" not in soon.text


async def test_shared_folder_follows_project_access(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    assert (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.out)).status_code == 404
    assert (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.vi)).status_code == 200
    r = await client.post(f"{API}/todos", json={"title": "Renew FD", "folder_id": fam}, headers=w.vi)
    assert r.status_code == 403
    t = await _todo(client, w.ed, "Renew FD", fam)
    assert (await client.patch(f"{API}/todos/{t['id']}", json={"done": True}, headers=w.ed)).status_code == 200


async def test_folder_with_deleted_project_is_only_its_creators(env):
    client, sys_sessions, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Shop jobs", w.shop)
    await _grant(client, w, "ed", w.shop, "editor")
    assert (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.ed)).status_code == 200
    async with sys_sessions() as s:  # the app only archives projects; a deleted one exists only in the database
        await s.execute(text("UPDATE project SET deleted_at = now() WHERE id = :p"), {"p": w.shop})
        await s.commit()
    assert (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.ed)).status_code == 404
    assert (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.own)).status_code == 200


async def test_nominee_sees_no_todos(env, mails):
    client, _, _ = env
    w = await _world(client)
    await _folder(client, w.own, "Family", w.home)
    nominee = await _open_nominee(client, w, mails)
    assert (await client.get(f"{API}/todo-folders", headers=nominee)).status_code == 404


async def test_acting_admin_reads_shared_but_cannot_write(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    admin = _acting(w.org)
    assert (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=admin)).status_code == 200
    r = await client.post(f"{API}/todos", json={"title": "x", "folder_id": fam}, headers=admin)
    assert r.status_code == 403 and r.json()["detail"] == "Support access is read-only"


# ---- folders and the default -------------------------------------------------------------------

async def test_first_visit_makes_my_todos_the_default(env):
    client, _, _ = env
    w = await _world(client)
    r = await client.get(f"{API}/todo-folders", headers=w.ed)
    assert r.status_code == 200
    [f] = r.json()
    assert (f["name"], f["project_id"], f["is_default"], f["mine"]) == ("My to-dos", None, True, True)
    assert (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"] == f["id"]


async def test_folder_names_unique_per_person(env):
    client, _, _ = env
    w = await _world(client)
    await _folder(client, w.ed, "Car")
    r = await client.post(f"{API}/todo-folders", json={"name": "Car"}, headers=w.ed)
    assert r.status_code == 409 and r.json()["detail"] == "you already have a folder called Car"
    await _folder(client, w.own, "Car")


async def test_sharing_needs_write_access_to_the_project(env):
    client, _, _ = env
    w = await _world(client)
    r = await client.post(f"{API}/todo-folders", json={"name": "Home jobs", "project_id": w.home}, headers=w.vi)
    assert r.status_code == 403


async def test_share_preview_counts_every_task(env):
    client, _, _ = env
    w = await _world(client)
    f = await _folder(client, w.ed, "Bills")
    await _todo(client, w.ed, "a", f)
    await _todo(client, w.ed, "b", f)
    done = await _todo(client, w.ed, "c", f)
    await client.patch(f"{API}/todos/{done['id']}", json={"done": True}, headers=w.ed)
    r = await client.get(f"{API}/todo-folders/{f}/share-preview", params={"project_id": w.home}, headers=w.ed)
    # done to-dos and their notes become visible too, so the warning counts them
    assert r.json() == {"count": 3, "message": "Its 3 to-dos will become visible to everyone who can open Home."}


async def test_making_a_folder_only_me_clears_for_whom(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    t = await _todo(client, w.own, "Renew FD", fam, assignee_id=w.ids["ed"])
    r = await client.patch(f"{API}/todo-folders/{fam}", json={"project_id": None}, headers=w.own)
    assert r.status_code == 200, r.text
    got = (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.own)).json()
    assert got[0]["assignee_id"] is None
    assert (await client.patch(f"{API}/todos/{t['id']}", json={"done": True}, headers=w.ed)).status_code == 404


async def test_default_falls_back_when_access_drops(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.ed, "Home jobs", w.home)
    assert (await client.put(f"{API}/me/todo-default", json={"folder_id": fam}, headers=w.ed)).status_code == 200
    await _grant(client, w, "ed", w.home, "viewer")
    d = (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"]
    mine = [f for f in (await client.get(f"{API}/todo-folders", headers=w.ed)).json() if f["name"] == "My to-dos"]
    assert d == mine[0]["id"]
    added = await _todo(client, w.ed, "Buy groceries")
    assert added["folder_id"] == d


async def test_the_default_comes_back_when_access_returns(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.ed, "Home jobs", w.home)
    assert (await client.put(f"{API}/me/todo-default", json={"folder_id": fam}, headers=w.ed)).status_code == 200
    await _grant(client, w, "ed", w.home, "viewer")
    assert (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"] != fam
    folders = (await client.get(f"{API}/todo-folders", headers=w.ed)).json()
    assert [f["name"] for f in folders if f["is_default"]] == ["My to-dos"]
    await _grant(client, w, "ed", w.home, "editor")
    assert (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"] == fam
    folders = (await client.get(f"{API}/todo-folders", headers=w.ed)).json()
    assert [f["id"] for f in folders if f["is_default"]] == [fam]


async def test_delete_folder_asks_what_to_do_with_tasks(env):
    client, _, _ = env
    w = await _world(client)
    keep = await _folder(client, w.ed, "Keep")
    a = await _folder(client, w.ed, "A")
    await _todo(client, w.ed, "x", a)
    r = await client.delete(f"{API}/todo-folders/{a}", headers=w.ed)
    assert r.status_code == 409 and r.json()["detail"] == "choose whether to move or delete its to-dos"
    assert (await client.delete(f"{API}/todo-folders/{a}", params={"tasks": "move", "to": keep}, headers=w.ed)).status_code == 204
    assert [t["title"] for t in (await client.get(f"{API}/todos", params={"folder_id": keep}, headers=w.ed)).json()] == ["x"]
    b = await _folder(client, w.ed, "B")
    await _todo(client, w.ed, "y", b)
    assert (await client.delete(f"{API}/todo-folders/{b}", params={"tasks": "delete"}, headers=w.ed)).status_code == 204


async def test_the_default_folder_cannot_be_deleted(env):
    client, _, _ = env
    w = await _world(client)
    d = (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"]
    r = await client.delete(f"{API}/todo-folders/{d}", params={"tasks": "delete"}, headers=w.ed)
    assert r.status_code == 409 and r.json()["detail"] == "this is your default folder; choose another default first"


# ---- to-dos --------------------------------------------------------------------------------------

async def test_quick_add_goes_to_the_default_folder(env):
    client, _, _ = env
    w = await _world(client)
    t = await _todo(client, w.ed, "Buy groceries from Carrefour")
    d = (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"]
    assert t["folder_id"] == d and t["title"] == "Buy groceries from Carrefour" and t["created_at"]


async def test_blank_or_long_title_is_refused(env):
    client, _, _ = env
    w = await _world(client)
    assert (await client.post(f"{API}/todos", json={"title": "   "}, headers=w.ed)).status_code == 422
    assert (await client.post(f"{API}/todos", json={"title": "x" * 201}, headers=w.ed)).status_code == 422
    assert (await client.post(f"{API}/todos", json={"title": "  trimmed  "}, headers=w.ed)).json()["title"] == "trimmed"


async def test_month_due_must_be_the_first(env):
    client, _, _ = env
    w = await _world(client)
    t = await _todo(client, w.ed, "Car service", due_on="2027-02-01", due_is_month=True)
    assert (t["due_on"], t["due_is_month"]) == ("2027-02-01", True)
    r = await client.post(f"{API}/todos", json={"title": "x", "due_on": "2027-02-05", "due_is_month": True}, headers=w.ed)
    assert r.status_code == 422


async def test_for_whom_only_in_shared_folders(env):
    client, _, _ = env
    w = await _world(client)
    r = await client.post(f"{API}/todos", json={"title": "x", "assignee_id": w.ids["own"]}, headers=w.ed)
    assert r.status_code == 422
    fam = await _folder(client, w.own, "Family", w.home)
    r = await client.post(f"{API}/todos", json={"title": "x", "folder_id": fam, "assignee_id": w.ids["out"]}, headers=w.own)
    assert r.status_code == 422 and r.json()["detail"] == "choose someone who can open this project"
    t = await _todo(client, w.own, "Renew FD", fam, assignee_id=w.ids["ed"])
    assert t["assignee_id"] == w.ids["ed"] and t["assignee_label"]


async def test_moving_into_only_me_is_for_the_creator(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    mine = await _folder(client, w.ed, "Mine")
    theirs = await _todo(client, w.own, "Renew FD", fam)
    r = await client.patch(f"{API}/todos/{theirs['id']}", json={"folder_id": mine}, headers=w.ed)
    assert r.status_code == 403
    assert r.json()["detail"] == "only the person who added this to-do can move it into an Only me folder, and only when it is not for someone else"
    own_task = await _todo(client, w.ed, "Pick up papers", fam)
    assert (await client.patch(f"{API}/todos/{own_task['id']}", json={"folder_id": mine}, headers=w.ed)).status_code == 200
    assigned = await _todo(client, w.ed, "Call bank", fam, assignee_id=w.ids["own"])
    assert (await client.patch(f"{API}/todos/{assigned['id']}", json={"folder_id": mine}, headers=w.ed)).status_code == 403


async def test_tick_and_untick(env):
    client, _, _ = env
    w = await _world(client)
    f = await _folder(client, w.ed, "Jobs")
    a = await _todo(client, w.ed, "a", f)
    await _todo(client, w.ed, "b", f)
    done = (await client.patch(f"{API}/todos/{a['id']}", json={"done": True}, headers=w.ed)).json()
    assert done["done_at"] is not None
    assert [t["title"] for t in (await client.get(f"{API}/todos", params={"folder_id": f}, headers=w.ed)).json()] == ["b", "a"]
    assert (await client.patch(f"{API}/todos/{a['id']}", json={"done": False}, headers=w.ed)).json()["done_at"] is None


async def test_due_soon_crosses_folders(env):
    client, _, _ = env
    w = await _world(client)
    today = datetime.now(UTC).date()
    fam = await _folder(client, w.own, "Family", w.home)
    await _todo(client, w.ed, "private soon", due_on=(today + timedelta(days=3)).isoformat())
    await _todo(client, w.ed, "shared soon", fam, due_on=(today + timedelta(days=1)).isoformat())
    await _todo(client, w.ed, "later", due_on=(today + timedelta(days=10)).isoformat())
    await _todo(client, w.ed, "undated")
    got = (await client.get(f"{API}/todos", params={"due_soon": "true", "today": today.isoformat()}, headers=w.ed)).json()
    assert [t["title"] for t in got] == ["shared soon", "private soon"]


async def test_assignee_label_after_losing_access(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    t = await _todo(client, w.own, "Renew FD", fam, assignee_id=w.ids["ed"])
    await _grant(client, w, "ed", w.home, "none")
    got = (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.own)).json()
    assert got[0]["id"] == t["id"] and got[0]["assignee_label"].endswith(" (no longer has access)")


# ---- fixes after the privacy review -------------------------------------------------------------

async def test_only_the_maker_renames_or_reshares_a_folder(env):
    client, _, _ = env
    w = await _world(client)
    await _grant(client, w, "ed", w.home, "manager")
    fam = await _folder(client, w.own, "Family", w.home)
    await _folder(client, w.own, "Lawyer")  # the owner's private folder name must not be testable
    for body in ({"name": "Lawyer"}, {"name": "Anything"}, {"project_id": None}, {"project_id": w.shop}):
        r = await client.patch(f"{API}/todo-folders/{fam}", json=body, headers=w.ed)
        assert r.status_code == 403 and r.json()["detail"] == "only the person who made this folder can rename it or change who sees it"
    r = await client.patch(f"{API}/todo-folders/{fam}", json={"name": "Lawyer"}, headers=w.own)
    assert r.status_code == 409


async def test_a_manager_can_still_delete_a_shared_folder(env):
    client, _, _ = env
    w = await _world(client)
    await _grant(client, w, "ed", w.home, "manager")
    fam = await _folder(client, w.own, "Family", w.home)
    assert (await client.delete(f"{API}/todo-folders/{fam}", headers=w.ed)).status_code == 204


async def test_someone_elses_old_default_does_not_block_deleting(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    assert (await client.put(f"{API}/me/todo-default", json={"folder_id": fam}, headers=w.ed)).status_code == 200
    await _grant(client, w, "ed", w.home, "none")
    assert (await client.delete(f"{API}/todo-folders/{fam}", headers=w.own)).status_code == 204
    d = (await client.get(f"{API}/me/todo-default", headers=w.ed)).json()["folder_id"]
    assert d != fam
    mine = (await client.get(f"{API}/me/todo-default", headers=w.own)).json()["folder_id"]
    r = await client.delete(f"{API}/todo-folders/{mine}", params={"tasks": "delete"}, headers=w.own)
    assert r.status_code == 409 and r.json()["detail"] == "this is your default folder; choose another default first"


async def test_share_preview_only_for_projects_you_can_add_to(env):
    client, _, _ = env
    w = await _world(client)
    f = await _folder(client, w.ed, "Bills")
    r = await client.get(f"{API}/todo-folders/{f}/share-preview", params={"project_id": w.shop}, headers=w.ed)
    assert r.status_code == 403 and "Shop" not in r.text


async def test_resharing_clears_for_whom(env):
    client, _, _ = env
    w = await _world(client)
    await _grant(client, w, "ed", w.shop, "editor")
    fam = await _folder(client, w.own, "Family", w.home)
    await _todo(client, w.own, "Renew FD", fam, assignee_id=w.ids["ed"])
    assert (await client.patch(f"{API}/todo-folders/{fam}", json={"project_id": w.shop}, headers=w.own)).status_code == 200
    got = (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.own)).json()
    assert got[0]["assignee_id"] is None


async def test_who_a_shared_task_can_be_for(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    got = (await client.get(f"{API}/todo-folders/{fam}/people", headers=w.ed)).json()
    ids = {p["user_id"] for p in got}
    assert {w.ids["own"], w.ids["adm"], w.ids["ed"], w.ids["vi"]} <= ids and w.ids["out"] not in ids
    assert all(p["name"] for p in got)
    mine = await _folder(client, w.ed, "Mine")
    assert (await client.get(f"{API}/todo-folders/{mine}/people", headers=w.ed)).json() == []
    assert (await client.get(f"{API}/todo-folders/{fam}/people", headers=w.vi)).status_code == 403



async def test_first_visit_gives_way_to_a_folder_made_a_moment_earlier(env, monkeypatch):
    # the page asks for the folders and the default at once; the other request makes "My to-dos" between this
    # request's look and its insert
    from app.api.v1 import todos as todos_api

    client, sys_sessions, _ = env
    w = await _world(client)
    real = todos_api._name_taken
    raced = False

    async def made_meanwhile(ctx, name, **kw):
        nonlocal raced
        if not raced:
            raced = True
            async with sys_sessions() as s:
                await s.execute(
                    text("INSERT INTO todo_folder (id, household_id, created_by, name) VALUES (gen_random_uuid(), :h, :u, :n)"),
                    {"h": ctx.household_id, "u": ctx.user.id, "n": name},
                )
                await s.commit()
            return False
        return await real(ctx, name, **kw)

    monkeypatch.setattr(todos_api, "_name_taken", made_meanwhile)
    r = await client.get(f"{API}/me/todo-default", headers=w.ed)
    assert r.status_code == 200, r.text
    assert raced
    names = [f["name"] for f in (await client.get(f"{API}/todo-folders", headers=w.ed)).json()]
    assert names == ["My to-dos"]



# ---- fixes after the whole-branch review -------------------------------------------------------------


async def test_a_maker_downgraded_to_viewer_cannot_delete_or_hide_the_shared_folder(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.ed, "School", w.home)
    await _todo(client, w.own, "Pay the fees", fam)
    await _grant(client, w, "ed", w.home, "viewer")
    r = await client.patch(f"{API}/todo-folders/{fam}", json={"project_id": None}, headers=w.ed)
    assert r.status_code == 403, r.text
    r = await client.delete(f"{API}/todo-folders/{fam}", params={"tasks": "delete"}, headers=w.ed)
    assert r.status_code == 403, r.text
    got = (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.own)).json()
    assert [t["title"] for t in got] == ["Pay the fees"]


async def test_editing_a_task_whose_person_lost_access_keeps_them(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    t = await _todo(client, w.own, "Renew FD", fam, assignee_id=w.ids["ed"])
    await _grant(client, w, "ed", w.home, "none")
    r = await client.patch(f"{API}/todos/{t['id']}", json={"title": "Renew the FD", "assignee_id": w.ids["ed"]}, headers=w.own)
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Renew the FD" and r.json()["assignee_id"] == w.ids["ed"]


async def test_a_shared_folder_with_others_todos_cannot_be_made_only_me(env):
    client, _, _ = env
    w = await _world(client)
    fam = await _folder(client, w.own, "Family", w.home)
    await _todo(client, w.own, "Renew FD", fam)
    theirs = await _todo(client, w.ed, "Pay school fees", fam)
    await client.patch(f"{API}/todos/{theirs['id']}", json={"done": True}, headers=w.ed)  # done ones count too
    r = await client.patch(f"{API}/todo-folders/{fam}", json={"project_id": None}, headers=w.own)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "other people's to-dos are in this folder; they move them out or delete them before it can be Only me"
    got = (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=w.ed)).json()
    assert {t["title"] for t in got} == {"Renew FD", "Pay school fees"}
    assert (await client.delete(f"{API}/todos/{theirs['id']}", headers=w.ed)).status_code == 204
    r = await client.patch(f"{API}/todo-folders/{fam}", json={"project_id": None}, headers=w.own)
    assert r.status_code == 200, r.text


# ---- small fixes after release -------------------------------------------------------------------

UNNAMED = "Member without a name"


async def test_a_member_without_a_name_shows_by_email_only_to_managers(env):
    client, _, _ = env
    w = await _world(client)
    sub = f"nn-{uuid.uuid4().hex[:6]}"
    nn = auth(signed(sub, org_id=w.org, org_role="editor", permissions=EDITOR, nameless=True))
    nn_id = (await client.get(f"{API}/me", headers=nn)).json()["id"]
    w.subs["nn"] = sub
    await _grant(client, w, "nn", w.home, "editor")
    fam = await _folder(client, w.own, "Family", w.home)
    await _todo(client, w.own, "Renew FD", fam, assignee_id=nn_id, due_on=datetime.now(UTC).date().isoformat())
    email = f"{sub}@example.com"
    for who, label in (("ed", UNNAMED), ("own", email)):
        h = getattr(w, who)
        people = (await client.get(f"{API}/todo-folders/{fam}/people", headers=h)).json()
        assert {p["user_id"]: p["name"] for p in people}[nn_id] == label
        todos = (await client.get(f"{API}/todos", params={"folder_id": fam}, headers=h)).json()
        assert [t["assignee_label"] for t in todos] == [label]
    soon = (await client.get(f"{API}/todos", params={"due_soon": True}, headers=w.ed)).text
    assert email not in soon


async def test_projects_say_whether_you_can_add_to_them(env):
    client, _, _ = env
    w = await _world(client)
    def flags(rows):
        return {p["id"]: p["can_write"] for p in rows}
    own = flags((await client.get(f"{API}/projects", headers=w.own)).json())
    ed = flags((await client.get(f"{API}/projects", headers=w.ed)).json())
    vi = flags((await client.get(f"{API}/projects", headers=w.vi)).json())
    assert own[w.home] is True and own[w.shop] is True
    assert ed[w.home] is True
    assert vi[w.home] is False
