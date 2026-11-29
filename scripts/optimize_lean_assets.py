#!/usr/bin/env python3
"""
Portable Book Asset Optimizer for Lean HTML Editions.

Converts extracted book figures, tables, logos, and covers into optimized WebP
(or optimized PNG when `--keep-png-formats` is enabled for non-cover line-art):
  - Line-art figures, diagrams, tables, and logos:
    Lossless WebP (`lossless=True, quality=100, method=6`) by default, preserving
    100% of original pixels (zero thin-line drops or anti-aliased text blur), or
    optimized PNG when `--keep-png-formats` is passed.
  - Full-page covers and photographic artwork (`kind in {"cover", "artwork"}` or
    `asset_id` starting with `cover_`):
    High-quality WebP (`quality=90, method=6`, configurable via `--cover-quality`)
    to avoid palette banding while shrinking payload ~9x.

Preserves exact pixel dimensions on every output image.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

from PIL import Image


def _mb(num_bytes: int) -> float:
    return num_bytes / (1024 * 1024)


def _normalize_manifest(manifest_raw: Any) -> tuple[dict[str, dict[str, Any]], str]:
    """Return `(assets_dict, schema_style)` supporting dict, list, or flat map."""
    if isinstance(manifest_raw, dict):
        assets = manifest_raw.get("assets")
        if isinstance(assets, dict):
            return assets, "wrapped_dict"
        if isinstance(assets, list):
            mapped = {
                str(e["asset_id"]): e
                for e in assets
                if isinstance(e, dict) and e.get("asset_id")
            }
            return mapped, "wrapped_list"
        flat = {
            k: v
            for k, v in manifest_raw.items()
            if isinstance(v, dict)
            and any(x in v for x in ("filename", "file", "path", "pdf_page", "width"))
        }
        if flat:
            return flat, "flat_dict"
    elif isinstance(manifest_raw, list):
        mapped = {
            str(e["asset_id"]): e
            for e in manifest_raw
            if isinstance(e, dict) and e.get("asset_id")
        }
        return mapped, "root_list"
    return {}, "unknown"


def _resolve_source_path(
    asset_id: str,
    meta: dict[str, Any],
    manifest_path: Path,
    src_dir: Path | None,
) -> Path:
    """Resolve the source image path without relying on hardcoded repo layouts."""
    rel_candidates: list[str] = []
    for key in ("path", "filename", "file"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            rel_candidates.append(val.strip())

    if not rel_candidates:
        raise ValueError(f"Manifest entry '{asset_id}' has no path/filename/file field")

    candidates: list[Path] = []
    if src_dir is not None:
        for rel in rel_candidates:
            p = Path(rel)
            if p.is_absolute():
                candidates.append(p)
            else:
                candidates.append(src_dir / p)
                candidates.append(src_dir / p.name)
    else:
        cwd = Path.cwd()
        manifest_dir = manifest_path.resolve().parent
        manifest_parent = manifest_dir.parent
        for rel in rel_candidates:
            p = Path(rel)
            if p.is_absolute():
                candidates.append(p)
            else:
                candidates.append(cwd / p)
                candidates.append(manifest_dir / p)
                candidates.append(manifest_parent / p)
                candidates.append(cwd / "book_assets" / p.name)
                candidates.append(manifest_parent / "book_assets" / p.name)

    for cand in candidates:
        if cand.is_file():
            return cand

    searched = ", ".join(str(c) for c in candidates[:4])
    raise FileNotFoundError(
        f"Missing source asset for '{asset_id}' (searched: {searched})"
    )


def optimize_asset(
    src_path: Path,
    dst_path: Path,
    *,
    is_cover: bool,
    cover_quality: int = 90,
    webp_method: int = 6,
    keep_png: bool = False,
) -> tuple[int, int]:
    """Optimize a single image while asserting exact pixel dimensions."""
    with Image.open(src_path) as img:
        orig_size = img.size
        if keep_png and not is_cover:
            out_img = img if img.mode in ("RGB", "RGBA", "L", "LA", "P") else img.convert("RGBA")
            out_img.save(dst_path, format="PNG", optimize=True)
        elif is_cover:
            out_img = img.convert("RGB") if img.mode != "RGB" else img
            out_img.save(
                dst_path,
                format="WEBP",
                quality=cover_quality,
                method=webp_method,
            )
        else:
            out_img = img if img.mode in ("RGB", "RGBA") else img.convert("RGB")
            out_img.save(
                dst_path,
                format="WEBP",
                lossless=True,
                quality=100,
                method=webp_method,
            )

    with Image.open(dst_path) as check_img:
        if check_img.size != orig_size:
            raise RuntimeError(
                f"Dimension mismatch for {dst_path.name}: expected {orig_size}, got {check_img.size}"
            )

    return orig_size


def _process_one(
    task: tuple[str, dict[str, Any], str, str | None, str, int, int, bool]
) -> tuple[str, dict[str, Any], int, int, str]:
    (
        asset_id,
        meta,
        manifest_path_str,
        src_dir_str,
        output_dir_str,
        cover_quality,
        webp_method,
        keep_png_formats,
    ) = task
    manifest_path = Path(manifest_path_str)
    src_dir = Path(src_dir_str) if src_dir_str else None
    output_dir = Path(output_dir_str)

    src_path = _resolve_source_path(asset_id, meta, manifest_path, src_dir)
    kind = str(meta.get("kind") or "").lower()
    is_cover = kind in {"cover", "artwork"} or asset_id.lower().startswith("cover_")

    keep_png = bool(keep_png_formats and not is_cover and src_path.suffix.lower() == ".png")
    ext = ".png" if keep_png else ".webp"

    orig_name = meta.get("filename") or meta.get("file") or src_path.name
    stem = Path(str(orig_name)).stem
    lean_filename = f"{stem}{ext}"
    dst_path = output_dir / lean_filename

    width, height = optimize_asset(
        src_path,
        dst_path,
        is_cover=is_cover,
        cover_quality=cover_quality,
        webp_method=webp_method,
        keep_png=keep_png,
    )

    orig_bytes = src_path.stat().st_size
    lean_bytes = dst_path.stat().st_size
    cat = "cover" if is_cover else ("logo" if kind == "logo" else "diagram_or_table")

    new_meta = copy.deepcopy(meta)
    new_meta["filename"] = lean_filename
    new_meta["path"] = f"{output_dir.name}/{lean_filename}"
    new_meta["width"] = width
    new_meta["height"] = height
    return asset_id, new_meta, orig_bytes, lean_bytes, cat


def run_optimization(
    manifest_path: Path,
    output_dir: Path,
    output_manifest_path: Path,
    *,
    src_dir: Path | None = None,
    cover_quality: int = 90,
    webp_method: int = 6,
    keep_png_formats: bool = False,
) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Source manifest not found: {manifest_path}")
    if src_dir is not None and not src_dir.is_dir():
        raise FileNotFoundError(f"Source assets directory not found: {src_dir}")

    manifest_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets, schema_style = _normalize_manifest(manifest_raw)
    if not assets:
        raise ValueError(f"Invalid or empty assets map in {manifest_path}")

    output_dir.mkdir(parents=True, exist_ok=True)

    orig_total = 0
    lean_total = 0
    cat_stats: dict[str, list[int]] = {
        "cover": [0, 0, 0],
        "diagram_or_table": [0, 0, 0],
        "logo": [0, 0, 0],
    }

    tasks = [
        (
            asset_id,
            meta,
            str(manifest_path),
            str(src_dir) if src_dir is not None else None,
            str(output_dir),
            cover_quality,
            webp_method,
            keep_png_formats,
        )
        for asset_id, meta in assets.items()
    ]
    workers = min(8, os.cpu_count() or 4)
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_process_one, tasks))

    lean_assets: dict[str, dict[str, Any]] = {}
    for asset_id, new_meta, orig_bytes, lean_bytes, cat in results:
        orig_total += orig_bytes
        lean_total += lean_bytes
        cat_stats[cat][0] += 1
        cat_stats[cat][1] += orig_bytes
        cat_stats[cat][2] += lean_bytes
        lean_assets[asset_id] = new_meta

    if schema_style == "wrapped_dict":
        lean_manifest = copy.deepcopy(manifest_raw)
        lean_manifest["assets"] = lean_assets
    elif schema_style == "wrapped_list":
        lean_manifest = copy.deepcopy(manifest_raw)
        lean_manifest["assets"] = [
            {"asset_id": aid, **meta} for aid, meta in lean_assets.items()
        ]
    elif schema_style == "root_list":
        lean_manifest = [{"asset_id": aid, **meta} for aid, meta in lean_assets.items()]
    else:
        lean_manifest = lean_assets

    output_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    output_manifest_path.write_text(
        json.dumps(lean_manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    est_b64_bytes = int(lean_total * 4 / 3)
    return {
        "asset_count": len(lean_assets),
        "orig_bytes": orig_total,
        "lean_bytes": lean_total,
        "orig_mb": round(_mb(orig_total), 2),
        "lean_mb": round(_mb(lean_total), 2),
        "est_b64_mb": round(_mb(est_b64_bytes), 2),
        "reduction_pct": round((1 - lean_total / orig_total) * 100, 1) if orig_total else 0.0,
        "categories": {
            k: {
                "count": v[0],
                "orig_mb": round(_mb(v[1]), 2),
                "lean_mb": round(_mb(v[2]), 2),
            }
            for k, v in cat_stats.items()
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Optimize extracted book assets into WebP (or lossless PNG) for lean HTML builds."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/book_assets_manifest.json"),
        help="Path to input asset manifest JSON (default: data/book_assets_manifest.json)",
    )
    parser.add_argument(
        "--src-dir",
        type=Path,
        default=None,
        help="Optional directory containing source asset files (overrides manifest relative parent)",
    )
    parser.add_argument(
        "--out-dir",
        "--output-dir",
        dest="out_dir",
        type=Path,
        default=Path("book_assets_lean"),
        help="Output directory for optimized assets (default: book_assets_lean)",
    )
    parser.add_argument(
        "--out-manifest",
        "--output-manifest",
        dest="out_manifest",
        type=Path,
        default=Path("data/book_assets_manifest_lean.json"),
        help="Output manifest JSON path (default: data/book_assets_manifest_lean.json)",
    )
    parser.add_argument(
        "--cover-quality",
        type=int,
        default=90,
        help="WebP quality (1-100) for full-page covers/artwork (default: 90)",
    )
    parser.add_argument(
        "--webp-method",
        type=int,
        default=6,
        help="WebP compression effort method 0-6 (default: 6)",
    )
    parser.add_argument(
        "--keep-png-formats",
        action="store_true",
        help="Keep non-cover PNG line-art/tables/logos as optimized PNG instead of lossless WebP",
    )
    args = parser.parse_args(argv)

    summary = run_optimization(
        args.manifest,
        args.out_dir,
        args.out_manifest,
        src_dir=args.src_dir,
        cover_quality=args.cover_quality,
        webp_method=args.webp_method,
        keep_png_formats=args.keep_png_formats,
    )

    print(f"Optimized {summary['asset_count']} assets -> {args.out_dir}")
    print(
        f"Total: {summary['orig_mb']:.2f} MB -> {summary['lean_mb']:.2f} MB "
        f"(-{summary['reduction_pct']:.1f}%)"
    )
    print(f"Estimated Base64 image payload in HTML: {summary['est_b64_mb']:.2f} MB")
    for cat, st in summary["categories"].items():
        print(f"  {cat}: {st['count']} files, {st['orig_mb']:.2f} MB -> {st['lean_mb']:.2f} MB")
    print(f"Manifest written: {args.out_manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
