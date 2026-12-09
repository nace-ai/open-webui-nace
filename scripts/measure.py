"""Measure end-to-end parse time by file size through the adapter (live, billed).

Runs the adapter in-process against the real API: each file is uploaded, parsed at
`NACE_PARSE_MODE` (default low), cleaned up, and timed from the adapter's side, which
is what Open WebUI waits for. Every file carries a random marker, so no run reuses an
earlier parse. Needs NACE_API_KEY. Writes CSV rows to stdout.

    NACE_API_KEY=... uv run python scripts/measure.py > measurements/parse-times.csv
"""

from __future__ import annotations

import csv
import io
import os
import random
import sys
import time
import uuid

from fastapi.testclient import TestClient
from fpdf import FPDF
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

from open_webui_nace.app import create_app
from open_webui_nace.config import Settings

WORDS = (
    "invoice shipment vessel inspection budget forecast quarter revenue margin contract "
    "clause liability supplier warehouse pallet freight customs tariff audit ledger"
).split()


def sentence(rng: random.Random, n: int = 14) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(n)).capitalize() + "."


def text_pdf(pages: int, rng: random.Random, marker: str) -> bytes:
    pdf = FPDF()
    pdf.set_font("helvetica", size=10)
    for page in range(pages):
        pdf.add_page()
        pdf.multi_cell(0, 5, f"Page {page + 1} {marker}", new_x="LMARGIN", new_y="NEXT")
        pdf.multi_cell(
            0, 5, " ".join(sentence(rng) for _ in range(40)), new_x="LMARGIN", new_y="NEXT"
        )
    return bytes(pdf.output())


def scanned_pdf(pages: int, rng: random.Random, marker: str) -> bytes:
    font = ImageFont.load_default(30)
    images = []
    for page in range(pages):
        image = Image.new("L", (1275, 1650), 250)
        draw = ImageDraw.Draw(image)
        draw.text((80, 60), f"Page {page + 1} {marker}", fill=20, font=font)
        for line in range(40):
            draw.text((80, 120 + line * 36), sentence(rng, 9), fill=30, font=font)
        images.append(image.convert("RGB"))
    out = io.BytesIO()
    images[0].save(out, format="PDF", save_all=True, append_images=images[1:], resolution=150)
    return out.getvalue()


def deck(slides: int, rng: random.Random, marker: str) -> bytes:
    prs = Presentation()
    for slide_no in range(slides):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Slide {slide_no + 1} {marker}"
        slide.placeholders[1].text_frame.text = "\n".join(sentence(rng, 8) for _ in range(5))
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def workbook(rows: int, rng: random.Random, marker: str) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append(["id", "item", "city", "amount", marker])
    for i in range(rows):
        sheet.append([i, rng.choice(WORDS), rng.choice(WORDS), rng.randint(1, 99999), ""])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


CASES = [
    ("text-pdf", "pages", text_pdf, [1, 10, 50, 100, 200, 400], "pdf"),
    ("scanned-pdf", "pages", scanned_pdf, [1, 5, 20, 50], "pdf"),
    ("pptx", "slides", deck, [5, 25, 100], "pptx"),
    ("xlsx", "rows", workbook, [100, 2000, 10000], "xlsx"),
]
#: `--large`: the cases that set the size limit (about $6 at low).
LARGE = [
    ("text-pdf", "pages", text_pdf, [1000], "pdf"),
    ("scanned-pdf", "pages", scanned_pdf, [100, 150], "pdf"),
    ("pptx", "slides", deck, [300], "pptx"),
    ("xlsx", "rows", workbook, [50000], "xlsx"),
]


def main() -> None:
    args = sys.argv[1:]
    cases = LARGE if "--large" in args else CASES
    only = {arg for arg in args if not arg.startswith("--")}
    settings = Settings(
        adapter_api_key="measure",
        nace_api_key=os.environ["NACE_API_KEY"],
        parse_mode=os.environ.get("NACE_PARSE_MODE", "low"),
        parse_timeout_seconds=int(os.environ.get("PARSE_TIMEOUT_SECONDS", "900")),
        max_file_size_mb=200,
    )
    writer = csv.writer(sys.stdout)
    if "--no-header" not in args:
        writer.writerow(["kind", "unit", "count", "bytes", "status", "entries", "seconds"])
    with TestClient(create_app(settings)) as client:
        for kind, unit, build, counts, ext in cases:
            if only and kind not in only:
                continue
            for count in counts:
                rng = random.Random(count)
                data = build(count, rng, uuid.uuid4().hex[:12])
                started = time.monotonic()
                response = client.put(
                    "/process",
                    content=data,
                    headers={"Authorization": "Bearer measure", "X-Filename": f"m.{ext}"},
                )
                seconds = time.monotonic() - started
                entries = len(response.json()) if response.status_code == 200 else 0
                writer.writerow(
                    [kind, unit, count, len(data), response.status_code, entries, f"{seconds:.1f}"]
                )
                sys.stdout.flush()


if __name__ == "__main__":
    main()
