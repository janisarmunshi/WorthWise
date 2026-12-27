"""Statement layouts: where a card statement prints its own totals, and checks of the rows read against them.

A layout is a set of anchors, one per figure. An anchor is the label words printed with the figure and
where the figure sits: on the same line after the label (the index-th amount after it) or on the line
below, under the label. Labels are matched only on lines that are not transactions (no date first).
Nothing from a statement is kept except the label words a person saves.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.services import import_pdf
from app.services.import_pdf import PrintedLine, amount_word, is_amount_word

FIGURES = ("total_due", "previous_balance", "credits", "charges", "minimum_due")
MAX_LABEL = 60
# a label is at most this many words before its figure
MAX_LABEL_WORDS = 6
# a gap wider than this (points) between two words on a heading line separates two headings
HEADING_GAP = 10.0
TOLERANCE = Decimal("0.01")
MAX_SUGGESTIONS = 3

_EDGE = re.compile(r"^[^a-z&/]+|[^a-z&/]+$")


@dataclass(frozen=True)
class Anchor:
    label: str
    where: Literal["same_line", "below"]
    index: int = 0

    def as_dict(self) -> dict:
        return {"label": self.label, "where": self.where, "index": self.index}

    @classmethod
    def from_dict(cls, raw: dict) -> Anchor:
        return cls(clean_label(str(raw["label"])), raw["where"], int(raw.get("index") or 0))


def _clean_word(word: str) -> str:
    word = word.lower()
    if not re.search(r"[a-z]", word) or re.search(r"\d", word) or "@" in word:
        return ""  # a number, a card or account number, a currency sign, an email address
    return _EDGE.sub("", word)


def clean_label(text: str) -> str:
    """Label words only: lower case, no numbers or signs, at most 60 characters (whole words)."""
    out = ""
    for word in filter(None, (_clean_word(w) for w in text.split())):
        if len(out) + len(word) + (1 if out else 0) > MAX_LABEL:
            break
        out = f"{out} {word}" if out else word
    return out


def parse_figure(text: str) -> Decimal | None:
    """A printed figure; marked as a credit (CR, a minus, brackets) it is negative."""
    words = text.split()
    if not words or len(words) > 2:
        return None
    printed = amount_word(words[0])
    side = words[1].upper() if len(words) == 2 else ""
    if not is_amount_word(printed) or side not in ("", "CR", "DR"):
        return None
    try:
        value = Decimal(printed.strip("-()").replace(",", ""))
    except InvalidOperation:
        return None
    return -value if side == "CR" or "-" in printed or "(" in printed else value


def _figure_at(line: PrintedLine, i: int) -> Decimal | None:
    words = line.pieces
    nxt = words[i + 1].text if i + 1 < len(words) and words[i + 1].text.upper() in ("CR", "DR") else ""
    return parse_figure(f"{words[i].text} {nxt}".strip())


def _is_transaction(line: PrintedLine) -> bool:
    return bool(import_pdf._START.match(" ".join(line.text.split())))


def _cleaned(line: PrintedLine) -> list[tuple[str, int]]:
    return [(w, i) for i, p in enumerate(line.pieces) if (w := _clean_word(p.text))]


def _find_label(line: PrintedLine, label: str) -> tuple[int, int] | None:
    """First and last word positions of the label on the line, or None."""
    want = label.split()
    words = _cleaned(line)
    for start in range(len(words) - len(want) + 1):
        if [w for w, _ in words[start:start + len(want)]] == want:
            return words[start][1], words[start + len(want) - 1][1]
    return None


def _centre(line: PrintedLine, first: int, last: int) -> float:
    return (line.pieces[first].x0 + line.pieces[last].x1) / 2


def _headings(line: PrintedLine) -> list[tuple[int, int]]:
    """Groups of words on a heading line (first, last), split where the gap is wide."""
    groups: list[list[int]] = []
    for i, p in enumerate(line.pieces):
        if groups and p.x0 - line.pieces[groups[-1][-1]].x1 <= HEADING_GAP:
            groups[-1].append(i)
        else:
            groups.append([i])
    return [(g[0], g[-1]) for g in groups]


def propose_anchor(line: PrintedLine, piece_index: int) -> Anchor | None:
    """The anchor for a clicked figure: the words before it on its line, else the heading above it."""
    pieces = line.pieces
    if not 0 <= piece_index < len(pieces) or not is_amount_word(pieces[piece_index].text):
        return None
    before: list[str] = []
    j = piece_index - 1
    while j >= 0 and not is_amount_word(pieces[j].text) and len(before) < MAX_LABEL_WORDS:
        before.insert(0, pieces[j].text)
        j -= 1
    label = clean_label(" ".join(before))
    if label:
        return Anchor(label, "same_line", 0)
    if line.above is None or _is_transaction(line.above):
        return None
    here = (pieces[piece_index].x0 + pieces[piece_index].x1) / 2
    options = []
    for first, last in _headings(line.above):
        text = clean_label(" ".join(p.text for p in line.above.pieces[first:last + 1]))
        if text:
            options.append((abs(_centre(line.above, first, last) - here), text))
    if not options:
        return None
    return Anchor(min(options)[1], "below", 0)


def _same_line(line: PrintedLine, anchor: Anchor) -> Decimal | None:
    found = _find_label(line, anchor.label)
    if not found:
        return None
    amounts = [i for i in range(found[1] + 1, len(line.pieces)) if is_amount_word(line.pieces[i].text)]
    return _figure_at(line, amounts[anchor.index]) if anchor.index < len(amounts) else None


def _below(line: PrintedLine, anchor: Anchor) -> Decimal | None:
    if line.above is None or _is_transaction(line.above):
        return None
    found = _find_label(line.above, anchor.label)
    if not found:
        return None
    centre = _centre(line.above, *found)
    amounts = [i for i, p in enumerate(line.pieces) if is_amount_word(p.text)]
    if not amounts:
        return None
    best = min(amounts, key=lambda i: abs((line.pieces[i].x0 + line.pieces[i].x1) / 2 - centre))
    return _figure_at(line, best)


def find_figures(lines: list[PrintedLine], anchors: dict[str, Anchor]) -> dict[str, Decimal | None]:
    """Each anchored figure from the statement's lines (the first line where its label is found)."""
    out: dict[str, Decimal | None] = {}
    usable = [ln for ln in lines if not _is_transaction(ln)]
    for key, anchor in anchors.items():
        out[key] = None
        for ln in usable:
            value = _same_line(ln, anchor) if anchor.where == "same_line" else _below(ln, anchor)
            if value is not None:
                out[key] = value
                break
    return out


@dataclass
class Check:
    name: str
    statement: Decimal
    read: Decimal
    difference: Decimal
    ok: bool


def _check(name: str, statement: Decimal, read: Decimal) -> Check:
    difference = (read - statement).quantize(Decimal("0.01"))
    return Check(name, statement, read, difference, abs(difference) <= TOLERANCE)


def checks(amounts: list[Decimal], figures: dict[str, Decimal | None]) -> list[Check]:
    """Charges, credits and the balance, each only when the statement's figures for it were found."""
    charges = sum((a for a in amounts if a > 0), Decimal("0"))
    credits = -sum((a for a in amounts if a < 0), Decimal("0"))
    out: list[Check] = []
    if figures.get("charges") is not None:
        out.append(_check("charges", abs(figures["charges"]), charges))
    if figures.get("credits") is not None:
        out.append(_check("credits", abs(figures["credits"]), credits))
    if figures.get("previous_balance") is not None and figures.get("total_due") is not None:
        out.append(_check("balance", figures["total_due"], figures["previous_balance"] - credits + charges))
    return out


def suggest(layouts: list[tuple[uuid.UUID, bool, dict[str, Anchor]]], lines: list[PrintedLine]) -> list[uuid.UUID]:
    """Layouts whose every label is found on this statement: own first, then most figures, at most 3."""
    fits = []
    for order, (layout_id, own, anchors) in enumerate(layouts):
        if not anchors:
            continue
        found = find_figures(lines, anchors)
        if all(v is not None for v in found.values()):
            fits.append((not own, -len(anchors), order, layout_id))
    return [f[3] for f in sorted(fits)[:MAX_SUGGESTIONS]]
