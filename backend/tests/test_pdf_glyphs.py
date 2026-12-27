"""Digits drawn with a disguised font are read from their shapes; ordinary fonts are left alone."""
from __future__ import annotations

from app.services import pdf_glyphs
from app.services.glyph_shapes import GRID_H, GRID_W, REFERENCE


def squares(char: str, weight: int = 0) -> list:
    """An outline made of the reference grid's filled cells (a stand-in for a real font's glyph)."""
    bits = REFERENCE[char][weight]
    polys = []
    for row in range(GRID_H):
        for col in range(GRID_W):
            if bits >> (row * GRID_W + col) & 1:
                x, y = col * 30, (GRID_H - row) * 30
                polys.append([(x, y), (x + 30, y), (x + 30, y - 30), (x, y - 30)])
    return polys


def test_letters_drawn_as_digits_are_read_as_those_digits():
    font = {name: squares(digit, 1) for name, digit in zip("HIJKLMNOPQ", "1234567890", strict=True)}
    font["period"] = [[(0, 0), (60, 0), (60, 60), (0, 60)]]
    assert pdf_glyphs.disguised_digits(font) == dict(zip("HIJKLMNOPQ", "1234567890", strict=True))


def test_an_ordinary_font_is_left_alone():
    font = {c: squares(c) for c in "HIJKLMNOPQOISBZlgo"}
    assert pdf_glyphs.disguised_digits(font) == {}


def test_one_odd_letter_is_not_enough_to_call_a_font_disguised():
    font = {c: squares(c) for c in "ABCDEFG"}
    font["H"] = squares("1")
    assert pdf_glyphs.disguised_digits(font) == {}


def test_each_glyph_gets_a_different_digit():
    """A smudged 8 that alone looks most like a 3 is read as 8, because the real 3 is elsewhere."""
    smudged = REFERENCE["8"][1]
    for row in range(GRID_H):  # wipe the left half of the 8, which leaves something like a 3
        for col in range(GRID_W // 2):
            smudged &= ~(1 << (row * GRID_W + col))
    assert pdf_glyphs.nearest(smudged, "0123456789")[0] != "8"
    font = {name: squares(digit, 1) for name, digit in zip("HIJKLMNPQ", "123456790", strict=True)}
    polys = []
    for row in range(GRID_H):
        for col in range(GRID_W):
            if smudged >> (row * GRID_W + col) & 1:
                x, y = col * 30, (GRID_H - row) * 30
                polys.append([(x, y), (x + 30, y), (x + 30, y - 30), (x, y - 30)])
    font["O"] = polys
    assert pdf_glyphs.disguised_digits(font)["O"] == "8"
