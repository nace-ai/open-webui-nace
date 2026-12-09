"""Build the exit-check fixtures: a scanned PDF, a workbook and a slide deck.

Each page, sheet or slide holds one fact that appears nowhere else, so an answer's
citation can be checked against the page it came from.
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pptx import Presentation
from pptx.util import Inches, Pt

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures")

PDF_PAGES = [
    [
        "Harbor Freight Logistics - Inspection Report",
        "Page 1: Summary",
        "Vessel: MV Calloway Star",
        "Inspection date: 14 March 2026",
        "Overall rating: Satisfactory",
    ],
    [
        "Page 2: Hull and Deck",
        "Corrosion found on the port side ballast tank.",
        "Repair cost estimate: USD 18,450.",
        "Deadline for repair: 30 April 2026.",
    ],
    [
        "Page 3: Engine Room",
        "Main engine running hours: 41,206.",
        "Chief engineer on duty: Imogen Vasquez.",
        "Fuel leak detected at injector 4.",
    ],
]

SHEETS = {
    "Q1 Sales": [
        ["Region", "Revenue (USD)"],
        ["North", 120400],
        ["South", 98150],
        ["West", 143900],
    ],
    "Staff": [
        ["Name", "Role", "Office"],
        ["Talia Brenner", "Controller", "Lisbon"],
        ["Omar Feld", "Analyst", "Denver"],
    ],
    "Inventory": [
        ["SKU", "Item", "Units"],
        ["ZX-881", "Copper valve", 412],
        ["ZX-902", "Steel flange", 77],
    ],
}

SLIDES = [
    ("Project Kestrel Kickoff", "Launch review for the Kestrel sensor line"),
    ("Budget", "Approved budget: EUR 2.3 million\nContingency: 8 percent"),
    ("Timeline", "Pilot starts 9 June 2026 in Rotterdam\nGeneral release: Q4 2026"),
    ("Risks", "Top risk: lithium supply from a single vendor (Norvale Cells)"),
]


def font(size: int) -> ImageFont.ImageFont:
    for name in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def scanned_pdf(path: Path) -> None:
    """Image-only PDF: each page is a slightly rotated, blurred raster, no text layer."""
    pages = []
    for lines in PDF_PAGES:
        image = Image.new("L", (1700, 2200), 250)
        draw = ImageDraw.Draw(image)
        y = 160
        for i, line in enumerate(lines):
            draw.text((140, y), line, fill=20, font=font(64 if i == 0 else 48))
            y += 120
        image = image.rotate(0.7, fillcolor=250).filter(ImageFilter.GaussianBlur(0.8))
        pages.append(image.convert("RGB"))
    pages[0].save(path, save_all=True, append_images=pages[1:], resolution=200)


def workbook(path: Path) -> None:
    book = Workbook()
    book.remove(book.active)
    for name, rows in SHEETS.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(path)


def deck(path: Path) -> None:
    prs = Presentation()
    for title, body in SLIDES:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        frame = slide.placeholders[1].text_frame
        frame.text = body
        for paragraph in frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(28)
    prs.slide_width, prs.slide_height = Inches(10), Inches(7.5)
    prs.save(path)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    scanned_pdf(OUT / "inspection-scanned.pdf")
    workbook(OUT / "company.xlsx")
    deck(OUT / "kestrel.pptx")
    (OUT / "sample.py").write_text(
        '"""Retry helper."""\n\nMAX_ATTEMPTS = 7  # the retry ceiling agreed on 2026-03-02\n\n'
        "def backoff(attempt: int) -> float:\n    return min(2 ** attempt, 30)\n"
    )


if __name__ == "__main__":
    main()
