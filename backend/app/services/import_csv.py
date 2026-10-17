"""CSV transaction import: parse -> normalize -> apply rules -> (preview) -> commit.

Stateless by design: there's no server-side staging table for an in-progress import. The client
uploads once to get a rule-applied preview, lets the user edit rows in the browser, then resubmits
the (possibly edited) row list to actually commit — avoiding a whole new "import session" table
for what is otherwise a two-step UI flow over the same data the client already has in memory.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


class ImportError_(ValueError):
    """Raised for a malformed CSV or column-mapping."""


@dataclass(frozen=True)
class ImportRow:
    row_number: int
    date: date
    amount: Decimal
    payee_name: str
    notes: str | None
    account_id: str | None  # resolved by rules; None until a rule or the user assigns one


def parse_csv(
    content: bytes,
    *,
    date_column: str,
    amount_column: str,
    payee_column: str,
    notes_column: str | None = None,
    date_format: str = "%Y-%m-%d",
) -> list[ImportRow]:
    """Parse raw CSV bytes into normalized rows using the caller-supplied column mapping.

    Column names, not fixed positions, since real-world bank CSV exports vary in column order.
    """
    text = content.decode("utf-8-sig")  # tolerate a BOM, common in bank exports
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ImportError_("CSV has no header row")

    for required in (date_column, amount_column, payee_column):
        if required not in reader.fieldnames:
            raise ImportError_(f"column '{required}' not found in CSV header")

    rows: list[ImportRow] = []
    for i, raw in enumerate(reader, start=1):
        try:
            parsed_date = datetime.strptime(raw[date_column].strip(), date_format).date()
        except ValueError as exc:
            raise ImportError_(f"row {i}: invalid date {raw[date_column]!r}") from exc

        raw_amount = raw[amount_column].strip().replace(",", "")
        try:
            amount = Decimal(raw_amount)
        except InvalidOperation as exc:
            raise ImportError_(f"row {i}: invalid amount {raw[amount_column]!r}") from exc

        rows.append(
            ImportRow(
                row_number=i,
                date=parsed_date,
                amount=amount,
                payee_name=raw[payee_column].strip(),
                notes=raw[notes_column].strip() if notes_column and raw.get(notes_column) else None,
                account_id=None,
            )
        )
    return rows
