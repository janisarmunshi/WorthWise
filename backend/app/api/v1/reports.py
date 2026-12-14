"""Financial reports. All figures come from ``app.services.reporting`` (design section 7).

Access: reports that show balances (trial balance, balance sheet, cash flow statement) need
access to every project (ruling R23); the others are clamped to the caller's projects. Amounts are
always the caller's visible amounts.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household
from app.models.currency import Currency
from app.models.enums import AccountType
from app.schemas.report import (
    RevaluationReport,
    RevaluationRow,
    AnalysisReport,
    CalendarReport,
    EntriesReport,
    FxDifferenceReport,
    NetWorthReport,
    ReportResponse,
)
from app.services.reporting import analysis, drilldown, export, revaluation, statements
from app.services.reporting.columns import month_end
from app.services.reporting.context import ReportContext, ReportParams, build_context

router = APIRouter(tags=["reports"])


def report_params(
    date_to: date = Query(...),
    date_from: date | None = Query(default=None),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    currency_view: str = Query(default="mine", pattern="^(entered|project|mine|other)$"),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    compare: str = Query(default="none", pattern="^(none|previous|year)$"),
    columns: str = Query(default="total", pattern="^(total|month|quarter|year|project)$"),
    depth: int | None = Query(default=None, ge=1, le=10),
    show_zero: bool = Query(default=False),
    primary_only: bool = Query(default=False),
) -> ReportParams:
    return ReportParams(
        date_to=date_to,
        date_from=date_from,
        project_ids=project_ids,
        currency_view=currency_view,
        currency=currency,
        compare=compare,
        columns=columns,
        depth=depth,
        show_zero=show_zero,
        primary_only=primary_only,
    )


async def _context(
    ctx: RequestContext, params: ReportParams, balances_report: str | None = None
) -> ReportContext:
    return await build_context(ctx, params, balances_report=balances_report)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def export_format(
    format: str | None = Query(default=None, pattern="^(csv|xlsx)$"),
) -> str | None:
    return format


async def _deliver(rc: ReportContext, report, fmt: str | None, variant: dict[str, str] | None = None):
    """The report as JSON, or as a CSV / Excel download."""
    if fmt is None:
        return report
    decimals = dict((await rc.ctx.db.execute(select(Currency.code, Currency.decimals))).all())
    variant = variant or {}
    stem = "-".join([report.report, *variant.values()])
    name = f"{stem}-{rc.params.date_to.isoformat()}.{fmt}"
    if fmt == "csv":
        body, media = export.to_csv(rc, report, decimals, variant), "text/csv"
    else:
        body, media = export.to_xlsx(rc, report, decimals, variant), XLSX
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/reports/trial-balance", response_model=ReportResponse)
async def trial_balance_report(
    params: ReportParams = Depends(report_params),
    fmt: str | None = Depends(export_format),
    ctx: RequestContext = Depends(require_household),
):
    rc = await _context(ctx, params, "trial balance")
    return await _deliver(rc, await statements.trial_balance(rc), fmt)


@router.get("/reports/profit-loss", response_model=ReportResponse)
async def profit_loss_report(
    params: ReportParams = Depends(report_params),
    fmt: str | None = Depends(export_format),
    ctx: RequestContext = Depends(require_household),
):
    rc = await _context(ctx, params)
    return await _deliver(rc, await statements.profit_loss(rc), fmt)


@router.get("/reports/balance-sheet", response_model=ReportResponse)
async def balance_sheet_report(
    params: ReportParams = Depends(report_params),
    fmt: str | None = Depends(export_format),
    ctx: RequestContext = Depends(require_household),
):
    rc = await _context(ctx, params, "balance sheet")
    return await _deliver(rc, await statements.balance_sheet(rc), fmt)


@router.get("/reports/revaluation", response_model=RevaluationReport)
async def revaluation_report(
    date_to: date = Query(...),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    ctx: RequestContext = Depends(require_household),
) -> RevaluationReport:
    """Foreign-currency balances at the rates they were booked at and at the rate on ``date_to``:
    the unrealised exchange gain or loss on each. Shown only; nothing is posted."""
    params = ReportParams(
        date_to=date_to, date_from=None, project_ids=project_ids,
        currency_view="other" if currency else "mine", currency=currency, compare="none", columns="total",
        depth=None, show_zero=False, primary_only=False,
    )
    rc = await _context(ctx, params, "revaluation")
    target, rows = await revaluation.revaluation(rc)
    gains = lambda kind: sum((r.gain for r in rows if r.type == kind and r.gain is not None), Decimal(0))  # noqa: E731
    return RevaluationReport(
        currency=target, date_to=date_to, rows=[RevaluationRow(**r.__dict__) for r in rows],
        gain_on_assets=gains("asset"), gain_on_liabilities=gains("liability"),
        total_gain=gains("asset") + gains("liability"), missing_rates=rc.missing(),
    )


@router.get("/reports/cash-flow-statement", response_model=ReportResponse)
async def cash_flow_statement_report(
    params: ReportParams = Depends(report_params),
    fmt: str | None = Depends(export_format),
    ctx: RequestContext = Depends(require_household),
):
    rc = await _context(ctx, params, "cash flow statement")
    return await _deliver(rc, await statements.cash_flow_statement(rc), fmt)


@router.get("/reports/net-worth", response_model=NetWorthReport)
async def net_worth_report(
    params: ReportParams = Depends(report_params),
    fmt: str | None = Depends(export_format),
    ctx: RequestContext = Depends(require_household),
):
    rc = await _context(ctx, params, "net worth")
    return await _deliver(rc, await analysis.net_worth(rc), fmt)


@router.get("/reports/analysis", response_model=AnalysisReport)
async def analysis_report(
    kind: str = Query(default="expense", pattern="^(expense|income)$"),
    group_by: str = Query(default="category", pattern="^(category|payee|project|month)$"),
    params: ReportParams = Depends(report_params),
    fmt: str | None = Depends(export_format),
    ctx: RequestContext = Depends(require_household),
):
    rc = await _context(ctx, params)
    report = await analysis.analysis(rc, AccountType(kind), group_by)
    return await _deliver(rc, report, fmt, {"kind": kind, "group_by": group_by})


@router.get("/reports/calendar", response_model=CalendarReport)
async def calendar_report(
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    currency_view: str = Query(default="mine", pattern="^(project|mine|other)$"),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    primary_only: bool = Query(default=False),
    ctx: RequestContext = Depends(require_household),
):
    year, mo = (int(part) for part in month.split("-"))
    params = ReportParams(
        date_from=date(year, mo, 1), date_to=month_end(year, mo), project_ids=project_ids,
        currency_view=currency_view, currency=currency, primary_only=primary_only,
    )
    rc = await _context(ctx, params)
    if rc.multi is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="the calendar needs a single currency",
        )
    return await analysis.calendar_report(rc)


def entry_filter(
    account_id: uuid.UUID | None = Query(default=None),
    include_descendants: bool = Query(default=True),
    account_type: str | None = Query(
        default=None, pattern="^(asset|liability|equity|income|expense)$"
    ),
    basis: str = Query(default="movement", pattern="^(movement|closing|surplus|fx_diff)$"),
    cash_only: bool = Query(default=False),
    side: str | None = Query(default=None, pattern="^(in|out)$"),
    payee_key: str | None = Query(default=None, max_length=210),
    project_id: uuid.UUID | None = Query(default=None),
    txn_currency: str | None = Query(default=None, min_length=3, max_length=3),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> drilldown.EntryFilter:
    return drilldown.EntryFilter(
        account_id=account_id,
        include_descendants=include_descendants,
        account_type=account_type,
        basis=basis,
        cash_only=cash_only,
        side=side,
        payee_key=payee_key,
        project_id=project_id,
        txn_currency=txn_currency,
        limit=limit,
        offset=offset,
    )


@router.get("/reports/entries", response_model=EntriesReport)
async def report_entries(
    params: ReportParams = Depends(report_params),
    wanted: drilldown.EntryFilter = Depends(entry_filter),
    ctx: RequestContext = Depends(require_household),
):
    # a balance or a cash movement is a balance-sheet figure, with the same access rule
    needs_all = "this figure" if wanted.basis == "closing" or wanted.cash_only else None
    return await drilldown.entries(await _context(ctx, params, needs_all), wanted)


@router.get("/reports/exchange-difference", response_model=FxDifferenceReport)
async def report_exchange_difference(
    params: ReportParams = Depends(report_params),
    wanted: drilldown.EntryFilter = Depends(entry_filter),
    ctx: RequestContext = Depends(require_household),
):
    return await drilldown.exchange_difference(
        await _context(ctx, params, "balance sheet"), wanted
    )
