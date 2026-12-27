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

import asyncio
import dataclasses
import io
import json
import os
import re
import sys
import threading
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pdfminer import pdftypes
from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTTextContainer, LTTextLine
from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
from pdfminer.pdffont import PDFSimpleFont
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser, PDFSyntaxError
from pdfminer.psparser import PSException

from app.services import pdf_glyphs
from app.services.import_csv import ImportError_, ImportRow

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 50
TIME_LIMIT_SECONDS = 20
# text pieces whose baselines are this close (in points) are one printed line
_SAME_LINE = 3.0
# how much a file's compressed parts may expand to while it is read: a small file that expands to
# gigabytes (a "decompression bomb") is refused instead of filling the server's memory
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
TOO_LARGE = "this PDF is too large to read; download the statement again from the bank's website"


class _TooLarge(Exception):
    pass


_budget = threading.local()


class _BoundedZlib:
    """Stands in for ``zlib`` inside pdfminer: the same calls, with a running limit on output."""

    error = zlib.error

    @staticmethod
    def _spend(n: int) -> None:
        left = getattr(_budget, "left", None)
        if left is None:
            return
        left -= n
        if left < 0:
            raise _TooLarge()
        _budget.left = left

    @staticmethod
    def _cap() -> int:
        left = getattr(_budget, "left", None)
        return 0 if left is None else left + 1

    @classmethod
    def decompress(cls, data: bytes, *args, **kwargs) -> bytes:
        d = zlib.decompressobj()
        out = d.decompress(data, cls._cap())
        if d.unconsumed_tail:
            raise _TooLarge()
        cls._spend(len(out))
        return out + d.flush()

    @classmethod
    def decompressobj(cls, *args, **kwargs):
        inner = zlib.decompressobj(*args, **kwargs)

        class _Bounded:
            def decompress(self, data: bytes, *a) -> bytes:
                out = inner.decompress(data, cls._cap())
                if inner.unconsumed_tail:
                    raise _TooLarge()
                cls._spend(len(out))
                return out

            def flush(self, *a) -> bytes:
                return inner.flush(*a)

        return _Bounded()


pdftypes.zlib = _BoundedZlib  # pdfminer reads compressed streams through this name


class PasswordNeeded(Exception):
    """The PDF is locked. ``wrong`` is True when a password was given and did not open it."""

    def __init__(self, wrong: bool) -> None:
        super().__init__("this statement is locked")
        self.wrong = wrong


@dataclass(frozen=True)
class Piece:
    """One printed word and where it sits across the page (points from the left edge)."""

    x0: float
    x1: float
    text: str


@dataclass(frozen=True)
class PrintedLine:
    """A printed line: its text (pieces joined with two spaces) and its words with positions.

    ``above`` is the line printed just before it, set only on the lines ``other_lines`` returns.
    """

    text: str
    pieces: tuple[Piece, ...]
    above: PrintedLine | None = None


# a statement's other lines (summary figures) sent with a preview: at most this many, never stored
MAX_OTHER_LINES = 200


@dataclass
class PdfStatement:
    rows: list[ImportRow] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    other: list[PrintedLine] = field(default_factory=list)


_READABLE = re.compile(r"^(?:\d[\d,]*\.\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d+)$")


def _better(a: str, b: str) -> str:
    """Of two copies of the same spot, the one that reads as a number or date (the other font's digits may
    read as letters)."""
    return b if _READABLE.match(b.split()[0] if b.split() else b) and not _READABLE.match(
        a.split()[0] if a.split() else a) else a


def _join_line(pieces: list[tuple[float, float, float, str]]) -> str:
    """One printed line from its pieces ``(y, x0, x1, text)``, left to right."""
    return "  ".join(t for _, _, t in _kept(pieces))


def _kept(pieces: list[tuple[float, float, float, str]]) -> list[list]:
    """A line's pieces ``[x0, x1, text]``, left to right.

    A piece that lies over one already kept (more than half the narrower width) is the same spot printed
    twice, as some banks do; it is read once.
    """
    kept: list[list] = []
    for _, x0, x1, text in sorted(pieces, key=lambda p: p[1]):
        for k in kept:
            overlap = min(x1, k[1]) - max(x0, k[0])
            if overlap > 0.5 * max(min(x1 - x0, k[1] - k[0]), 0.01):
                k[2] = _better(k[2], text)
                break
        else:
            kept.append([x0, x1, text])
    return kept


def _words(x0: float, x1: float, text: str) -> list[Piece]:
    """A piece's words, each placed by where its letters fall in the piece (an even spread)."""
    width = (x1 - x0) / max(len(text), 1)
    return [Piece(x0 + m.start() * width, x0 + m.end() * width, m.group()) for m in re.finditer(r"\S+", text)]


def _printed(pieces: list[tuple[float, float, float, str]]) -> PrintedLine:
    kept = _kept(pieces)
    words = tuple(w for x0, x1, t in kept for w in _words(x0, x1, t))
    return PrintedLine("  ".join(t for _, _, t in kept), words)


# a currency mark stuck to a figure: the rupee sign (some fonts print it as `), Rs., INR, $
_CURRENCY_MARK = re.compile(r"^(?:\u20b9|`|rs\.?|inr|\$)", re.IGNORECASE)


def amount_word(text: str) -> str:
    """A printed word without a currency mark in front."""
    return _CURRENCY_MARK.sub("", text)


def is_amount_word(text: str) -> bool:
    return bool(_AMOUNT_TOKEN.match(amount_word(text)))


# a summary line sent with a preview is cut to this many words and characters
MAX_LINE_WORDS = 60
MAX_LINE_TEXT = 300


def _summary_part(line: PrintedLine) -> PrintedLine | None:
    """The part of a line that is not a transaction, cut to size; None when the whole line is one.

    A side panel can be printed before a transaction on the same line (``parse_lines`` reads the
    transaction from where it starts): only the pieces before that are kept, so a transaction's
    amount is never taken as a summary figure.
    """
    if _START.match(" ".join(line.text.split())):
        return None
    parts = line.text.split("  ")
    for i in range(1, len(parts)):
        rest = "  ".join(parts[i:])
        # only a part that starts with a date can start a transaction (and then parse_lines tries no others)
        if not _START.match(" ".join(rest.split())):
            continue
        rows, _ = parse_lines([rest])
        if rows:
            words = sum(len(part.split()) for part in parts[:i])
            line = PrintedLine("  ".join(parts[:i]), line.pieces[:words])
            break
    if len(line.pieces) > MAX_LINE_WORDS or len(line.text) > MAX_LINE_TEXT:
        line = PrintedLine(line.text[:MAX_LINE_TEXT], line.pieces[:MAX_LINE_WORDS])
    return line


def other_lines(lines: list[PrintedLine]) -> list[PrintedLine]:
    """The lines that carry an amount but are not transactions, each with the (non-transaction) line above."""
    found: list[PrintedLine] = []
    summary = [_summary_part(line) for line in lines]
    for i, line in enumerate(summary):
        if len(found) >= MAX_OTHER_LINES:
            break
        if line is None or not any(is_amount_word(p.text) for p in line.pieces):
            continue
        found.append(dataclasses.replace(line, above=summary[i - 1] if i else None))
    return found


def _page_lines(layout) -> list[PrintedLine]:
    pieces: list[tuple[float, float, float, str]] = []

    def walk(obj) -> None:
        if isinstance(obj, LTTextLine):
            text = obj.get_text().strip()
            if text:
                pieces.append((obj.y0, obj.x0, obj.x1, text))
        elif isinstance(obj, LTTextContainer) or hasattr(obj, "__iter__"):
            for child in obj:
                walk(child)

    walk(layout)
    # top of the page first; pieces on the same baseline make one line
    pieces.sort(key=lambda p: (-p[0], p[1]))
    lines: list[list[tuple[float, float, float, str]]] = []
    for piece in pieces:
        if lines and abs(lines[-1][0][0] - piece[0]) <= _SAME_LINE:
            lines[-1].append(piece)
        else:
            lines.append([piece])
    return [_printed(line) for line in lines]


# text drawn in these modes is not seen (3: invisible, 7: only a clipping path); some banks hide a layer of
# wrong figures this way, so a reader takes only what a person sees
_INVISIBLE_MODES = (3, 7)


class _SeenTextOnly(PDFPageAggregator):
    """Lays out a page leaving out text that is never drawn."""

    def render_string(self, textstate, seq, ncs, graphicstate):
        before = len(self.cur_item._objs)
        advanced = super().render_string(textstate, seq, ncs, graphicstate)
        if textstate.render in _INVISIBLE_MODES:
            del self.cur_item._objs[before:]  # positions still advance, as when the text is drawn
        return advanced


class _DecodingFonts(PDFResourceManager):
    """Loads fonts, reading the digits of a disguised font (letters drawn as digits) from their shapes."""

    def get_font(self, objid, spec):
        cached = bool(objid) and objid in self._cached_fonts
        font = super().get_font(objid, spec)
        if not cached and isinstance(font, PDFSimpleFont) and not font.unicode_map:
            try:
                digits = _disguised(spec)
            except Exception:  # noqa: BLE001 - an unreadable font program is read as it is
                digits = {}
            if digits:
                font.cid2unicode = {cid: digits.get(ch, ch) for cid, ch in font.cid2unicode.items()}
        return font


def _disguised(spec) -> dict[str, str]:
    descriptor = pdftypes.resolve1(spec.get("FontDescriptor")) or {}
    if "FontFile3" in descriptor:
        return pdf_glyphs.disguised_digits(pdf_glyphs.cff_outlines(pdftypes.resolve1(descriptor["FontFile3"]).get_data()))
    if "FontFile2" in descriptor:
        return pdf_glyphs.disguised_digits(
            pdf_glyphs.truetype_outlines(pdftypes.resolve1(descriptor["FontFile2"]).get_data()))
    return {}


def read_lines(content: bytes, password: str | None = None) -> list[str]:
    """Every printed line of the PDF, page by page."""
    return [line.text for line in read_printed_lines(content, password)]


def read_printed_lines(content: bytes, password: str | None = None) -> list[PrintedLine]:
    """Every printed line of the PDF, page by page, with where each word sits."""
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
    manager = _DecodingFonts()
    device = _SeenTextOnly(manager, laparams=LAParams())
    interpreter = PDFPageInterpreter(manager, device)
    lines: list[PrintedLine] = []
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


_DATE = (
    r"(?P<date>\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})"   # 05/12/2026, 05-12-26
    r"|\d{1,2}[- ][A-Za-z]{3,9},?[- ](?:\d{4}|\d{2})"      # 05 Dec 2026, 05-Dec-26, 05 Dec 26
    r"|[A-Za-z]{3,9} \d{1,2},? \d{4})"                      # Dec 05, 2026
)
_START = re.compile(rf"^\s*{_DATE}\s+(?P<rest>.*)$")
# an amount, maybe marked as a credit with a minus (before or after) or brackets: -450.00, 450.00-, (450.00)
_AMOUNT = r"-?\d[\d,]*\.\d{2}-?|\(\d[\d,]*\.\d{2}\)"
_END = re.compile(rf"^(?P<body>.*?)\s+(?P<amount>{_AMOUNT})\s*(?P<side>CR|Cr|cr|DR|Dr|dr)?\s*$")
# bank references are long serial numbers; a 6-digit pincode at the start stays in the description
_REFERENCE = re.compile(r"^(?P<ref>\d{8,})\s+(?P<rest>.*)$")
_NUMBER = re.compile(r"^[-+]?\d[\d,]*(?:\.\d+)?$")
_DATE_FORMATS = (
    "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%B-%Y",
    "%d %b %y", "%d-%b-%y", "%b %d %Y", "%B %d %Y",
)
_AMOUNT_TOKEN = re.compile(rf"^(?:{_AMOUNT})$")
_SIDE = {"CR", "DR"}
_HAS_LETTER = re.compile(r"[A-Za-z]")
# a statement's own summary lines (they can carry a date and a total), never purchases
_SUMMARY = re.compile(
    r"^(?:previous|opening|closing|last|outstanding)\s+balance\b|^(?:total|minimum)\s+(?:amount\s+)?due\b"
    r"|^(?:available\s+)?credit\s+limit\b|^available\s+limit\b",
    re.IGNORECASE,
)


def _own_part(rest: str) -> str:
    """The transaction's own part of a line that also carries a side box (e.g. "Total Amount Due").

    The first amount that has words after it ends the transaction; what follows is another column.
    """
    words = rest.split()
    for i, word in enumerate(words):
        if not _AMOUNT_TOKEN.match(word) or not any(_HAS_LETTER.search(w) for w in words[:i]):
            continue
        end = i + 1
        if end < len(words) and words[end].upper() in _SIDE:
            end += 1
        if any(_HAS_LETTER.search(w) for w in words[end:]):
            return " ".join(words[:end])
    return rest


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
            # a side panel printed to the left of a row (a chart's legend) comes first on the line: read
            # from the first piece that starts a full transaction; a stray date in a notice stays ignored
            pieces = raw.split("  ")
            for i in range(1, len(pieces)):
                found, _ = parse_lines(["  ".join(pieces[i:])])
                if found:
                    rows.append(dataclasses.replace(found[0], row_number=len(rows) + 1))
                    break
            continue
        day = _date(start.group("date"))
        end = _END.match(_own_part(start.group("rest")))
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
        if (not _HAS_LETTER.search(description) or _START.match(description + " x") or _date(description)
                or _SUMMARY.match(description)):
            unread.append(line)  # dates and totals (a summary row), not a purchase
            continue
        try:
            printed = end.group("amount")
            amount = Decimal(printed.strip("-()").replace(",", ""))
        except InvalidOperation:
            unread.append(line)
            continue
        if not description:
            unread.append(line)
            continue
        if (end.group("side") or "").upper() == "CR" or "-" in printed or "(" in printed:
            amount = -amount
        rows.append(ImportRow(
            row_number=len(rows) + 1, date=day, amount=amount, payee_name=description[:200],
            notes=None, account_id=None, external_id=reference,
        ))
    return rows, unread


def read_statement(content: bytes, password: str | None = None) -> PdfStatement:
    """Read a statement. Every failure is a PasswordNeeded or a plain ImportError_, never a crash."""
    _budget.left = MAX_EXPANDED_BYTES
    try:
        printed = read_printed_lines(content, password)
    except (PasswordNeeded, ImportError_):
        raise
    except (_TooLarge, MemoryError) as exc:
        raise ImportError_(TOO_LARGE) from exc
    except Exception as exc:  # noqa: BLE001 - a hostile or broken file must never become a server error
        raise ImportError_("this file could not be read as a PDF") from exc
    finally:
        _budget.left = None
    rows, unread = parse_lines([line.text for line in printed])
    if not rows and not unread:
        raise ImportError_(
            "No card transactions were found in this PDF. Some banks draw the figures as pictures rather than "
            "text, which cannot be read; download the transactions as CSV from the bank's website instead"
        )
    return PdfStatement(rows=rows, unread=unread, other=other_lines(printed))


# at most this many statements are read at once; the rest wait their turn (one gate per event loop)
_READERS: dict[int, asyncio.Semaphore] = {}


def _gate() -> asyncio.Semaphore:
    loop = id(asyncio.get_running_loop())
    if loop not in _READERS:
        _READERS.clear()
        _READERS[loop] = asyncio.Semaphore(2)
    return _READERS[loop]
_BACKEND = Path(__file__).resolve().parents[2]
_CHILD_ENV_KEYS = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "VIRTUAL_ENV")


async def read_statement_isolated(content: bytes, password: str | None = None) -> PdfStatement:
    """Read a statement in a separate process (see ``pdf_worker``), killed at the time limit."""
    if len(content) > MAX_PDF_BYTES:
        raise ImportError_("a PDF statement can be at most 10 MB")
    header = json.dumps({"password": password}).encode() + b"\n"
    # the reader gets no secrets: only what Python needs to start
    env = {k: v for k, v in os.environ.items() if k in _CHILD_ENV_KEYS}
    async with _gate():
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "app.services.pdf_worker",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            cwd=str(_BACKEND), env=env,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(header + content), timeout=TIME_LIMIT_SECONDS)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise ImportError_(
                "this PDF took too long to read; download the statement again from the bank's website"
            ) from None
    try:
        result = json.loads(out or b"{}")
    except ValueError:
        result = {}
    if result.get("password_needed"):
        raise PasswordNeeded(wrong=bool(result.get("wrong")))
    if "rows" not in result:
        raise ImportError_(result.get("error") or "this file could not be read as a PDF")
    rows = [
        ImportRow(row_number=r["row_number"], date=date.fromisoformat(r["date"]), amount=Decimal(r["amount"]),
                  payee_name=r["payee_name"], notes=None, account_id=None, external_id=r["external_id"])
        for r in result["rows"]
    ]
    return PdfStatement(rows=rows, unread=list(result.get("unread") or []),
                        other=[line_from_json(o) for o in (result.get("other") or [])][:MAX_OTHER_LINES])


def line_to_json(line: PrintedLine) -> dict:
    return {"text": line.text, "pieces": [[p.x0, p.x1, p.text] for p in line.pieces],
            "above": line_to_json(line.above) if line.above else None}


def line_from_json(raw: dict) -> PrintedLine:
    return PrintedLine(
        text=str(raw["text"]), pieces=tuple(Piece(float(a), float(b), str(t)) for a, b, t in raw["pieces"]),
        above=line_from_json(raw["above"]) if raw.get("above") else None,
    )
