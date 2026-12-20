"""Merging three runs of one report (primary, secondary, total) into split columns. Pure."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.schemas.report import DrillRef, ReportColumn, ReportResponse, ReportRow
from app.services.reporting.parts import merge_parts

D = Decimal
META = {"report": "profit-loss", "currency": "INR", "currency_view": "mine", "restricted": False,
        "complete": True}


def _col(key, kind=None):
    return ReportColumn(key=key, label=key.title(), kind=kind or key, currency="INR")


def _row(key, values, *, percent=False, drill=None):
    return ReportRow(key=key, label=key, kind="account", section="s", values=values,
                     drill=drill or [None] * len(values), percent=percent)


def _rep(columns, rows, **extra):
    return ReportResponse(**{**META, **extra}, columns=columns, rows=rows)


def _get(merged, key):
    return next(r for r in merged.rows if r.key == key)


def test_merge_splits_each_column_in_order():
    cols = [_col("total")]
    merged = merge_parts(_rep(cols, [_row("a", [D(70)])]), _rep(cols, [_row("a", [D(30)])]),
                         _rep(cols, [_row("a", [D(100)])]))
    keys = [c.key for c in merged.columns]
    assert keys == ["total~primary", "total~secondary", "total"]
    assert merged.rows[0].values == [D(70), D(30), D(100)]
    assert [c.part for c in merged.columns] == ["primary", "secondary", "total"]
    assert [c.group for c in merged.columns] == ["total", "total", "total"]
    assert [c.kind for c in merged.columns] == ["part", "part", "total"]
    assert [c.label for c in merged.columns] == ["Total"] * 3


def test_merge_total_is_the_sum_of_the_parts_not_the_total_run():
    # trial balance: each part on its own side; the total run would net them on one side
    cols = [_col("total:debit", "debit"), _col("total:credit", "credit")]
    merged = merge_parts(
        _rep(cols, [_row("bank", [D(70), D(0)])]),
        _rep(cols, [_row("bank", [D(0), D(30)])]),
        _rep(cols, [_row("bank", [D(40), D(0)])]),
    )
    assert [c.key for c in merged.columns] == [
        "total:debit~primary", "total:debit~secondary", "total:debit",
        "total:credit~primary", "total:credit~secondary", "total:credit",
    ]
    assert merged.rows[0].values == [D(70), D(0), D(70), D(0), D(30), D(30)]


def test_merge_keeps_a_row_only_one_part_has():
    cols = [_col("total")]
    total = _rep(cols, [_row("a", [D(10)]), _row("c", [D(1)])])
    primary = _rep(cols, [_row("a", [D(5)]), _row("b", [D(50)]), _row("c", [D(1)])])
    secondary = _rep(cols, [_row("a", [D(5)]), _row("b", [D(-50)])])
    merged = merge_parts(primary, secondary, total)
    assert [r.key for r in merged.rows] == ["a", "b", "c"]
    assert _get(merged, "b").values == [D(50), D(-50), D(0)]
    assert _get(merged, "c").values == [D(1), D(0), D(1)]


def test_merge_places_a_new_first_row_first():
    cols = [_col("total")]
    merged = merge_parts(
        _rep(cols, [_row("z", [D(1)]), _row("a", [D(2)])]),
        _rep(cols, []),
        _rep(cols, [_row("a", [D(2)])]),
    )
    assert [r.key for r in merged.rows] == ["z", "a"]


def test_merge_change_columns_use_total():
    cols = [_col("total"), _col("compare"), _col("change"), _col("change_pct")]
    merged = merge_parts(
        _rep(cols, [_row("net", [D(70), D(40), D(30), D(75)]),
                    _row("savings_rate", [D(10), D(5), D(5), None], percent=True)]),
        _rep(cols, [_row("net", [D(30), D(10), D(20), D(200)]),
                    _row("savings_rate", [D(20), D(30), D(-10), None], percent=True)]),
        _rep(cols, [_row("net", [D(100), D(50), D(50), D(100)]),
                    _row("savings_rate", [D(12), D(8), D(4), None], percent=True)]),
    )
    keys = [c.key for c in merged.columns]
    assert keys == ["total~primary", "total~secondary", "total",
                    "compare~primary", "compare~secondary", "compare", "change", "change_pct"]
    assert [c.part for c in merged.columns][-2:] == [None, None]
    net = dict(zip(keys, _get(merged, "net").values, strict=True))
    assert net["total"] == D(100) and net["compare"] == D(50)
    assert net["change"] == D(50) and net["change_pct"] == D(100)
    rate = dict(zip(keys, _get(merged, "savings_rate").values, strict=True))
    assert (rate["change"], rate["change_pct"]) == (D(4), None)


def test_merge_change_pct_is_blank_when_the_previous_total_is_zero():
    cols = [_col("total"), _col("compare"), _col("change"), _col("change_pct")]
    merged = merge_parts(
        _rep(cols, [_row("net", [D(5), D(3), D(2), D(66)])]),
        _rep(cols, [_row("net", [D(5), D(-3), D(8), None])]),
        _rep(cols, [_row("net", [D(10), D(0), D(10), None])]),
    )
    assert merged.rows[0].values[-2:] == [D(10), None]


def test_merge_percent_rows_keep_each_part():
    cols = [_col("total")]
    merged = merge_parts(
        _rep(cols, [_row("savings_rate", [D(10)], percent=True)]),
        _rep(cols, [_row("savings_rate", [None], percent=True)]),
        _rep(cols, [_row("savings_rate", [D(8)], percent=True)]),
    )
    assert merged.rows[0].values == [D(10), None, D(8)]
    assert merged.rows[0].percent is True


def test_merge_blank_cells_stay_blank_and_a_missing_part_counts_as_zero():
    cols = [_col("total:in", "in"), _col("total:net", "net")]
    merged = merge_parts(
        _rep(cols, [_row("opening", [None, D(5)])]),
        _rep(cols, [_row("opening", [None, None])]),
        _rep(cols, [_row("opening", [None, D(5)])]),
    )
    assert merged.rows[0].values == [None, None, None, D(5), D(0), D(5)]


def test_merge_drills_come_from_total_then_primary_then_secondary():
    cols = [_col("total")]
    t_ref = DrillRef(date_to=date(2026, 1, 1), basis="movement")
    p_ref = DrillRef(date_to=date(2026, 2, 1), basis="movement")
    s_ref = DrillRef(date_to=date(2026, 3, 1), basis="movement")
    merged = merge_parts(
        _rep(cols, [_row("a", [D(1)], drill=[p_ref]), _row("b", [D(2)], drill=[p_ref])]),
        _rep(cols, [_row("a", [D(1)], drill=[s_ref]), _row("b", [D(0)], drill=[s_ref])]),
        _rep(cols, [_row("a", [D(2)], drill=[t_ref])]),
    )
    assert _get(merged, "a").drill == [t_ref, t_ref, t_ref]
    assert _get(merged, "b").drill == [p_ref, p_ref, p_ref]


def test_merge_keeps_everything_else_from_total():
    cols = [_col("total")]
    merged = merge_parts(
        _rep(cols, [_row("a", [D(1)])], balanced=False, restricted=True),
        _rep(cols, [_row("a", [D(0)])], balanced=False, restricted=True),
        _rep(cols, [_row("a", [D(1)])], balanced=True, restricted=True),
    )
    assert merged.balanced is True and merged.restricted is True and merged.report == "profit-loss"


def test_merge_of_an_incomplete_report_shows_nothing():
    cols = [_col("total")]
    empty = _rep([], [], complete=False)
    merged = merge_parts(_rep(cols, [_row("a", [D(1)])]), _rep(cols, []), empty)
    assert merged.columns == [] and merged.rows == []
    assert merged.complete is False


def test_merge_total_is_the_sum_of_the_rounded_parts():
    cols = [_col("total")]
    merged = merge_parts(
        _rep(cols, [_row("a", [D("0.005")])]),
        _rep(cols, [_row("a", [D("0.005")])]),
        _rep(cols, [_row("a", [D("0.01")])]),
    )
    assert merged.rows[0].values == [D("0.01"), D("0.01"), D("0.02")]


def test_merge_rounds_to_the_currency_places_and_leaves_percent_rows_alone():
    cols = [_col("total")]
    merged = merge_parts(
        _rep(cols, [_row("a", [D("0.4")]), _row("pct", [D("33.333")], percent=True)]),
        _rep(cols, [_row("a", [D("0.4")]), _row("pct", [D("66.666")], percent=True)]),
        _rep(cols, [_row("a", [D("0.8")]), _row("pct", [D("100")], percent=True)]),
        decimals={"INR": 0},
    )
    assert _get(merged, "a").values == [D(0), D(0), D(0)]
    assert _get(merged, "pct").values == [D("33.333"), D("66.666"), D("100")]
