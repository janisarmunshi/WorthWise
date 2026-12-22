"""To-do folders and to-dos."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class FolderCreate(BaseModel):
    name: str = Field(max_length=200)
    project_id: uuid.UUID | None = None


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    project_id: uuid.UUID | None = None  # sent as null = make it Only me


class FolderOut(BaseModel):
    id: uuid.UUID
    name: str
    project_id: uuid.UUID | None
    project_name: str | None
    mine: bool
    can_add: bool
    can_manage: bool
    open_count: int
    is_default: bool


class SharePreview(BaseModel):
    count: int
    message: str


class DefaultFolder(BaseModel):
    folder_id: uuid.UUID


class TodoCreate(BaseModel):
    title: str = Field(max_length=1000)
    folder_id: uuid.UUID | None = None
    due_on: date | None = None
    due_is_month: bool = False
    notes: str | None = Field(default=None, max_length=4000)
    assignee_id: uuid.UUID | None = None


class TodoUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=1000)
    folder_id: uuid.UUID | None = None
    due_on: date | None = None
    due_is_month: bool | None = None
    notes: str | None = Field(default=None, max_length=4000)
    assignee_id: uuid.UUID | None = None
    done: bool | None = None


class TodoOut(BaseModel):
    id: uuid.UUID
    folder_id: uuid.UUID
    title: str
    notes: str | None
    due_on: date | None
    due_is_month: bool
    assignee_id: uuid.UUID | None
    assignee_label: str | None
    done_at: datetime | None
    created_by: uuid.UUID
    created_at: datetime
    mine: bool


class Person(BaseModel):
    user_id: uuid.UUID
    name: str
