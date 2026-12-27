"""Make the made-up card statements the PDF import tests read.

Everything here is invented: the bank, the holder, the merchants and the figures. The layout follows a
common Indian card statement (date, serial number, details, reward points, international amount,
amount with "CR" for credits; the table carries on to page 2; a summary box and an advert around it).

Run from backend/:  .venv/Scripts/python.exe -m tests.fixtures.make_statements
Needs fpdf2 (a developer tool only; the server never needs it).
"""
from __future__ import annotations

import io
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import EncryptionMethod

HERE = Path(__file__).parent
LOCKED_PASSWORD = "made-up-7731"  # invented; only opens statement_locked.pdf

PAGE_1 = [
    ("02/11/2026", "11223344551", "SUNRISE GROCERS PUNE", "12", "", "1,245.50"),
    ("03/11/2026", "11223344552", "METRO FUEL STATION", "4", "", "2,000.00"),
    ("05/11/2026", "11223344553", "PAYMENT RECEIVED THANK YOU", "0", "", "15,000.00 CR"),
    ("07/11/2026", "11223344554", "CLOUDNOTE SUBSCRIPTION", "1", "12.00", "1,020.35"),
    ("09/11/2026", "11223344555", "BOOKWORM ONLINE REFUND", "0", "", "499.00 CR"),
]
PAGE_2 = [
    ("12/11/2026", "11223344556", "CITY PHARMACY", "2", "", "386.20"),
    ("14/11/2026", "11223344557", "ANNUAL FEE REVERSAL", "0", "", "500.00 CR"),
]
# a line that starts with a date but carries no amount: the reader must list it, not drop it
ODD_LINE = ("13/11/2026", "11223344558", "EMI CONVERSION - SEE DETAILS OVERLEAF", "", "", "")


def _row(pdf: FPDF, cells) -> None:
    widths = (24, 28, 80, 16, 20, 30)
    for i, (text, w) in enumerate(zip(cells, widths, strict=True)):
        pdf.cell(w, 7, text, align="R" if i >= 3 else "L")
    pdf.ln(7)


def statement(password: str | None = None) -> FPDF:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=9)
    pdf.add_page()
    pdf.cell(0, 8, "Lotus Bank Platinum Card - Statement", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "Card holder: Asha Example    Card: 4000 XXXX XXXX 0042", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "Statement date 15/11/2026    Payment due date 05/12/2026", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "Total amount due 4,152.05    Minimum amount due 210.00", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    _row(pdf, ("Date", "SerNo.", "Transaction Details", "Points", "Intl.", "Amount"))
    for cells in PAGE_1:
        _row(pdf, cells)
    pdf.ln(6)
    pdf.cell(0, 6, "Earn 5X points on travel bookings until 31 December. Terms apply.", new_x="LMARGIN", new_y="NEXT")
    pdf.add_page()
    _row(pdf, ("Date", "SerNo.", "Transaction Details", "Points", "Intl.", "Amount"))
    for cells in PAGE_2[:1]:
        _row(pdf, cells)
    _row(pdf, ODD_LINE)
    for cells in PAGE_2[1:]:
        _row(pdf, cells)
    pdf.ln(6)
    pdf.cell(0, 6, "Reward points summary: opening 1,200  earned 19  closing 1,219", new_x="LMARGIN", new_y="NEXT")
    if password:
        pdf.set_encryption(owner_password=password + "-owner", user_password=password,
                           encryption_method=EncryptionMethod.AES_128)
    return pdf


def with_summary() -> bytes:
    """The same rows with a summary box whose figures agree with them (headings over values)."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=9)
    pdf.add_page()
    pdf.cell(0, 8, "Lotus Bank Platinum Card - Statement", new_x="LMARGIN", new_y="NEXT")
    for heading in ("Previous Balance", "Payments & Credits", "Purchases & Charges"):
        pdf.cell(50, 6, heading)
    pdf.ln(6)
    for value in ("15,499.00", "15,999.00", "4,652.05"):
        pdf.cell(50, 6, value)
    pdf.ln(6)
    pdf.cell(0, 6, "Total amount due 4,152.05    Minimum amount due 210.00", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    for cells in PAGE_1 + PAGE_2:
        _row(pdf, cells)
    return bytes(pdf.output())


def scanned() -> FPDF:
    """A page with only a drawing on it: what a scanned statement looks like to a text reader."""
    pdf = FPDF()
    pdf.add_page()
    pdf.rect(20, 20, 120, 60, style="F")
    return pdf


def no_table() -> FPDF:
    """Headings and notes as text, but the transactions drawn as shapes (as some banks do)."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=9)
    pdf.add_page()
    pdf.cell(0, 8, "Lotus Bank Platinum Card - Statement", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "Important information about your card", new_x="LMARGIN", new_y="NEXT")
    for i in range(12):
        pdf.rect(20, 40 + i * 8, 150, 5)
    return pdf


def many_pages(pages: int) -> FPDF:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=9)
    for i in range(pages):
        pdf.add_page()
        pdf.cell(0, 6, f"Page {i + 1}")
    return pdf


# a disguised font: glyphs named H..Q drawn as the digits 1..0 (as one Indian bank prints its amounts),
# with an invisible layer of wrong digits printed on top
DISGUISE = dict(zip("HIJKLMNOPQ", "1234567890", strict=True))


def _disguised_font() -> bytes:
    """A small CFF font whose letter glyphs are drawn as digits, built from the reference grids."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen

    from app.services.glyph_shapes import GRID_H, GRID_W, REFERENCE

    def glyph(bits: int):
        pen = T2CharStringPen(600, None)
        for row in range(GRID_H):
            for col in range(GRID_W):
                if bits >> (row * GRID_W + col) & 1:
                    x, y = col * 25 + 50, (GRID_H - row) * 25
                    pen.moveTo((x, y))
                    pen.lineTo((x + 25, y))
                    pen.lineTo((x + 25, y - 25))
                    pen.lineTo((x, y - 25))
                    pen.closePath()
        return pen.getCharString()

    names = [".notdef", "period", "comma", *DISGUISE]
    period = T2CharStringPen(300, None)
    for pt in ((100, 0), (200, 0), (200, 100), (100, 100)):
        (period.lineTo if pt != (100, 0) else period.moveTo)(pt)
    period.closePath()
    comma = T2CharStringPen(300, None)
    for pt in ((100, -100), (200, 0), (200, 100), (100, 100)):
        (comma.lineTo if pt != (100, -100) else comma.moveTo)(pt)
    comma.closePath()
    strings = {".notdef": T2CharStringPen(600, None).getCharString(), "period": period.getCharString(),
               "comma": comma.getCharString()}
    strings.update({name: glyph(REFERENCE[digit][0]) for name, digit in DISGUISE.items()})
    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(names)
    fb.setupCFF("DisguiseSans", {"FullName": "DisguiseSans"}, strings, {})
    buf = io.BytesIO()
    fb.font["CFF "].cff.compile(buf, fb.font)
    return buf.getvalue()


def disguised() -> bytes:
    """Two made-up rows whose amounts are printed in the disguised font, under invisible wrong digits."""
    font = _disguised_font()
    content = b"\n".join([
        b"BT /F1 9 Tf 40 700 Td (05/12/2026) Tj ET",
        b"BT /F1 9 Tf 100 700 Td (12345678901) Tj ET",
        b"BT /F1 9 Tf 170 700 Td (COFFEE HOUSE PUNE IN) Tj ET",
        b"BT 3 Tr /F1 9 Tf 450 700 Td (9999.99) Tj ET",  # invisible decoy
        b"BT 0 Tr /F2 9 Tf 450 700 Td (H,IKQ.QQ) Tj ET",  # what is seen: 1,240.00
        b"BT /F1 9 Tf 40 686 Td (06/12/2026) Tj ET",
        b"BT /F1 9 Tf 100 686 Td (12345678902) Tj ET",
        b"BT /F1 9 Tf 170 686 Td (REFUND SHOP) Tj ET",
        b"BT 3 Tr /F1 9 Tf 450 686 Td (11.11) Tj ET",
        b"BT 0 Tr /F2 9 Tf 450 686 Td (MQ.LQ) Tj ET",  # 60.50
        b"BT /F1 9 Tf 490 686 Td (CR) Tj ET",
    ])
    widths = b" ".join(b"300" if c in (44, 46) else b"600" for c in range(44, 82))
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /DisguiseSans /FirstChar 44 /LastChar 81"
        b" /Widths [" + widths + b"] /FontDescriptor 7 0 R >>",
        b"<< /Type /FontDescriptor /FontName /DisguiseSans /Flags 32 /FontBBox [0 -100 600 600]"
        b" /ItalicAngle 0 /Ascent 600 /Descent -100 /CapHeight 600 /StemV 80 /FontFile3 8 0 R >>",
        b"<< /Subtype /Type1C /Length %d >>\nstream\n" % len(font) + font + b"\nendstream",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def main() -> None:
    statement().output(str(HERE / "statement.pdf"))
    statement(LOCKED_PASSWORD).output(str(HERE / "statement_locked.pdf"))
    scanned().output(str(HERE / "scanned.pdf"))
    many_pages(51).output(str(HERE / "pages_51.pdf"))
    no_table().output(str(HERE / "no_table.pdf"))
    (HERE / "disguised.pdf").write_bytes(disguised())


if __name__ == "__main__":
    main()
