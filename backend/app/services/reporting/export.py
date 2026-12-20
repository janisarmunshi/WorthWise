"""CSV and Excel renderings of a tabular report. They reformat figures; they never compute them."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from app.schemas.report import ReportResponse, ReportRow
from app.services.csv_safe import safe_text
from app.services.reporting.context import ReportContext

TITLES = {
    "trial-balance": "Trial balance",
    "profit-loss": "Income and expenses",
    "balance-sheet": "Balance sheet",
    "cash-flow-statement": "Cash flow statement",
    "net-worth": "Net worth",
    "analysis": "Spending and income analysis",
}
AS_OF = {"trial-balance", "balance-sheet"}
PART_LABEL = {"primary": "Primary", "secondary": "Secondary", "total": "Total"}


def title_of(report: ReportResponse, variant: dict[str, str]) -> str:
    if report.report == "analysis" and "kind" in variant:
        return "Income analysis" if variant["kind"] == "income" else "Spending analysis"
    return TITLES[report.report]


def header_block(
    rc: ReportContext, report: ReportResponse, variant: dict[str, str]
) -> list[tuple[str, str]]:
    p = rc.params
    if report.report in AS_OF:
        period = f"As of {p.date_to.isoformat()}"
    else:
        start = p.date_from.isoformat() if p.date_from else "the first entry"
        period = f"{start} to {p.date_to.isoformat()}"
    view = {"entered": "As entered", "project": "Project currency"}.get(report.currency_view)
    header = [
        ("Organization", rc.org_name),
        ("Report", title_of(report, variant)),
        ("Period", period),
        ("Currency", report.currency or view or ""),
        ("Projects", ", ".join(pr.name for pr in rc.projects)),
        ("Generated", datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")),
    ]
    if "group_by" in variant:
        header.append(("Grouped by", variant["group_by"]))
    for missing in report.missing_rates:
        header.append(
            ("Missing exchange rate",
             f"{missing.from_currency} to {missing.to_currency} from {missing.on_date.isoformat()}")
        )
    return header


def _column_heads(report: ReportResponse) -> list[str]:
    heads = [
        f"{c.label} ({c.currency})" if c.currency and c.kind != "currency" else c.label
        for c in report.columns
    ]
    return [
        h if c.part is None else f"{h}: {PART_LABEL[c.part]}"
        for h, c in zip(heads, report.columns, strict=True)
    ]


def _places(report: ReportResponse, row: ReportRow, index: int, decimals: dict[str, int]) -> int:
    column = report.columns[index]
    if column.kind == "change_pct" or row.percent or row.key.endswith(("savings_rate", "_pct")):
        return 2
    return decimals.get(column.currency or report.currency or "", 2)


def _round(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def to_csv(
    rc: ReportContext, report: ReportResponse, decimals: dict[str, int], variant: dict[str, str]
) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    for name, text in header_block(rc, report, variant):
        writer.writerow([name, safe_text(text)])
    writer.writerow([])
    if report.complete:
        writer.writerow(["Item", *(safe_text(h) for h in _column_heads(report))])
        for row in report.rows:
            writer.writerow([
                "  " * (row.depth - 1) + safe_text(row.label),
                *(
                    "" if v is None else f"{_round(v, _places(report, row, i, decimals))}"
                    for i, v in enumerate(row.values)
                ),
            ])
    return out.getvalue()


def to_xlsx(
    rc: ReportContext, report: ReportResponse, decimals: dict[str, int], variant: dict[str, str]
) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = title_of(report, variant)[:31]
    for name, text in header_block(rc, report, variant):
        sheet.append([name, safe_text(text)])
    sheet.append([])
    if report.complete:
        sheet.append(["Item", *(safe_text(h) for h in _column_heads(report))])
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True)
        for row in report.rows:
            sheet.append([safe_text(row.label)])
            at = sheet.max_row
            label = sheet.cell(at, 1)
            label.alignment = Alignment(indent=row.depth - 1)
            if row.kind in ("total", "computed"):
                label.font = Font(bold=True)
            for i, value in enumerate(row.values):
                if value is None:
                    continue
                places = _places(report, row, i, decimals)
                cell = sheet.cell(at, i + 2, float(_round(value, places)))
                cell.number_format = "#,##0" + ("." + "0" * places if places else "")
    sheet.column_dimensions["A"].width = 44
    for index in range(2, len(report.columns) + 2):
        sheet.column_dimensions[sheet.cell(1, index).column_letter].width = 18
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
