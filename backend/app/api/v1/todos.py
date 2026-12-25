"""To-do folders, each person's default folder, and the to-dos in them. Who sees what: ``todo_access``."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext, get_context
from app.models.enums import MemberStatus, ProjectAccessLevel
from app.models.household import HouseholdMember
from app.models.project import Project
from app.models.todo import MY_TODOS, Todo, TodoFolder, TodoPref
from app.models.user import AppUser
from app.schemas.todo import (
    DefaultFolder,
    FolderCreate,
    FolderOut,
    FolderUpdate,
    Person,
    SharePreview,
    TodoCreate,
    TodoOut,
    TodoUpdate,
)
from app.services import todo_access as acc

router = APIRouter(tags=["todos"])

MOVE_REFUSED = "only the person who added this to-do can move it into an Only me folder, and only when it is not for someone else"
NO_ACCESS_LABEL = "{name} (no longer has access)"
UNNAMED = "Member without a name"
OTHERS_INSIDE = "other people's to-dos are in this folder; they move them out or delete them before it can be Only me"
MAKER_ONLY = "only the person who made this folder can rename it or change who sees it"
SOON_DAYS = 7


def _422(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, msg)


def share_message(count: int, project: str) -> str:
    return f"Its {count} to-do{'' if count == 1 else 's'} will become visible to everyone who can open {project}."


def _name(raw: str | None) -> str:
    name = (raw or "").strip()
    if not 1 <= len(name) <= 60:
        raise _422("a folder name is 1 to 60 characters")
    return name


def _title(raw: str | None) -> str:
    title = (raw or "").strip()
    if not title:
        raise _422("type what needs doing")
    if len(title) > 200:
        raise _422("a to-do is at most 200 characters; put the rest in its notes")
    return title


def _due(due_on: date | None, month: bool) -> tuple[date | None, bool]:
    if due_on is None:
        return None, False
    if month and due_on.day != 1:
        raise _422("a month is given as its first day")
    return due_on, month


async def _project_names(ctx: RequestContext) -> dict[uuid.UUID, str]:
    rows = await ctx.db.execute(select(Project.id, Project.name).where(Project.household_id == ctx.household_id))
    return dict(rows.all())


async def _name_taken(ctx: RequestContext, name: str, *, but: uuid.UUID | None = None) -> bool:
    q = select(TodoFolder.id).where(
        TodoFolder.household_id == ctx.household_id, TodoFolder.created_by == ctx.user.id, func.lower(TodoFolder.name) == name.lower()
    )
    if but is not None:
        q = q.where(TodoFolder.id != but)
    return (await ctx.db.execute(q)).first() is not None


async def _pref(ctx: RequestContext) -> TodoPref | None:
    return (
        await ctx.db.execute(select(TodoPref).where(TodoPref.household_id == ctx.household_id, TodoPref.user_id == ctx.user.id))
    ).scalar_one_or_none()


async def default_folder(ctx: RequestContext) -> TodoFolder:
    """The caller's default folder; while they can't add to it, their own Only me "My to-dos".

    Their choice is kept, so the default comes back when their access does."""
    acc.refuse_nominee(ctx)
    acc.refuse_acting(ctx)
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    pref = await _pref(ctx)
    if pref is not None and pref.folder_id is not None:
        f = await ctx.db.get(TodoFolder, pref.folder_id)
        if f is not None and acc.can_add(ctx, f, live):
            return f
    own = (
        await ctx.db.execute(
            select(TodoFolder).where(TodoFolder.household_id == ctx.household_id, TodoFolder.created_by == ctx.user.id)
            .order_by(TodoFolder.created_at)
        )
    ).scalars().all()
    private = [f for f in own if acc.is_only_me(f, live)]
    chosen = next((f for f in private if f.name == MY_TODOS), private[0] if private else None)
    if chosen is None:
        # a page asks for the folders and the default at once: both may get here on a first visit, so the
        # insert gives way to one made a moment earlier and the folder is read back
        name = MY_TODOS
        n = 2
        while await _name_taken(ctx, name):
            name, n = f"{MY_TODOS} {n}", n + 1
        await ctx.db.execute(
            pg_insert(TodoFolder).values(id=uuid.uuid4(), household_id=ctx.household_id, created_by=ctx.user.id, name=name, project_id=None)
            .on_conflict_do_nothing(index_elements=["household_id", "created_by", "name"])
        )
        chosen = (
            await ctx.db.execute(
                select(TodoFolder).where(TodoFolder.household_id == ctx.household_id, TodoFolder.created_by == ctx.user.id, TodoFolder.name == name)
            )
        ).scalar_one()
    if pref is None or pref.folder_id is None:
        # no choice yet, or the chosen folder was deleted: this becomes the choice
        await ctx.db.execute(
            pg_insert(TodoPref).values(id=uuid.uuid4(), household_id=ctx.household_id, user_id=ctx.user.id, folder_id=chosen.id)
            .on_conflict_do_update(index_elements=["household_id", "user_id"], set_={"folder_id": chosen.id})
        )
        if pref is not None:
            await ctx.db.refresh(pref)
    return chosen


async def _folder_out(ctx: RequestContext, folders: list[TodoFolder], live: set[uuid.UUID]) -> list[FolderOut]:
    names = await _project_names(ctx)
    counts = dict(
        (
            await ctx.db.execute(
                select(Todo.folder_id, func.count()).where(Todo.folder_id.in_([f.id for f in folders] or [uuid.uuid4()]), Todo.done_at.is_(None))
                .group_by(Todo.folder_id)
            )
        ).all()
    )
    # the default in use: the chosen one, or "My to-dos" while the chosen one can't take new to-dos
    default_id = None if ctx.acting_as or ctx.nominee or ctx.member is None else (await default_folder(ctx)).id
    out = []
    for f in sorted(folders, key=lambda x: (x.created_by != ctx.user.id, x.name.lower())):
        shared = not acc.is_only_me(f, live)
        out.append(FolderOut(
            id=f.id, name=f.name, project_id=f.project_id if shared else None,
            project_name=names.get(f.project_id) if shared else None, mine=f.created_by == ctx.user.id,
            can_add=acc.can_add(ctx, f, live), can_manage=acc.can_manage(ctx, f, live),
            open_count=counts.get(f.id, 0), is_default=f.id == default_id,
        ))
    return out


# ---- folders -------------------------------------------------------------------------------------

@router.get("/todo-folders", response_model=list[FolderOut])
async def list_folders(ctx: RequestContext = Depends(get_context)) -> list[FolderOut]:
    acc.refuse_nominee(ctx)
    if not ctx.acting_as and ctx.member is not None:
        await default_folder(ctx)  # the first visit makes "My to-dos"
    folders, live = await acc.visible_folders(ctx)
    return await _folder_out(ctx, folders, live)


@router.post("/todo-folders", response_model=FolderOut, status_code=status.HTTP_201_CREATED)
async def create_folder(body: FolderCreate, ctx: RequestContext = Depends(get_context)) -> FolderOut:
    acc.refuse_nominee(ctx)
    acc.refuse_acting(ctx)
    name = _name(body.name)
    if body.project_id is not None:
        _require_project_write(ctx, body.project_id, await acc.live_project_ids(ctx.db, ctx.household_id))
    if await _name_taken(ctx, name):
        raise HTTPException(status.HTTP_409_CONFLICT, f"you already have a folder called {name}")
    f = TodoFolder(household_id=ctx.household_id, created_by=ctx.user.id, name=name, project_id=body.project_id)
    ctx.db.add(f)
    await ctx.db.flush()
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    return (await _folder_out(ctx, [f], live))[0]


def _require_project_write(ctx: RequestContext, project_id: uuid.UUID, live: set[uuid.UUID]) -> None:
    if project_id not in live or not ctx.can_access_project(project_id, ProjectAccessLevel.editor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "you can share a folder only in a project you can add to")


@router.patch("/todo-folders/{folder_id}", response_model=FolderOut)
async def update_folder(folder_id: uuid.UUID, body: FolderUpdate, ctx: RequestContext = Depends(get_context)) -> FolderOut:
    f = await acc.folder_for_manage(ctx, folder_id)
    if f.created_by != ctx.user.id:
        # a manager may delete a shared folder, but its name and who sees it are its maker's: a rename by anyone
        # else could test the names of the maker's private folders, and a re-share could lock the maker out
        raise HTTPException(status.HTTP_403_FORBIDDEN, MAKER_ONLY)
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    sent = body.model_fields_set
    if "name" in sent and body.name is not None:
        name = _name(body.name)
        if await _name_taken(ctx, name, but=f.id):
            raise HTTPException(status.HTTP_409_CONFLICT, f"you already have a folder called {name}")
        f.name = name
    if "project_id" in sent and body.project_id != f.project_id:
        if body.project_id is not None:
            _require_project_write(ctx, body.project_id, live)
        elif not acc.is_only_me(f, live):
            # making it private would hide other people's to-dos from them and drop them from the family backup
            others = (
                await ctx.db.execute(select(Todo.id).where(Todo.folder_id == f.id, Todo.created_by != ctx.user.id).limit(1))
            ).first()
            if others is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, OTHERS_INSIDE)
        f.project_id = body.project_id
        for t in (await ctx.db.execute(select(Todo).where(Todo.folder_id == f.id))).scalars():
            t.assignee_id = None  # re-shared or made private: "for whom" is chosen again
    await ctx.db.flush()
    return (await _folder_out(ctx, [f], live))[0]


@router.get("/todo-folders/{folder_id}/share-preview", response_model=SharePreview)
async def share_preview(folder_id: uuid.UUID, project_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> SharePreview:
    f = await acc.folder_for_manage(ctx, folder_id)
    _require_project_write(ctx, project_id, await acc.live_project_ids(ctx.db, ctx.household_id))
    names = await _project_names(ctx)
    # done to-dos and their notes become visible too, so they are counted
    n = (await ctx.db.execute(select(func.count()).where(Todo.folder_id == f.id))).scalar_one()
    return SharePreview(count=n, message=share_message(n, names[project_id]))


@router.delete("/todo-folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_folder(
    folder_id: uuid.UUID,
    tasks: str | None = Query(default=None, pattern="^(move|delete)$"),
    to: uuid.UUID | None = None,
    ctx: RequestContext = Depends(get_context),
) -> Response:
    f = await acc.folder_for_manage(ctx, folder_id)
    if f.id == (await default_folder(ctx)).id:
        raise HTTPException(status.HTTP_409_CONFLICT, "this is your default folder; choose another default first")
    # anyone else whose default this was falls back to their own "My to-dos" (the link is cleared on delete)
    todos = (await ctx.db.execute(select(Todo).where(Todo.folder_id == f.id))).scalars().all()
    if todos and tasks is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "choose whether to move or delete its to-dos")
    if todos and tasks == "move":
        if to is None or to == f.id:
            raise _422("choose the folder to move its to-dos to")
        target = await acc.folder_for_tasks(ctx, to)
        live = await acc.live_project_ids(ctx.db, ctx.household_id)
        for t in todos:
            _check_move(ctx, t, f, target, live)
            _apply_move(t, f, target, live)
        await ctx.db.flush()
    await ctx.db.delete(f)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/todo-folders/{folder_id}/people", response_model=list[Person])
async def folder_people(folder_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> list[Person]:
    """Who a to-do in this folder can be for: everyone active who can open its project (nobody for Only me)."""
    f = await acc.folder_for_tasks(ctx, folder_id)
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    if acc.is_only_me(f, live):
        return []
    people = await _people(ctx)
    out = [
        Person(user_id=uid, name=_name_of(ctx, u))
        for uid, (m, u) in people.items() if _can_open(ctx, (m, u), f.project_id)
    ]
    return sorted(out, key=lambda p: p.name.lower())


@router.get("/me/todo-default", response_model=DefaultFolder)
async def get_default(ctx: RequestContext = Depends(get_context)) -> DefaultFolder:
    return DefaultFolder(folder_id=(await default_folder(ctx)).id)


@router.put("/me/todo-default", response_model=DefaultFolder)
async def set_default(body: DefaultFolder, ctx: RequestContext = Depends(get_context)) -> DefaultFolder:
    f = await acc.folder_for_tasks(ctx, body.folder_id)
    pref = await _pref(ctx)
    if pref is None:
        pref = TodoPref(household_id=ctx.household_id, user_id=ctx.user.id)
        ctx.db.add(pref)
    pref.folder_id = f.id
    await ctx.db.flush()
    return DefaultFolder(folder_id=f.id)


# ---- to-dos --------------------------------------------------------------------------------------

async def _people(ctx: RequestContext) -> dict[uuid.UUID, tuple[HouseholdMember, AppUser]]:
    rows = (
        await ctx.db.execute(
            select(HouseholdMember, AppUser).join(AppUser, AppUser.id == HouseholdMember.user_id)
            .where(HouseholdMember.household_id == ctx.household_id).options(selectinload(HouseholdMember.project_access))
        )
    ).all()
    return {u.id: (m, u) for m, u in rows}


def _name_of(ctx: RequestContext, user: AppUser) -> str:
    """A member's name; with none on their sign-in, their email only for people who manage members."""
    if (user.display_name or "").strip():
        return user.display_name.strip()
    if user.email and ctx.has_permission("member.manage"):
        return user.email
    return UNNAMED


def _can_open(ctx: RequestContext, person: tuple[HouseholdMember, AppUser] | None, project_id: uuid.UUID) -> bool:
    if person is None or person[0].status != MemberStatus.active:
        return False
    from app.services.reminders import member_context

    return member_context(ctx.db, person[1], person[0]).can_access_project(project_id)


def _label(ctx, people, folder: TodoFolder, live, assignee_id: uuid.UUID | None) -> str | None:
    if assignee_id is None:
        return None
    person = people.get(assignee_id)
    name = _name_of(ctx, person[1]) if person else "someone"
    if acc.is_only_me(folder, live) or not _can_open(ctx, person, folder.project_id):
        return NO_ACCESS_LABEL.format(name=name)
    return name


def _out(ctx, t: Todo, folder: TodoFolder, live, people) -> TodoOut:
    return TodoOut(
        id=t.id, folder_id=t.folder_id, title=t.title, notes=t.notes, due_on=t.due_on, due_is_month=t.due_is_month,
        assignee_id=t.assignee_id, assignee_label=_label(ctx, people, folder, live, t.assignee_id), done_at=t.done_at,
        created_by=t.created_by, created_at=t.created_at, mine=t.created_by == ctx.user.id,
    )


def _sort_key(t: Todo):
    return (t.done_at is not None, (t.due_on or date.max) if t.done_at is None else date.min,
            -(t.done_at.timestamp()) if t.done_at else 0, t.created_at or datetime.min.replace(tzinfo=UTC))


@router.get("/todos", response_model=list[TodoOut])
async def list_todos(
    folder_id: uuid.UUID | None = None,
    due_soon: bool = False,
    today: date | None = None,
    ctx: RequestContext = Depends(get_context),
) -> list[TodoOut]:
    acc.refuse_nominee(ctx)
    people = await _people(ctx)
    if due_soon:
        folders, live = await acc.visible_folders(ctx)
        by_id = {f.id: f for f in folders}
        end = (today or datetime.now(UTC).date()) + timedelta(days=SOON_DAYS)
        rows = (
            await ctx.db.execute(
                select(Todo).where(Todo.folder_id.in_(list(by_id) or [uuid.uuid4()]), Todo.done_at.is_(None),
                                   Todo.due_on.is_not(None), Todo.due_on <= end)
            )
        ).scalars().all()
        rows = sorted(rows, key=lambda t: (t.due_on, t.created_at))
        return [_out(ctx, t, by_id[t.folder_id], live, people) for t in rows]
    if folder_id is None:
        raise _422("choose a folder")
    folder = await acc.folder_for_read(ctx, folder_id)
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    rows = (await ctx.db.execute(select(Todo).where(Todo.folder_id == folder.id))).scalars().all()
    return [_out(ctx, t, folder, live, people) for t in sorted(rows, key=_sort_key)]


async def _check_assignee(ctx, folder: TodoFolder, live, assignee_id: uuid.UUID | None) -> uuid.UUID | None:
    if assignee_id is None:
        return None
    if acc.is_only_me(folder, live):
        if assignee_id == folder.created_by:
            return None
        raise _422("a to-do in an Only me folder can't be for someone else")
    people = await _people(ctx)
    if not _can_open(ctx, people.get(assignee_id), folder.project_id):
        raise _422("choose someone who can open this project")
    return assignee_id


def _check_move(ctx, t: Todo, src: TodoFolder, dst: TodoFolder, live) -> None:
    if acc.is_only_me(dst, live) and not acc.is_only_me(src, live):
        if t.created_by != ctx.user.id or t.assignee_id not in (None, ctx.user.id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, MOVE_REFUSED)


def _apply_move(t: Todo, src: TodoFolder, dst: TodoFolder, live) -> None:
    if not acc.is_only_me(src, live) and src.id != dst.id:
        t.assignee_id = None  # moving out of a shared folder clears "for whom"
    t.folder_id = dst.id


@router.post("/todos", response_model=TodoOut, status_code=status.HTTP_201_CREATED)
async def create_todo(body: TodoCreate, ctx: RequestContext = Depends(get_context)) -> TodoOut:
    acc.refuse_nominee(ctx)
    folder = await acc.folder_for_tasks(ctx, body.folder_id) if body.folder_id else await default_folder(ctx)
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    due_on, month = _due(body.due_on, body.due_is_month)
    t = Todo(
        household_id=ctx.household_id, folder_id=folder.id, created_by=ctx.user.id, title=_title(body.title),
        notes=(body.notes or "").strip() or None, due_on=due_on, due_is_month=month,
        assignee_id=await _check_assignee(ctx, folder, live, body.assignee_id),
    )
    ctx.db.add(t)
    await ctx.db.flush()
    return _out(ctx, t, folder, live, await _people(ctx))


@router.patch("/todos/{todo_id}", response_model=TodoOut)
async def update_todo(todo_id: uuid.UUID, body: TodoUpdate, ctx: RequestContext = Depends(get_context)) -> TodoOut:
    t, folder = await acc.todo_for_read(ctx, todo_id)
    folder = await acc.folder_for_tasks(ctx, folder.id)
    live = await acc.live_project_ids(ctx.db, ctx.household_id)
    sent = body.model_fields_set
    moved = False
    if "folder_id" in sent and body.folder_id is not None and body.folder_id != folder.id:
        dst = await acc.folder_for_tasks(ctx, body.folder_id)
        _check_move(ctx, t, folder, dst, live)
        _apply_move(t, folder, dst, live)
        folder, moved = dst, True
    if "title" in sent:
        t.title = _title(body.title)
    if "notes" in sent:
        t.notes = (body.notes or "").strip() or None
    if "due_on" in sent or "due_is_month" in sent:
        due_on = body.due_on if "due_on" in sent else t.due_on
        month = body.due_is_month if body.due_is_month is not None else (t.due_is_month if "due_on" not in sent else False)
        t.due_on, t.due_is_month = _due(due_on, bool(month))
    if "assignee_id" in sent and not (body.assignee_id == t.assignee_id and not moved):
        # an unchanged person is kept even if they have since lost access; the label already says so
        t.assignee_id = await _check_assignee(ctx, folder, live, body.assignee_id)
    if "done" in sent and body.done is not None:
        if body.done and t.done_at is None:
            t.done_at, t.done_by = datetime.now(UTC), ctx.user.id
        elif not body.done:
            t.done_at, t.done_by = None, None
    await ctx.db.flush()
    return _out(ctx, t, folder, live, await _people(ctx))


@router.delete("/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo(todo_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> Response:
    t, folder = await acc.todo_for_read(ctx, todo_id)
    await acc.folder_for_tasks(ctx, folder.id)
    await ctx.db.delete(t)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
