"""Who sees and who may change to-do folders and the to-dos in them.

The rules, in one place, for the API, the morning email and the backup:

* An **Only me** folder (no project, or its project was deleted) is its creator's alone. Everyone else,
  whatever their role (owner, admin, an acting product admin, a nominee), gets 404.
* A **shared** folder is seen by everyone who can open its project; its to-dos are added, edited, ticked
  and moved by those with write access there; it is renamed, re-shared or deleted by its creator or a
  manager of the project.
* **Nominees** never see to-dos. **Acting product admins** may read shared folders and change nothing.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext
from app.models.enums import ProjectAccessLevel
from app.models.project import Project
from app.models.todo import Todo, TodoFolder

ACTING = "to-dos can't be changed while acting as an organization"
NO_WRITE = "no write access to this project"


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "not found")


def refuse_nominee(ctx: RequestContext) -> None:
    if ctx.nominee:
        raise _not_found()


def refuse_acting(ctx: RequestContext) -> None:
    if ctx.acting_as:
        raise HTTPException(status.HTTP_403_FORBIDDEN, ACTING)


async def live_project_ids(db, household_id: uuid.UUID) -> set[uuid.UUID]:
    rows = await db.execute(select(Project.id).where(Project.household_id == household_id, Project.deleted_at.is_(None)))
    return set(rows.scalars())


def is_only_me(folder: TodoFolder, live: set[uuid.UUID]) -> bool:
    return folder.project_id is None or folder.project_id not in live


def sees(ctx: RequestContext, folder: TodoFolder, live: set[uuid.UUID]) -> bool:
    if ctx.nominee:
        return False
    if is_only_me(folder, live):
        return folder.created_by == ctx.user.id
    return ctx.can_access_project(folder.project_id)


def can_add(ctx: RequestContext, folder: TodoFolder, live: set[uuid.UUID]) -> bool:
    if ctx.nominee or ctx.acting_as or not sees(ctx, folder, live):
        return False
    return is_only_me(folder, live) or ctx.can_access_project(folder.project_id, ProjectAccessLevel.editor)


def can_manage(ctx: RequestContext, folder: TodoFolder, live: set[uuid.UUID]) -> bool:
    if ctx.nominee or ctx.acting_as or not sees(ctx, folder, live):
        return False
    if is_only_me(folder, live):
        return folder.created_by == ctx.user.id
    # a shared folder's maker manages it while they can still add to its project; a viewer only sees
    need = ProjectAccessLevel.editor if folder.created_by == ctx.user.id else ProjectAccessLevel.manager
    return ctx.can_access_project(folder.project_id, need)


async def visible_folders(ctx: RequestContext) -> tuple[list[TodoFolder], set[uuid.UUID]]:
    """The caller's folders and the shared folders they can open, with the live project ids."""
    refuse_nominee(ctx)
    live = await live_project_ids(ctx.db, ctx.household_id)
    rows = (await ctx.db.execute(select(TodoFolder).where(TodoFolder.household_id == ctx.household_id))).scalars().all()
    return [f for f in rows if sees(ctx, f, live)], live


async def _load(ctx: RequestContext, folder_id: uuid.UUID) -> tuple[TodoFolder, set[uuid.UUID]]:
    refuse_nominee(ctx)
    folder = (
        await ctx.db.execute(select(TodoFolder).where(TodoFolder.id == folder_id, TodoFolder.household_id == ctx.household_id))
    ).scalar_one_or_none()
    live = await live_project_ids(ctx.db, ctx.household_id)
    if folder is None or not sees(ctx, folder, live):
        raise _not_found()
    return folder, live


async def folder_for_read(ctx: RequestContext, folder_id: uuid.UUID) -> TodoFolder:
    return (await _load(ctx, folder_id))[0]


async def folder_for_tasks(ctx: RequestContext, folder_id: uuid.UUID) -> TodoFolder:
    folder, live = await _load(ctx, folder_id)
    refuse_acting(ctx)
    if not can_add(ctx, folder, live):
        raise HTTPException(status.HTTP_403_FORBIDDEN, NO_WRITE)
    return folder


async def folder_for_manage(ctx: RequestContext, folder_id: uuid.UUID) -> TodoFolder:
    folder, live = await _load(ctx, folder_id)
    refuse_acting(ctx)
    if not can_manage(ctx, folder, live):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only the person who made this folder or a manager of its project can change it")
    return folder


async def todo_for_read(ctx: RequestContext, todo_id: uuid.UUID) -> tuple[Todo, TodoFolder]:
    refuse_nominee(ctx)
    todo = (await ctx.db.execute(select(Todo).where(Todo.id == todo_id, Todo.household_id == ctx.household_id))).scalar_one_or_none()
    if todo is None:
        raise _not_found()
    return todo, await folder_for_read(ctx, todo.folder_id)


def can_hear(member_ctx: RequestContext, folder: TodoFolder, todo: Todo, live: set[uuid.UUID], assignee_can_open: bool = True) -> bool:
    """Whether this person is emailed about this to-do. A to-do for someone who can no longer open the
    project goes to everyone who can, as if it were for nobody."""
    if member_ctx.nominee:
        return False
    if is_only_me(folder, live):
        return folder.created_by == member_ctx.user.id
    if todo.assignee_id is not None and assignee_can_open:
        return todo.assignee_id == member_ctx.user.id and member_ctx.can_access_project(folder.project_id)
    return member_ctx.can_access_project(folder.project_id)
