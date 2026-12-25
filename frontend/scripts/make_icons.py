"""Renders the CountPanda panda mark into the site's icon set.

Run from frontend/:  uv run --with resvg-py --with pillow python scripts/make_icons.py
favicon.svg is the round mark (transparent corners); icon-square.svg is the full-bleed
square version for the iPhone home screen and Android's maskable icon (mark inside the safe zone).
"""
import io
import resvg_py
from PIL import Image

ROUND, SQUARE, OUT = "public/favicon.svg", "scripts/icon-square.svg", "public"


def png(svg: str, size: int) -> Image.Image:
    data = resvg_py.svg_to_bytes(svg_path=svg, width=size, height=size)
    return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


png(ROUND, 32).save(f"{OUT}/favicon-32x32.png")
png(ROUND, 16).save(f"{OUT}/favicon-16x16.png")
png(ROUND, 192).save(f"{OUT}/icon-192.png")
png(ROUND, 512).save(f"{OUT}/icon-512.png")
png(SQUARE, 180).convert("RGB").save(f"{OUT}/apple-touch-icon.png")
png(SQUARE, 512).convert("RGB").save(f"{OUT}/icon-maskable-512.png")
png(ROUND, 256).save(f"{OUT}/favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
print("icons written")
