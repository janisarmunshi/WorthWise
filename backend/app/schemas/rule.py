"""Rule DTOs. See app.services.rules for the supported condition/action field & operator sets and
the evaluation logic.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import RuleStage
from app.schemas.common import ORMModel
from app.services.rules import ACTION_FIELDS, CONDITION_FIELDS, OPERATORS, PATTERN_HELP, safe_pattern


class ConditionInput(BaseModel):
    field: str
    op: str
    value: Any = None

    @field_validator("field")
    @classmethod
    def _check_field(cls, v: str) -> str:
        if v not in CONDITION_FIELDS:
            raise ValueError(f"unknown condition field: {v!r}")
        return v

    @field_validator("op")
    @classmethod
    def _check_op(cls, v: str) -> str:
        if v not in OPERATORS:
            raise ValueError(f"unknown operator: {v!r}")
        return v

    @model_validator(mode="after")
    def _check_pattern(self) -> ConditionInput:
        if self.op == "regex" and safe_pattern(self.value) is None:
            raise ValueError(PATTERN_HELP)
        return self


class ActionInput(BaseModel):
    field: str
    value: Any = None

    @field_validator("field")
    @classmethod
    def _check_field(cls, v: str) -> str:
        if v not in ACTION_FIELDS:
            raise ValueError(f"unknown action field: {v!r}")
        return v


class RuleCreate(BaseModel):
    stage: RuleStage = RuleStage.default
    conditions: list[ConditionInput] = Field(min_length=1)
    actions: list[ActionInput] = Field(min_length=1)
    is_active: bool = True


class RuleUpdate(BaseModel):
    stage: RuleStage | None = None
    conditions: list[ConditionInput] | None = None
    actions: list[ActionInput] | None = None
    is_active: bool | None = None


class RuleRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    stage: RuleStage
    conditions: list[dict]
    actions: list[dict]
    is_active: bool
