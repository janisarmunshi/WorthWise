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
    external_id: str | None = None  # the bank's own id for the line (OFX FITID, cheque no.)


def _decimal(raw: str | None, *, row: int, label: str) -> Decimal:
    text = (raw or "").strip().replace(",", "")
    if not text:
        return Decimal(0)
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ImportError_(f"row {row}: invalid {label} {raw!r}") from exc


def parse_csv(
    content: bytes,
    *,
    date_column: str,
    payee_column: str,
    amount_column: str | None = None,
    debit_column: str | None = None,
    credit_column: str | None = None,
    notes_column: str | None = None,
    reference_column: str | None = None,
    date_format: str = "%Y-%m-%d",
    skip_rows: int = 0,
) -> list[ImportRow]:
    """Parse raw CSV bytes into normalized rows using the caller-supplied column mapping.

    Column names, not fixed positions, since real-world bank CSV exports vary in column order.
    The amount is one signed column, or a debit (money out) and a credit (money in) column as most
    Indian bank statements have. ``skip_rows`` drops lines above the header (account details).
    """
    text = content.decode("utf-8-sig")  # tolerate a BOM, common in bank exports
    if skip_rows > 0:
        text = "\n".join(text.splitlines()[skip_rows:])
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ImportError_("CSV has no header row")
    header = [h.strip() for h in reader.fieldnames]
    reader.fieldnames = header

    if not amount_column and not (debit_column or credit_column):
        raise ImportError_("choose the amount column, or the debit and credit columns")
    for required in (date_column, payee_column, amount_column, debit_column, credit_column, reference_column):
        if required and required not in header:
            raise ImportError_(f"column '{required}' not found in CSV header")

    rows: list[ImportRow] = []
    for i, raw in enumerate(reader, start=1):
        if not any((v or "").strip() for v in raw.values() if isinstance(v, str)):
            continue  # blank line, or a trailing total row with nothing in it
        try:
            parsed_date = datetime.strptime(raw[date_column].strip(), date_format).date()
        except ValueError as exc:
            raise ImportError_(f"row {i}: invalid date {raw[date_column]!r}") from exc

        if amount_column:
            amount = _decimal(raw.get(amount_column), row=i, label="amount")
        else:
            amount = _decimal(raw.get(credit_column) if credit_column else None, row=i, label="credit") - _decimal(
                raw.get(debit_column) if debit_column else None, row=i, label="debit"
            )

        rows.append(
            ImportRow(
                row_number=i,
                date=parsed_date,
                amount=amount,
                payee_name=raw[payee_column].strip(),
                notes=raw[notes_column].strip() if notes_column and raw.get(notes_column) else None,
                account_id=None,
                external_id=(raw.get(reference_column) or "").strip() or None if reference_column else None,
            )
        )
    return rows
