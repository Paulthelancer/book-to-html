#!/usr/bin/env python3
"""
Generate non-copyrighted synthetic technical diagrams and a 3-page sample PDF
(2 content pages + 1 intentional blank spacer) for testing `book-to-html`.
"""

from __future__ import annotations

import json
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

SAMPLE_ROOT = Path(__file__).resolve().parent
ASSETS_DIR = SAMPLE_ROOT / "book_assets"
BUILD_DIR = SAMPLE_ROOT / "build"
MANIFEST_PATH = SAMPLE_ROOT / "data" / "book_assets_manifest.json"


def _create_cover_plate(out_path: Path) -> tuple[int, int]:
    w, h = 960, 560
    img = Image.new("RGB", (w, h), (22, 34, 52))
    draw = ImageDraw.Draw(img)

    # Subtle blueprint grid lines
    for x in range(40, w, 40):
        draw.line([(x, 0), (x, h)], fill=(30, 46, 68), width=1)
    for y in range(40, h, 40):
        draw.line([(0, y), (w, y)], fill=(30, 46, 68), width=1)

    # Double border frame & geometric emblem
    draw.rectangle([28, 28, w - 28, h - 28], outline=(212, 163, 115), width=3)
    draw.rectangle([40, 40, w - 40, h - 40], outline=(104, 134, 170), width=1)

    # Stylized thermodynamic cycle curve
    pts = [(160, 410), (240, 210), (480, 170), (740, 270), (780, 410)]
    draw.line(pts + [pts[0]], fill=(96, 165, 250), width=4)
    for px, py in pts:
        draw.ellipse([px - 7, py - 7, px + 7, py + 7], fill=(245, 158, 11), outline=(255, 255, 255), width=2)

    font = ImageFont.load_default()
    draw.text((84, 78), "SYNTHETIC TECHNICAL HANDBOOK SERIES", fill=(212, 163, 115), font=font)
    draw.text((84, 110), "CHAPTER 1: SATURATED STEAM & HEAT TRANSFER FUNDAMENTALS", fill=(241, 245, 249), font=font)
    draw.text((84, 468), "P-h / T-s Reference Schematic  |  100% Synthetic Non-Copyrighted Fixture", fill=(148, 163, 184), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    return w, h


def _create_heat_exchanger_diagram(out_path: Path) -> tuple[int, int]:
    w, h = 920, 420
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    ink = (20, 24, 31)
    accent = (139, 69, 19)
    blue = (30, 64, 175)
    font = ImageFont.load_default()

    # Outer box border
    draw.rectangle([10, 10, w - 10, h - 10], outline=(180, 185, 195), width=2)

    # Inlet pipe + valve + strainer + heat exchanger vessel
    draw.line([(60, 180), (210, 180)], fill=ink, width=4)
    # Control valve bowtie
    draw.polygon([(210, 160), (210, 200), (250, 180)], outline=ink, fill=(235, 238, 242))
    draw.polygon([(290, 160), (290, 200), (250, 180)], outline=ink, fill=(235, 238, 242))
    draw.line([(250, 180), (250, 130)], fill=ink, width=3)
    draw.rectangle([226, 102, 274, 130], outline=accent, width=3)

    # Pipe into vessel
    draw.line([(290, 180), (420, 180)], fill=ink, width=4)
    # Shell-and-tube vessel
    draw.rounded_rectangle([420, 110, 740, 290], radius=24, outline=ink, width=4, fill=(248, 250, 252))
    # Internal heating coil
    coil = [(420, 180), (690, 180), (690, 215), (470, 215), (470, 250), (740, 250)]
    draw.line(coil, fill=accent, width=4)
    # Condensate outlet + trap circle
    draw.line([(740, 250), (800, 250), (800, 320), (850, 320)], fill=blue, width=4)
    draw.ellipse([782, 302, 818, 338], outline=blue, width=3, fill=(255, 255, 255))

    # Labels
    draw.text((58, 152), "Steam Supply (P1)", fill=ink, font=font)
    draw.text((196, 80), "Control Valve", fill=accent, font=font)
    draw.text((485, 132), "Heat Exchanger Vessel", fill=ink, font=font)
    draw.text((712, 348), "Condensate Drain", fill=blue, font=font)
    draw.text((40, 376), "Fig. 1.1 Closed-loop steam control valve and condensate recovery circuit", fill=ink, font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    return w, h


def _create_sample_pdf(pdf_path: Path, cover_path: Path, fig_path: Path) -> None:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()

    # Page 1: Cover + intro text + cover image
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((56, 68), "Thermal Systems Field Primer", fontsize=20, fontname="helv")
    p1.insert_text((56, 98), "Synthetic Sample PDF for book-to-html CI", fontsize=11, fontname="helv")
    p1.insert_image(fitz.Rect(56, 130, 539, 412), filename=str(cover_path))
    p1.insert_text((56, 448), "Dry saturated steam carries enthalpy hf + hfg.", fontsize=11, fontname="helv")

    # Page 2: Intentional blank spacer page
    doc.new_page(width=595, height=842)

    # Page 3: Diagram page
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((56, 68), "Chapter 1.2: Heat Exchanger Loop", fontsize=16, fontname="helv")
    p3.insert_image(fitz.Rect(56, 110, 539, 330), filename=str(fig_path))
    p3.insert_text((56, 360), "Fig. 1.1 Closed-loop schematic.", fontsize=10, fontname="helv")

    doc.save(str(pdf_path))
    doc.close()


def main() -> None:
    cover_path = ASSETS_DIR / "cover_ch1.png"
    fig_path = ASSETS_DIR / "fig_1.png"
    pdf_path = BUILD_DIR / "sample_primer.pdf"

    cw, ch = _create_cover_plate(cover_path)
    fw, fh = _create_heat_exchanger_diagram(fig_path)
    _create_sample_pdf(pdf_path, cover_path, fig_path)

    manifest = {
        "source_pdf": "sample_primer.pdf",
        "total_pdf_pages": 5,
        "page_render_dpi": 200,
        "asset_dpi": 250,
        "rendered_page_count": 5,
        "skipped_page_count": 0,
        "asset_count": 2,
        "assets": {
            "cover_ch1": {
                "asset_id": "cover_ch1",
                "filename": "cover_ch1.png",
                "path": "book_assets/cover_ch1.png",
                "kind": "cover",
                "section_id": "ch1",
                "source_pdf_page": 1,
                "printed_page": None,
                "figure_numbers": [],
                "width": cw,
                "height": ch,
                "dpi": 250,
                "caption": "Chapter 1: Saturated Steam & Heat Transfer Fundamentals",
            },
            "fig_1": {
                "asset_id": "fig_1",
                "filename": "fig_1.png",
                "path": "book_assets/fig_1.png",
                "kind": "figure",
                "section_id": "ch1",
                "source_pdf_page": 1,
                "printed_page": "1",
                "figure_numbers": [1],
                "width": fw,
                "height": fh,
                "dpi": 250,
                "caption": "Fig. 1 Closed-loop steam control valve and condensate recovery circuit",
            },
        },
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[generate_sample] Wrote {cover_path.name} ({cw}x{ch}), {fig_path.name} ({fw}x{fh}), {pdf_path.name}")


if __name__ == "__main__":
    main()
