"""Reads digits that a statement draws with a disguised font.

Some banks print amounts in a font whose characters are *named* as letters ("H", "I", ...) but *drawn*
as digits, and add an invisible layer of wrong digits on top, so copying or reading the text gives
wrong figures. The shapes are the only truth. Here each glyph's outline is drawn onto a small grid and
compared with reference shapes (digits, letters and a little punctuation, from IBM Plex Sans, OFL);
a font is decoded only when several of its letter-named glyphs plainly look like digits.
"""
from __future__ import annotations

import io

from fontTools.pens.basePen import BasePen

from app.services.glyph_shapes import GRID_H, GRID_W, REFERENCE

# a font counts as disguised only when at least this many letter-named glyphs look like digits
MIN_DISGUISED = 3
# how much closer (in grid cells) a glyph must be to a digit than to the letter it is named after
MARGIN = 40


class _FlattenPen(BasePen):
    """Collects an outline as closed polygons, with curves cut into short straight pieces."""

    def __init__(self, glyph_set=None) -> None:
        super().__init__(glyph_set)
        self.polygons: list[list[tuple[float, float]]] = []
        self._current: list[tuple[float, float]] = []

    def _moveTo(self, pt):  # noqa: N802 - fontTools' pen protocol
        self._close()
        self._current = [pt]

    def _lineTo(self, pt):  # noqa: N802
        self._current.append(pt)

    def _curveToOne(self, p1, p2, p3):  # noqa: N802
        p0 = self._getCurrentPoint()
        for i in range(1, 9):
            t = i / 8
            u = 1 - t
            self._current.append((
                u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
            ))

    def _qCurveToOne(self, p1, p2):  # noqa: N802
        p0 = self._getCurrentPoint()
        for i in range(1, 9):
            t = i / 8
            u = 1 - t
            self._current.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                                  u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))

    def _closePath(self):  # noqa: N802
        self._close()

    def _endPath(self):  # noqa: N802
        self._close()

    def _close(self) -> None:
        if len(self._current) > 2:
            self.polygons.append(self._current)
        self._current = []


def _inside(x: float, y: float, polygons) -> bool:
    """Non-zero winding: is the point inside the filled outline?"""
    winding = 0
    for poly in polygons:
        n = len(poly)
        for i in range(n):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % n]
            if y1 <= y < y2 or y2 <= y < y1:
                cross_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if cross_x > x:
                    winding += 1 if y2 > y1 else -1
    return winding != 0


def grid(polygons) -> int | None:
    """The outline as a GRID_W x GRID_H bitmap (an int, one bit per cell), scaled to its own height and
    centred, so the same character in different fonts lands on nearly the same cells."""
    points = [p for poly in polygons for p in poly]
    if not points:
        return None
    x0 = min(p[0] for p in points)
    x1 = max(p[0] for p in points)
    y0 = min(p[1] for p in points)
    y1 = max(p[1] for p in points)
    height = y1 - y0
    if height <= 0:
        return None
    scale = GRID_H / height
    offset = (GRID_W - (x1 - x0) * scale) / 2
    bits = 0
    for row in range(GRID_H):
        y = y1 - (row + 0.5) / scale
        for col in range(GRID_W):
            x = x0 + (col + 0.5 - offset) / scale
            if _inside(x, y, polygons):
                bits |= 1 << (row * GRID_W + col)
    return bits


def _distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def nearest(bits: int, chars: str | None = None) -> tuple[str, int]:
    """The reference character closest to a glyph grid, and how many cells differ."""
    best = ("", GRID_W * GRID_H + 1)
    for char, shapes in REFERENCE.items():
        if chars is not None and char not in chars:
            continue
        d = min(_distance(bits, s) for s in shapes)
        if d < best[1]:
            best = (char, d)
    return best


def _assign(costs: dict[str, dict[str, int]]) -> dict[str, str]:
    """Give each glyph a different digit, at the least total difference (glyphs and digits are few, so
    a best-first search over the choices is quick)."""
    names = sorted(costs, key=lambda n: min(costs[n].values()))
    best: dict[str, str] = {}
    best_total = [float("inf")]

    def walk(i: int, used: set[str], total: int, chosen: dict[str, str]) -> None:
        if total >= best_total[0]:
            return
        if i == len(names):
            best_total[0] = total
            best.clear()
            best.update(chosen)
            return
        name = names[i]
        for digit, cost in sorted(costs[name].items(), key=lambda kv: kv[1]):
            if digit in used:
                continue
            chosen[name] = digit
            used.add(digit)
            walk(i + 1, used, total + cost, chosen)
            used.discard(digit)
            del chosen[name]

    walk(0, set(), 0, {})
    return best


def disguised_digits(outlines: dict[str, list]) -> dict[str, str]:
    """For a font's glyphs (name -> polygons): the letter-named glyphs that are really drawn as digits,
    with the digit each one shows. Empty when the font is an ordinary one."""
    suspects: dict[str, int] = {}
    for name, polygons in outlines.items():
        if len(name) != 1 or not name.isalpha():
            continue
        bits = grid(polygons)
        if bits is None:
            continue
        digit, to_digit = nearest(bits, "0123456789")
        own = min((_distance(bits, s) for s in REFERENCE.get(name, ())), default=GRID_W * GRID_H)
        if to_digit + MARGIN < own:
            suspects[name] = bits
    if len(suspects) < MIN_DISGUISED:
        return {}
    costs = {name: {d: min(_distance(bits, s) for s in REFERENCE[d]) for d in "0123456789"}
             for name, bits in suspects.items()}
    return _assign(costs)


def _letter(name: str) -> bool:
    """Only single-letter glyphs can be disguised digits; the rest are never drawn (a large font stays quick)."""
    return len(name) == 1 and name.isalpha()


def cff_outlines(font_file: bytes) -> dict[str, list]:
    """Glyph outlines of an embedded CFF font (a PDF's FontFile3)."""
    from fontTools.cffLib import CFFFontSet

    cff = CFFFontSet()
    cff.decompile(io.BytesIO(font_file), None)
    top = cff[cff.fontNames[0]]
    out = {}
    for name in top.charset:
        if not _letter(name):
            continue
        pen = _FlattenPen(top.CharStrings)
        top.CharStrings[name].draw(pen)
        out[name] = pen.polygons
    return out


def truetype_outlines(font_file: bytes) -> dict[str, list]:
    """Glyph outlines of an embedded TrueType font (a PDF's FontFile2), where it keeps glyph names."""
    from fontTools.ttLib import TTFont

    font = TTFont(io.BytesIO(font_file), lazy=True)
    glyphs = font.getGlyphSet()
    out = {}
    for name in font.getGlyphOrder():
        if not _letter(name):
            continue
        pen = _FlattenPen(glyphs)
        glyphs[name].draw(pen)
        out[name] = pen.polygons
    return out
