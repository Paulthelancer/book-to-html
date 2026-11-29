#!/usr/bin/env python3
"""
Portable PDF Page Renderer & 250-DPI Asset Extractor (`book-to-html` Skill).

Inspects any PDF with PyMuPDF (`fitz`), classifies blank vs. content pages,
renders non-blank pages at 200 DPI for multimodal vision transcription, and
extracts embedded images or config-specified figure/cover crops at 250 DPI
with clean white border padding.

Usage:
  python scripts/extract_book_assets.py --pdf manual.pdf
  python scripts/extract_book_assets.py --pdf manual.pdf --dry-run-triage
  python scripts/extract_book_assets.py --pdf manual.pdf --config extract_config.json
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path
from typing import Any

import fitz
from PIL import Image, ImageOps, ImageStat


def _parse_page_list(raw: str | None) -> set[int]:
    pages: set[int] = set()
    if not raw:
        return pages
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a), int(b)
            pages.update(range(min(lo, hi), max(lo, hi) + 1))
        else:
            pages.add(int(part))
    return pages


def _pixmap_to_pil(pix: fitz.Pixmap) -> Image.Image:
    if pix.alpha:
        pix = fitz.Pixmap(fitz.csRGB, pix)
    elif pix.colorspace and pix.colorspace.n not in (1, 3):
        pix = fitz.Pixmap(fitz.csRGB, pix)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def _is_visually_blank(img: Image.Image, min_stddev: float = 2.0, white_mean: float = 253.5) -> bool:
    gray = img.convert("L")
    stat = ImageStat.Stat(gray)
    return stat.mean[0] >= white_mean and stat.stddev[0] <= min_stddev


def _trim_and_pad(img: Image.Image, pad_px: int = 6, white_thresh: int = 248) -> Image.Image:
    gray = img.convert("L")
    mask = gray.point(lambda p: 255 if p < white_thresh else 0)
    bbox = mask.getbbox()
    cropped = img.crop(bbox) if bbox else img
    if pad_px > 0:
        cropped = ImageOps.expand(cropped, border=pad_px, fill=(255, 255, 255))
    return cropped


def triage_pdf(
    doc: fitz.Document,
    explicit_skip: dict[int, str],
    blank_white_mean: float = 253.5,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, page in enumerate(doc):
        pdf_page = idx + 1
        chars = len(page.get_text("text").strip())
        images = len(page.get_images(full=True))
        if pdf_page in explicit_skip:
            reason = explicit_skip[pdf_page]
            is_blank = True
        elif chars > 0 or images > 0:
            reason = None
            is_blank = False
        else:
            thumb = _pixmap_to_pil(page.get_pixmap(dpi=72, alpha=False))
            is_blank = _is_visually_blank(thumb, white_mean=blank_white_mean)
            reason = "blank_spacer" if is_blank else None
        rows.append(
            {
                "pdf_page": pdf_page,
                "chars": chars,
                "images": images,
                "is_blank": is_blank,
                "skip_reason": reason,
            }
        )
    return rows


def _extract_embedded_images_from_page(
    doc: fitz.Document,
    page: fitz.Page,
    pdf_page: int,
    assets_out: Path,
    asset_dpi: int,
    min_img_px: int,
    pad_px: int,
    seen_hashes: dict[str, str],
    logo_id: str | None,
    assets: dict[str, dict[str, Any]],
) -> int:
    """Extract embedded raster images >= min_img_px, or render large drawn/vector blocks if none."""
    fig_idx = 0
    infos = page.get_image_info(xrefs=True)
    scale = asset_dpi / 72.0

    for info in infos:
        bbox = info.get("bbox")
        if not bbox:
            continue
        rect = fitz.Rect(bbox) & page.rect
        if rect.is_empty:
            continue
        est_w = int(rect.width * scale)
        est_h = int(rect.height * scale)
        if est_w < min_img_px or est_h < min_img_px:
            continue

        xref = int(info.get("xref") or 0)
        pil_img: Image.Image | None = None
        if xref > 0:
            try:
                raw_info = doc.extract_image(xref)
                raw_bytes = raw_info.get("image")
                if raw_bytes:
                    cand = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                    if cand.width >= min_img_px and cand.height >= min_img_px:
                        pil_img = cand
            except Exception:
                pil_img = None

        if pil_img is None:
            pix = page.get_pixmap(dpi=asset_dpi, clip=rect, alpha=False)
            pil_img = _pixmap_to_pil(pix)

        pil_img = _trim_and_pad(pil_img, pad_px=pad_px)
        digest = hashlib.sha256(pil_img.tobytes()).hexdigest()
        if digest in seen_hashes:
            continue

        fig_idx += 1
        if logo_id and logo_id not in assets and pdf_page == 1 and fig_idx == 1 and pil_img.height < pil_img.width * 0.45:
            asset_id = logo_id
            kind = "logo"
        else:
            asset_id = f"fig_p{pdf_page:03d}_{fig_idx}"
            kind = "figure"

        seen_hashes[digest] = asset_id
        filename = f"{asset_id}.png"
        out_path = assets_out / filename
        pil_img.save(out_path, format="PNG", optimize=True)
        assets[asset_id] = {
            "asset_id": asset_id,
            "filename": filename,
            "path": f"{assets_out.name}/{filename}",
            "kind": kind,
            "section_id": None,
            "source_pdf_page": pdf_page,
            "printed_page": None,
            "figure_numbers": [],
            "width": pil_img.width,
            "height": pil_img.height,
            "dpi": asset_dpi,
            "caption": "",
        }
    return fig_idx


def _extract_configured_crops(
    doc: fitz.Document,
    config: dict[str, Any],
    assets_out: Path,
    asset_dpi: int,
    pad_px: int,
    assets: dict[str, dict[str, Any]],
) -> None:
    """Extract covers and normalized/point-rect crops defined in extract_config.json."""
    for cover in config.get("covers", []):
        pdf_page = int(cover["pdf_page"])
        page = doc[pdf_page - 1]
        pix = page.get_pixmap(dpi=asset_dpi, alpha=False)
        img = _pixmap_to_pil(pix)
        asset_id = cover["asset_id"]
        filename = cover.get("filename") or f"{asset_id}.png"
        out_path = assets_out / filename
        img.save(out_path, format="PNG", optimize=True)
        assets[asset_id] = {
            "asset_id": asset_id,
            "filename": filename,
            "path": f"{assets_out.name}/{filename}",
            "kind": cover.get("kind", "cover"),
            "section_id": cover.get("section_id"),
            "source_pdf_page": pdf_page,
            "printed_page": cover.get("printed_page"),
            "figure_numbers": [],
            "width": img.width,
            "height": img.height,
            "dpi": asset_dpi,
            "caption": cover.get("caption", ""),
        }

    for crop in config.get("crops", []):
        pdf_page = int(crop["pdf_page"])
        page = doc[pdf_page - 1]
        pr = page.rect
        if "norm_rect" in crop:
            nx0, ny0, nx1, ny1 = crop["norm_rect"]
            rect = fitz.Rect(pr.x0 + nx0 * pr.width, pr.y0 + ny0 * pr.height, pr.x0 + nx1 * pr.width, pr.y0 + ny1 * pr.height)
        elif "rect" in crop:
            rect = fitz.Rect(crop["rect"]) & pr
        else:
            rect = pr

        pix = page.get_pixmap(dpi=asset_dpi, clip=rect, alpha=False)
        img = _trim_and_pad(_pixmap_to_pil(pix), pad_px=int(crop.get("pad_px", pad_px)))
        asset_id = crop["asset_id"]
        filename = crop.get("filename") or f"{asset_id}.png"
        out_path = assets_out / filename
        img.save(out_path, format="PNG", optimize=True)
        assets[asset_id] = {
            "asset_id": asset_id,
            "filename": filename,
            "path": f"{assets_out.name}/{filename}",
            "kind": crop.get("kind", "figure"),
            "section_id": crop.get("section_id"),
            "source_pdf_page": pdf_page,
            "printed_page": crop.get("printed_page"),
            "figure_numbers": crop.get("figure_numbers", []),
            "width": img.width,
            "height": img.height,
            "dpi": asset_dpi,
            "caption": crop.get("caption", ""),
        }


def run_extraction(
    pdf_path: Path,
    pages_out: Path,
    assets_out: Path,
    manifest_path: Path,
    page_dpi: int = 200,
    asset_dpi: int = 250,
    config_path: Path | None = None,
    skip_pages: set[int] | None = None,
    min_img_px: int = 120,
    pad_px: int = 6,
    blank_white_mean: float = 253.5,
    dry_run_triage: bool = False,
) -> dict[str, Any]:
    if not pdf_path.exists():
        raise FileNotFoundError(f"Source PDF not found: {pdf_path}")

    config: dict[str, Any] = {}
    if config_path:
        config = json.loads(config_path.read_text(encoding="utf-8"))

    explicit_skip: dict[int, str] = {}
    for k, v in (config.get("skipped_pages") or {}).items():
        explicit_skip[int(k)] = str(v)
    for p in skip_pages or set():
        explicit_skip[int(p)] = "explicit_skip"

    doc = fitz.open(str(pdf_path))
    try:
        triage = triage_pdf(doc, explicit_skip, blank_white_mean=blank_white_mean)
        if dry_run_triage:
            non_blank = sum(1 for r in triage if not r["is_blank"])
            print(f"[triage] {pdf_path.name}: total={len(triage)}, content={non_blank}, blank={len(triage) - non_blank}")
            for row in triage:
                print(
                    f"  p.{row['pdf_page']:03d}: chars={row['chars']:4d}, images={row['images']:2d}, "
                    f"blank={str(row['is_blank']):5s}, reason={row['skip_reason'] or '-'}"
                )
            return {"total_pdf_pages": len(triage), "triage": triage}

        pages_out.mkdir(parents=True, exist_ok=True)
        assets_out.mkdir(parents=True, exist_ok=True)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)

        rendered_pages: list[dict[str, Any]] = []
        skipped_list: list[dict[str, Any]] = []
        assets: dict[str, dict[str, Any]] = {}
        seen_hashes: dict[str, str] = {}
        cover_pages = {int(c["pdf_page"]) for c in config.get("covers", [])}
        logo_id = config.get("logo_asset_id")

        if config.get("covers") or config.get("crops"):
            _extract_configured_crops(doc, config, assets_out, asset_dpi, pad_px, assets)

        for row in triage:
            pdf_page = int(row["pdf_page"])
            if row["is_blank"]:
                skipped_list.append({"pdf_page": pdf_page, "reason": row["skip_reason"] or "blank_spacer"})
                continue

            page = doc[pdf_page - 1]
            pix = page.get_pixmap(dpi=page_dpi, alpha=False)
            filename = f"page_{pdf_page:03d}.png"
            out_file = pages_out / filename
            pix.save(str(out_file))
            rendered_pages.append(
                {
                    "pdf_page": pdf_page,
                    "filename": filename,
                    "path": f"{pages_out.as_posix()}/{filename}",
                    "width": pix.width,
                    "height": pix.height,
                    "dpi": page_dpi,
                    "selectable_chars": row["chars"],
                }
            )

            if pdf_page not in cover_pages and not config.get("crops_only"):
                _extract_embedded_images_from_page(
                    doc=doc,
                    page=page,
                    pdf_page=pdf_page,
                    assets_out=assets_out,
                    asset_dpi=asset_dpi,
                    min_img_px=min_img_px,
                    pad_px=pad_px,
                    seen_hashes=seen_hashes,
                    logo_id=logo_id,
                    assets=assets,
                )

        manifest = {
            "source_pdf": pdf_path.name,
            "total_pdf_pages": len(triage),
            "page_render_dpi": page_dpi,
            "asset_dpi": asset_dpi,
            "rendered_page_count": len(rendered_pages),
            "skipped_page_count": len(skipped_list),
            "asset_count": len(assets),
            "rendered_pages": rendered_pages,
            "skipped_pages": skipped_list,
            "assets": assets,
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"[extract_book_assets] OK -> {manifest_path} | "
            f"rendered_pages={len(rendered_pages)}, skipped={len(skipped_list)}, assets={len(assets)}"
        )
        return manifest
    finally:
        doc.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract 200 DPI book pages and 250 DPI assets from a PDF.")
    parser.add_argument("--pdf", type=Path, required=True, help="Path to source PDF file")
    parser.add_argument("--pages-out", type=Path, default=Path("scratch/book_pages"), help="Output directory for 200 DPI page PNGs")
    parser.add_argument("--assets-out", type=Path, default=Path("book_assets"), help="Output directory for extracted figures/covers")
    parser.add_argument("--manifest", type=Path, default=Path("data/book_assets_manifest.json"), help="Output manifest JSON path")
    parser.add_argument("--page-dpi", type=int, default=200, help="DPI for full-page vision renders (default: 200)")
    parser.add_argument("--asset-dpi", type=int, default=250, help="DPI for extracted figures/covers (default: 250)")
    parser.add_argument("--config", type=Path, default=None, help="Optional extract_config.json with covers, crops, skipped_pages")
    parser.add_argument("--skip-pages", type=str, default=None, help="Comma-separated/range PDF pages to skip, e.g. '20-22,40'")
    parser.add_argument("--min-img-px", type=int, default=120, help="Minimum width and height in pixels for extracted images")
    parser.add_argument("--pad-px", type=int, default=6, help="Pure #ffffff border padding around extracted figures")
    parser.add_argument("--blank-white-mean", type=float, default=253.5, help="Grayscale mean threshold for auto blank detection")
    parser.add_argument("--dry-run-triage", action="store_true", help="Inspect page classifications without writing files")
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = parse_args()
        run_extraction(
            pdf_path=args.pdf,
            pages_out=args.pages_out,
            assets_out=args.assets_out,
            manifest_path=args.manifest,
            page_dpi=args.page_dpi,
            asset_dpi=args.asset_dpi,
            config_path=args.config,
            skip_pages=_parse_page_list(args.skip_pages),
            min_img_px=args.min_img_px,
            pad_px=args.pad_px,
            blank_white_mean=args.blank_white_mean,
            dry_run_triage=args.dry_run_triage,
        )
    except Exception as exc:
        print(f"[extract_book_assets] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
