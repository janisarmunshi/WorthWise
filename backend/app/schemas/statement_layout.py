"""Statement layout DTOs: label words and where each figure sits, never amounts from a statement."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services.statement_layouts import FIGURES, clean_label


class AnchorIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    where: Literal["same_line", "below"]
    index: int = Field(default=0, ge=0, le=20)

    @field_validator("label")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = clean_label(value)
        if not cleaned:
            raise ValueError("a label needs words, not only numbers or signs")
        return cleaned


def _check_anchors(anchors: dict[str, AnchorIn]) -> dict[str, AnchorIn]:
    unknown = set(anchors) - set(FIGURES)
    if unknown:
        raise ValueError(f"unknown figure: {', '.join(sorted(unknown))}")
    if "total_due" not in anchors:
        raise ValueError("a layout needs the total amount due")
    return anchors


class LayoutIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    bank: str = Field(default="", max_length=80)
    anchors: dict[str, AnchorIn]

    _anchors = field_validator("anchors")(classmethod(lambda cls, v: _check_anchors(v)))


class LayoutPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    bank: str | None = Field(default=None, max_length=80)
    anchors: dict[str, AnchorIn] | None = None

    _anchors = field_validator("anchors")(classmethod(lambda cls, v: v if v is None else _check_anchors(v)))


class LayoutRead(BaseModel):
    id: uuid.UUID
    name: str
    bank: str
    status: str
    own: bool
    anchors: dict
    admin_note: str | None = None


class CardLayoutIn(BaseModel):
    layout_id: uuid.UUID | None = None


class PieceOut(BaseModel):
    x0: float
    x1: float
    text: str


class OtherLine(BaseModel):
    text: str
    pieces: list[PieceOut]
    above: OtherLine | None = None


class PieceIn(BaseModel):
    x0: float
    x1: float
    text: str = Field(max_length=100)


class LineIn(BaseModel):
    text: str = Field(max_length=300)
    pieces: list[PieceIn] = Field(max_length=60)
    above: LineIn | None = None


class CheckIn(BaseModel):
    """The statement's other lines and row amounts the browser already holds from its preview."""

    other_lines: list[LineIn] = Field(max_length=200)
    amounts: list[Decimal] = Field(max_length=5000)


class CheckOut(BaseModel):
    name: str
    statement: Decimal
    read: Decimal
    difference: Decimal
    ok: bool


class Totals(BaseModel):
    layout_id: uuid.UUID
    layout_name: str | None
    # the card's layout was a shared one that has been withdrawn: choose another
    withdrawn: bool = False
    figures: dict[str, Decimal | None] = Field(default_factory=dict)
    checks: list[CheckOut] = Field(default_factory=list)


class SuggestedLayout(BaseModel):
    id: uuid.UUID
    name: str
    bank: str
