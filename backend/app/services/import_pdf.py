"""Read a credit card statement PDF into import rows.

A transaction line starts with a date and ends with an amount, optionally marked CR (a payment or
refund; anything else is a charge). A long number right after the date is kept as the bank's
reference; numbers between the description and the amount (reward points, an international amount)
are dropped. A line that starts with a date but does not fit is listed as unread, never dropped.

Charges come out positive and credits negative: on a card (a liability) a positive import amount
raises what is owed, the same sign rule the CSV import uses.

Text is read locally with pdfminer.six; nothing leaves the server. No OCR: a scanned statement
(pictures, no text) is refused.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pdfminer.layout import LAParams, LTTextContainer, LTTextLine
from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.converter import PDFPageAggregator
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser, PDFSyntaxError
from pdfminer.psparser import PSException

from app.services.import_csv import ImportError_, ImportRow

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 50
TIME_LIMIT_SECONDS = 20
# text pieces whose baselines are this close (in points) are one printed line
_SAME_LINE = 3.0


class PasswordNeeded(Exception):
    """The PDF is locked. ``wrong`` is True when a password was given and did not open it."""

    def __init__(self, wrong: bool) -> None:
        super().__init__("this statement is locked")
        self.wrong = wrong


@dataclass
class PdfStatement:
    rows: list[ImportRow] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)


def _page_lines(layout) -> list[str]:
    pieces: list[tuple[float, float, str]] = []

    def walk(obj) -> None:
        if isinstance(obj, LTTextLine):
            text = obj.get_text().strip()
            if text:
                pieces.append((obj.y0, obj.x0, text))
        elif isinstance(obj, LTTextContainer) or hasattr(obj, "__iter__"):
            for child in obj:
                walk(child)

    walk(layout)
    # top of the page first; pieces on the same baseline joined left to right
    pieces.sort(key=lambda p: (-p[0], p[1]))
    lines: list[list[tuple[float, float, str]]] = []
    for piece in pieces:
        if lines and abs(lines[-1][0][0] - piece[0]) <= _SAME_LINE:
            lines[-1].append(piece)
        else:
            lines.append([piece])
    return ["  ".join(t for _, _, t in sorted(line, key=lambda p: p[1])) for line in lines]


def read_lines(content: bytes, password: str | None = None) -> list[str]:
    """Every printed line of the PDF, page by page."""
    if len(content) > MAX_PDF_BYTES:
        raise ImportError_("a PDF statement can be at most 10 MB")
    try:
        parser = PDFParser(io.BytesIO(content))
        doc = PDFDocument(parser, password=password or "")
    except PDFPasswordIncorrect as exc:
        raise PasswordNeeded(wrong=bool(password)) from exc
    except (PDFSyntaxError, PSException, ValueError, KeyError, TypeError) as exc:
        raise ImportError_("this file could not be read as a PDF") from exc
    try:
        pages = list(PDFPage.create_pages(doc))
    except (PDFSyntaxError, PSException, ValueError, KeyError, TypeError) as exc:
        raise ImportError_("this file could not be read as a PDF") from exc
    if len(pages) > MAX_PAGES:
        raise ImportError_(f"a PDF statement can have at most {MAX_PAGES} pages")
    manager = PDFResourceManager()
    device = PDFPageAggregator(manager, laparams=LAParams())
    interpreter = PDFPageInterpreter(manager, device)
    lines: list[str] = []
    try:
        for page in pages:
            interpreter.process_page(page)
            lines.extend(_page_lines(device.get_result()))
    except (PDFSyntaxError, PSException, ValueError, KeyError, TypeError) as exc:
        raise ImportError_("this file could not be read as a PDF") from exc
    if not lines:
        raise ImportError_(
            "this PDF has no text (it may be a scanned picture); download the statement again from the bank's website"
        )
    return lines


_DATE = r"(?P<date>\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})|\d{1,2} [A-Za-z]{3,9},? \d{4})"
_START = re.compile(rf"^\s*{_DATE}\s+(?P<rest>.*)$")
_END = re.compile(r"^(?P<body>.*?)\s+(?P<amount>\d[\d,]*\.\d{2})\s*(?P<side>CR|Cr|cr|DR|Dr|dr)?\s*$")
_REFERENCE = re.compile(r"^(?P<ref>\d{6,})\s+(?P<rest>.*)$")
_NUMBER = re.compile(r"^[-+]?\d[\d,]*(?:\.\d+)?$")
_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d %B %Y")


def _date(text: str) -> date | None:
    cleaned = text.replace(",", "")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def parse_lines(lines: list[str]) -> tuple[list[ImportRow], list[str]]:
    """Transaction rows and the dated lines that could not be read."""
    rows: list[ImportRow] = []
    unread: list[str] = []
    for raw in lines:
        line = " ".join(raw.split())
        start = _START.match(line)
        if not start:
            continue
        day = _date(start.group("date"))
        end = _END.match(start.group("rest"))
        if day is None or end is None:
            unread.append(line)
            continue
        body = end.group("body").strip()
        reference = None
        ref = _REFERENCE.match(body)
        if ref:
            reference, body = ref.group("ref"), ref.group("rest").strip()
        words = body.split()
        while words and _NUMBER.match(words[-1]):
            words.pop()  # reward points, an international amount
        description = " ".join(words)
        try:
            amount = Decimal(end.group("amount").replace(",", ""))
        except InvalidOperation:
            unread.append(line)
            continue
        if not description:
            unread.append(line)
            continue
        if (end.group("side") or "").upper() == "CR":
            amount = -amount
        rows.append(ImportRow(
            row_number=len(rows) + 1, date=day, amount=amount, payee_name=description[:200],
            notes=None, account_id=None, external_id=reference,
        ))
    return rows, unread


def read_statement(content: bytes, password: str | None = None) -> PdfStatement:
    rows, unread = parse_lines(read_lines(content, password))
    if not rows and not unread:
        raise ImportError_(
            "No card transactions were found in this PDF. Some banks draw the figures as pictures rather than "
            "text, which cannot be read; download the transactions as CSV from the bank's website instead"
        )
    return PdfStatement(rows=rows, unread=unread)
