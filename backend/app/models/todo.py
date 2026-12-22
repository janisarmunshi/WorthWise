"""To-dos: folders that are Only me (no project) or shared in a project, the to-dos in them, and each
person's default folder."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

MY_TODOS = "My to-dos"


class TodoFolder(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "todo_folder"
    __table_args__ = (UniqueConstraint("household_id", "created_by", "name"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    # None = Only me; otherwise everyone who can open this project sees it
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="SET NULL"), nullable=True)


class Todo(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "todo"
    __table_args__ = (Index("ix_todo_household_id_due_on", "household_id", "due_on"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False)
    folder_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("todo_folder.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # a day, or a month (stored as its 1st with due_is_month), or nothing
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_is_month: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    done_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)


class TodoPref(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "todo_pref"
    __table_args__ = (UniqueConstraint("household_id", "user_id"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("todo_folder.id", ondelete="SET NULL"), nullable=True)
