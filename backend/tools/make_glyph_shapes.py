"""Build app/services/glyph_shapes.py: reference grids of digits, letters and a little punctuation.

Drawn from IBM Plex Sans (SIL Open Font License 1.1, shipped with the web app in
frontend/node_modules/@fontsource/ibm-plex-sans), regular and bold. Only the small grids are kept,
so the server needs no font files.

Run from backend/ once (needs the 'brotli' package to open .woff2):
    .venv/Scripts/python.exe tools/make_glyph_shapes.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

GRID_W, GRID_H = 20, 24
FILES = Path(__file__).resolve().parents[2] / "frontend/node_modules/@fontsource/ibm-plex-sans/files"
WEIGHTS = ("ibm-plex-sans-latin-400-normal.woff2", "ibm-plex-sans-latin-700-normal.woff2")
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def main() -> None:
    import app.services.glyph_shapes as placeholder  # noqa: F401 - grid() reads the sizes from it
    from app.services.pdf_glyphs import _FlattenPen, grid

    shapes: dict[str, list[int]] = {c: [] for c in CHARS}
    for file in WEIGHTS:
        font = TTFont(FILES / file)
        cmap = font.getBestCmap()
        glyphs = font.getGlyphSet()
        for c in CHARS:
            pen = _FlattenPen(glyphs)
            glyphs[cmap[ord(c)]].draw(pen)
            shapes[c].append(grid(pen.polygons))
    out = Path(__file__).resolve().parents[1] / "app/services/glyph_shapes.py"
    lines = [
        '"""Reference glyph grids made by tools/make_glyph_shapes.py from IBM Plex Sans (SIL OFL 1.1).',
        "",
        "Each value is a GRID_W x GRID_H bitmap, one bit per cell, row by row from the top. Do not edit.",
        '"""',
        f"GRID_W, GRID_H = {GRID_W}, {GRID_H}",
        "REFERENCE: dict[str, tuple[int, ...]] = {",
    ]
    for c, grids in shapes.items():
        lines.append(f"    {c!r}: ({', '.join(hex(g) for g in grids)},),")
    lines.append("}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("wrote", out, len(shapes), "characters")


if __name__ == "__main__":
    main()
