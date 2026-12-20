"""Turns per-column figures into the report's final columns and rows.

A statement produces, for every row, one list of sub-values per base column (debit and credit,
or cash in, out and net, or just the figure). This module flattens them and adds the change
columns of a comparison.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.schemas.report import DrillRef, ReportColumn, ReportResponse, ReportRow
from app.services.reporting.context import Col, ReportContext

ONE_SUB: tuple[tuple[str | None, str | None], ...] = ((None, None),)

Drill = Callable[[Col, str | None], DrillRef | None]


@dataclass
class Line:
    key: str
    label: str
    kind: str
    section: str
    values: list[list[Decimal | None]]  # [base column][sub column]
    depth: int = 1
    account_id: object = None
    has_children: bool = False
    drill: Drill | None = None
    #: percentages have no meaningful change columns
    is_percent: bool = False


def _compares(cols: Sequence[Col], subs) -> bool:
    return len(subs) == 1 and any(c.kind == "compare" for c in cols)


def build_response(
    rc: ReportContext,
    report: str,
    cols: Sequence[Col],
    lines: Sequence[Line],
    *,
    subs: Sequence[tuple[str | None, str | None]] = ONE_SUB,
    balanced: bool | None = None,
) -> ReportResponse:
    meta = rc.meta(report)
    if not rc.complete:
        # a missing rate shows no figures at all: nothing is ever left out of a total
        return ReportResponse(**meta, columns=[], rows=[], balanced=None)

    compare = _compares(cols, subs)
    columns: list[ReportColumn] = []
    for col in cols:
        for sub, label in subs:
            if sub is None:
                columns.append(col.public())
            else:
                text = label if len(cols) == 1 else f"{col.label}: {label}"
                columns.append(col.public(sub, text))
    if compare:
        columns.append(ReportColumn(key="change", label="Change", kind="change", currency=rc.currency))
        columns.append(ReportColumn(key="change_pct", label="Change %", kind="change_pct"))

    rows = []
    for line in lines:
        values: list[Decimal | None] = []
        drill: list[DrillRef | None] = []
        for col, per_col in zip(cols, line.values):
            for (sub, _label), value in zip(subs, per_col):
                values.append(value)
                drill.append(line.drill(col, sub) if line.drill and value is not None else None)
        if compare:
            current, previous = line.values[0][0], line.values[1][0]
            change = None
            if current is not None and previous is not None:
                change = current - previous
            pct = None
            if change is not None and previous and not line.is_percent:
                pct = change / abs(previous) * 100
            values += [change, pct]
            drill += [None, None]
        rows.append(
            ReportRow(
                key=line.key,
                label=line.label,
                kind=line.kind,
                section=line.section,
                depth=line.depth,
                account_id=line.account_id,
                has_children=line.has_children,
                percent=line.is_percent,
                values=values,
                drill=drill,
            )
        )
    return ReportResponse(**meta, columns=columns, rows=rows, balanced=balanced)
