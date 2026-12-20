"""Every figure column split into Primary | Secondary | Total (design section 3).

A report is built three times from one cached read: once on each part and once on the whole
amount. ``merge_parts`` lays the three side by side. Each part is converted and cleaned in its own
run, and the Total cell is the sum of the two, so the columns always add up across. A viewer
without secondary access gets 0 in every Secondary cell, so their Total equals their Primary.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select

from app.models.currency import Currency
from app.schemas.report import DrillRef, ReportColumn, ReportResponse, ReportRow
from app.services.reporting.context import ReportContext
from app.services.reporting.values import ZERO, Part

#: comparison columns stay single and are worked out on Total
SINGLE = ("change", "change_pct")
PARTS: tuple[Part, ...] = ("primary", "secondary", "total")


def _split_column(column: ReportColumn) -> list[ReportColumn]:
    if column.key in SINGLE:
        return [column]
    parts = [
        column.model_copy(update={
            "key": f"{column.key}~{part}", "kind": "part", "part": part, "group": column.key,
        })
        for part in ("primary", "secondary")
    ]
    return [*parts, column.model_copy(update={"part": "total", "group": column.key})]


def _row_order(total: ReportResponse, *others: ReportResponse) -> list[str]:
    """Total's rows in order; a row only a part has goes right after its neighbour there."""
    order = [r.key for r in total.rows]
    for run in others:
        before: str | None = None
        for row in run.rows:
            if row.key not in order:
                order.insert(0 if before is None else order.index(before) + 1, row.key)
            before = row.key
    return order


def _cell(row: ReportRow | None, j: int) -> Decimal | None:
    return None if row is None else row.values[j]


def _ref(row: ReportRow | None, j: int) -> DrillRef | None:
    return None if row is None else row.drill[j]


def _round(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def merge_parts[R: ReportResponse](
    primary: R, secondary: R, total: R, decimals: dict[str, int] | None = None
) -> R:
    """The three runs of one report side by side. Pure.

    Each part is rounded to its currency's places (2 when unknown) and Total is the sum of the
    two rounded parts, so what is shown always adds up across. Percent rows are left as they are."""
    decimals = decimals or {}
    if not total.complete:
        return total
    keys = [c.key for c in total.columns]
    assert [c.key for c in primary.columns] == keys == [c.key for c in secondary.columns], (
        "the three runs of a report must have the same columns"
    )
    figures = [j for j, key in enumerate(keys) if key not in SINGLE]
    has_change = len(figures) < len(keys)

    runs = [{r.key: r for r in run.rows} for run in (primary, secondary, total)]
    rows: list[ReportRow] = []
    for key in _row_order(total, primary, secondary):
        p_row, s_row, t_row = (run.get(key) for run in runs)
        base = t_row or p_row or s_row
        assert base is not None
        percent = base.percent
        values: list[Decimal | None] = []
        drill: list[DrillRef | None] = []
        merged_total: dict[int, Decimal | None] = {}
        for j in figures:
            places = decimals.get(total.columns[j].currency or total.currency or "", 2)
            p, s, t = _cell(p_row, j), _cell(s_row, j), _cell(t_row, j)
            if p is None and s is None and t is None:
                trio = [None, None, None]
            elif percent:
                trio = [p, s, t]
            else:
                p = _round(ZERO if p is None else p, places)
                s = _round(ZERO if s is None else s, places)
                trio = [p, s, p + s]
            merged_total[j] = trio[2]
            link = next(
                (r for r in (_ref(t_row, j), _ref(p_row, j), _ref(s_row, j)) if r is not None), None
            )
            values += trio
            drill += [None if v is None else link for v in trio]

        if has_change:  # build_response puts Change and Change % last
            if percent:
                change_cells = [_cell(t_row, keys.index(k)) for k in SINGLE]
            else:
                current, previous = merged_total[figures[0]], merged_total[figures[1]]
                change = pct = None
                if current is not None and previous is not None:
                    change = current - previous
                    if previous:
                        pct = change / abs(previous) * 100
                change_cells = [change, pct]
            values += change_cells
            drill += [None, None]

        rows.append(base.model_copy(update={"values": values, "drill": drill}))

    columns = [part for column in total.columns for part in _split_column(column)]
    return total.model_copy(update={"columns": columns, "rows": rows})


async def split_parts[R: ReportResponse](
    rc: ReportContext, build: Callable[[ReportContext], Awaitable[R]]
) -> R:
    """``build`` run on the primary part, the secondary part and the whole, merged.

    The three runs share ``rc``'s cached ledger read; total runs last, so its ``complete`` counts
    every rate any of them needed."""
    decimals = dict((await rc.ctx.db.execute(select(Currency.code, Currency.decimals))).all())
    runs = []
    try:
        for part in PARTS:
            rc.part = part
            runs.append(await build(rc))
    finally:
        rc.part = "total"
    return merge_parts(*runs, decimals=decimals)
