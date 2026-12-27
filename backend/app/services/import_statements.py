"""Bank statement files other than CSV: OFX/QFX and QIF, parsed to the same rows as a CSV."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from app.services.import_csv import ImportError_, ImportRow


def _text(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def detect_format(filename: str | None, content: bytes) -> str:
    """``pdf``, ``ofx``, ``qif`` or ``csv``, from the file's name and then its first bytes."""
    name = (filename or "").lower()
    head = content[:2000].decode("latin-1", errors="ignore").upper()
    if name.endswith(".pdf") or content[:5] == b"%PDF-":
        return "pdf"
    if name.endswith((".ofx", ".qfx")) or "<OFX>" in head or "OFXHEADER" in head:
        return "ofx"
    if name.endswith(".qif") or head.lstrip().startswith("!TYPE") or head.lstrip().startswith("!ACCOUNT"):
        return "qif"
    return "csv"


def _amount(raw: str, *, row: int) -> Decimal:
    text = raw.strip().replace(" ", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")  # decimal comma
    else:
        text = text.replace(",", "")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ImportError_(f"entry {row}: invalid amount {raw!r}") from exc


_TAG = re.compile(r"<([A-Z0-9.]+)>([^<\r\n]*)")


def parse_ofx(content: bytes) -> list[ImportRow]:
    """Every STMTTRN of an OFX 1.x (SGML) or 2.x (XML) file: bank and credit-card statements."""
    text = _text(content)
    blocks = re.split(r"(?i)<STMTTRN>", text)[1:]
    rows: list[ImportRow] = []
    for i, block in enumerate(blocks, start=1):
        block = re.split(r"(?i)</STMTTRN>", block)[0]
        tags: dict[str, str] = {}
        for tag, value in _TAG.findall(block):
            tags.setdefault(tag.upper(), value.strip())
        posted = tags.get("DTPOSTED", "")
        try:
            day = date(int(posted[0:4]), int(posted[4:6]), int(posted[6:8]))
        except (ValueError, IndexError) as exc:
            raise ImportError_(f"entry {i}: invalid date {posted!r}") from exc
        if "TRNAMT" not in tags:
            raise ImportError_(f"entry {i}: no amount")
        name = tags.get("NAME") or tags.get("PAYEE") or tags.get("MEMO") or "Unknown"
        memo = tags.get("MEMO")
        rows.append(
            ImportRow(
                row_number=i, date=day, amount=_amount(tags["TRNAMT"], row=i), payee_name=name,
                notes=memo if memo and memo != name else None, account_id=None,
                external_id=tags.get("FITID") or tags.get("CHECKNUM") or None,
            )
        )
    if not rows:
        raise ImportError_("no transactions found in this OFX file")
    return rows


def _qif_date(raw: str, order: str, *, row: int) -> date:
    text = raw.strip().replace("'", "/").replace(" ", "0")
    parts = [p for p in re.split(r"[/.\-]", text) if p != ""]
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ImportError_(f"entry {row}: invalid date {raw!r}")
    a, b, c = (int(p) for p in parts)
    day, month, year = {"dmy": (a, b, c), "mdy": (b, a, c), "ymd": (c, b, a)}[order]
    if year < 100:
        year += 2000 if year < 70 else 1900
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ImportError_(f"entry {row}: invalid date {raw!r} (is the date order right?)") from exc


def parse_qif(content: bytes, *, date_order: str = "dmy") -> list[ImportRow]:
    """A QIF bank, cash or card file. QIF does not say whether 03/04 is March or April, so the
    order of day, month and year is chosen by the caller."""
    if date_order not in ("dmy", "mdy", "ymd"):
        raise ImportError_("date order must be dmy, mdy or ymd")
    rows: list[ImportRow] = []
    rec: dict[str, str] = {}

    def flush() -> None:
        if not rec:
            return
        n = len(rows) + 1
        if "D" not in rec or "T" not in rec and "U" not in rec:
            raise ImportError_(f"entry {n}: needs a date and an amount")
        name = rec.get("P") or rec.get("M") or "Unknown"
        memo = rec.get("M")
        rows.append(
            ImportRow(
                row_number=n, date=_qif_date(rec["D"], date_order, row=n),
                amount=_amount(rec.get("T") or rec["U"], row=n), payee_name=name,
                notes=memo if memo and memo != name else None, account_id=None,
                external_id=rec.get("N") or None,
            )
        )
        rec.clear()

    for line in _text(content).splitlines():
        line = line.rstrip()
        if not line or line.startswith("!"):
            continue
        if line == "^":
            flush()
            continue
        rec.setdefault(line[0], line[1:].strip())
    flush()  # a last record with no closing ^
    if not rows:
        raise ImportError_("no transactions found in this QIF file")
    return rows
