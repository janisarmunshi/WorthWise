"""Make the made-up card statements the PDF import tests read.

Everything here is invented: the bank, the holder, the merchants and the figures. The layout follows a
common Indian card statement (date, serial number, details, reward points, international amount,
amount with "CR" for credits; the table carries on to page 2; a summary box and an advert around it).

Run from backend/:  .venv/Scripts/python.exe -m tests.fixtures.make_statements
Needs fpdf2 (a developer tool only; the server never needs it).
"""
from __future__ import annotations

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


def main() -> None:
    statement().output(str(HERE / "statement.pdf"))
    statement(LOCKED_PASSWORD).output(str(HERE / "statement_locked.pdf"))
    scanned().output(str(HERE / "scanned.pdf"))
    many_pages(51).output(str(HERE / "pages_51.pdf"))
    no_table().output(str(HERE / "no_table.pdf"))


if __name__ == "__main__":
    main()
