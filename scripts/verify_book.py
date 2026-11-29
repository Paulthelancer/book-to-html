#!/usr/bin/env python3
r"""
Portable Static, Structural & Fidelity Verifier for Compiled Offline HTML Books.

Verifies any book compiled with the `book-to-html` skill pipeline:
  1. Page JSONs (`--pages-dir`): validates page JSON schema, numbering, and balanced
     `$` / `$$` LaTeX delimiters across text, lists, steps, captions, and table cells.
  2. Asset Manifest & Disk Files (`--manifest`, `--assets-dir`): validates every asset
     exists on disk, decodes via PIL with width > 0 and height > 0, and optionally
     verifies `--expected-figures` coverage.
  3. Compiled HTML (`--html`):
     - Offline purity: zero `http://`, `https://`, or `//` asset references, and every
       `<img>` (except empty `#lightboxImg`) uses a valid `data:image/...;base64,...` URI.
     - Strict Base64 validation (`base64.b64decode(..., validate=True)`) + PIL decode.
     - Manifest asset coverage in HTML (via SHA-256 hash or `data-asset-id`).
     - KaTeX integrity: `.katex-error == 0`, embedded `data:font/woff2;base64,` fonts
       when KaTeX is used, and zero raw LaTeX commands or stray `$` / `$$` leaks in
       visible text nodes.
     - Page completeness: `[data-pdf-page]` markers cover `--expected-pages` (or all
       discovered `pNNN.json` pages).
     - Internal TOC anchor links: non-empty TOC links and zero broken `#id` targets.
     - Configurable theme CSS tokens (`--themes`) and optional landmarks (`--landmarks`).
  4. Optional Steam Table thermodynamic check (`--steam-check`): verifies `|(hf + hfg) - hg| <= 0.25`,
     monotonic T/P, and `#unified-steam-table` when enabled for thermodynamic books.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Comment, NavigableString
from PIL import Image

RAW_LATEX_CMD_RE = re.compile(
    r"\\(?:frac|times|circ|text|sqrt|Delta|eta|alpha|beta|gamma|approx|leq|geq|cdot|div|pm|sum|left|right|begin|end|mathrm|mathbf|overline|underline)\b"
)
RAW_BRACE_SCRIPT_RE = re.compile(r"(?:_|\^)\{[^{}\n]{1,40}\}")
INLINE_MATH_LEAK_RE = re.compile(r"\$(?:[^$\n]{1,140})\$")
DATA_URI_RE = re.compile(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", re.DOTALL)
FLOAT_RE = re.compile(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?")
PAGE_FILE_RE = re.compile(r"^p(\d+)\.json$", re.IGNORECASE)


class VerificationReport:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.metrics: dict[str, Any] = {}

    def fail(self, msg: str) -> None:
        self.failures.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    @property
    def ok(self) -> bool:
        return len(self.failures) == 0


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_numbers(text: str) -> list[float]:
    vals: list[float] = []
    for m in FLOAT_RE.findall(text):
        try:
            vals.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return vals


def normalize_header(text: str) -> str:
    cleaned = re.sub(r"\\[a-zA-Z]+", "", text)
    cleaned = re.sub(r"[\s_${}()\[\]/°·]+", "", cleaned).lower()
    return cleaned


def parse_int_spec(spec: str | None) -> list[int]:
    """Parse range/list strings like '1-19,23-39,43' into a sorted unique list of ints."""
    if not spec or not spec.strip():
        return []
    result: set[int] = set()
    for part in spec.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            bounds = token.split("-", 1)
            start, end = int(bounds[0].strip()), int(bounds[1].strip())
            if end < start:
                raise ValueError(f"Invalid descending range '{token}' in '{spec}'")
            result.update(range(start, end + 1))
        else:
            result.add(int(token))
    return sorted(result)


def _resolve_path(root: Path, raw_path: str | Path) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (root / p)


def _discover_html(root: Path) -> Path | None:
    index_html = root / "index.html"
    if index_html.is_file():
        return index_html
    candidates = [
        p
        for p in sorted(root.glob("*.html"))
        if p.name.lower() != "book_reader_shell.html"
    ]
    if len(candidates) == 1:
        return candidates[0]
    return None


def _normalize_manifest_entries(manifest_raw: Any) -> dict[str, dict[str, Any]]:
    if isinstance(manifest_raw, dict):
        if "assets" in manifest_raw and isinstance(manifest_raw["assets"], dict):
            return manifest_raw["assets"]
        if "assets" in manifest_raw and isinstance(manifest_raw["assets"], list):
            return {
                str(e["asset_id"]): e
                for e in manifest_raw["assets"]
                if isinstance(e, dict) and e.get("asset_id")
            }
        entries: dict[str, dict[str, Any]] = {}
        for k, v in manifest_raw.items():
            if isinstance(v, dict) and any(
                x in v for x in ("filename", "file", "path", "pdf_page", "width")
            ):
                entries[k] = v
        if entries:
            return entries
    if isinstance(manifest_raw, list):
        return {
            str(e["asset_id"]): e
            for e in manifest_raw
            if isinstance(e, dict) and e.get("asset_id")
        }
    return {}


def _extract_fig_numbers_from_entry(asset_id: str, entry: dict[str, Any]) -> set[int]:
    nums: set[int] = set()
    for key in ("figure_number", "fig_num"):
        val = entry.get(key)
        if isinstance(val, int) and val >= 1:
            nums.add(val)
    for key in ("figures", "figure_numbers"):
        val = entry.get(key)
        if isinstance(val, list):
            for x in val:
                if isinstance(x, int) and x >= 1:
                    nums.add(x)

    m_single = re.fullmatch(r"fig_(\d+)", asset_id.lower())
    if m_single:
        nums.add(int(m_single.group(1)))
    m_pair = re.fullmatch(r"fig_(\d+)_(\d+)", asset_id.lower())
    if m_pair:
        a, b = int(m_pair.group(1)), int(m_pair.group(2))
        if 1 <= a <= b and (b - a) <= 20:
            nums.update(range(a, b + 1))
    if asset_id.lower().startswith("fig_") and isinstance(entry.get("caption"), str):
        for fm in re.findall(r"\bFig\.?\s*(\d+)\b", entry["caption"], flags=re.IGNORECASE):
            nums.add(int(fm))
    return nums


def _extract_expected_pages_from_manifest(manifest_raw: Any) -> list[int]:
    if not isinstance(manifest_raw, dict):
        return []
    for key in ("expected_pages", "pdf_pages", "pages"):
        val = manifest_raw.get(key)
        if isinstance(val, list) and all(isinstance(x, int) for x in val):
            return sorted(set(val))
        if isinstance(val, str) and val.strip():
            return parse_int_spec(val)
    return []


def check_page_jsons(
    pages_dir: Path,
    expected_pages: list[int] | None,
    report: VerificationReport,
) -> tuple[dict[int, dict[str, Any]], bool]:
    """Validate page JSON files in `pages_dir` and return `(loaded_pages, has_math)`."""
    if not pages_dir.is_dir():
        if expected_pages:
            report.fail(f"Missing pages directory: {pages_dir}")
        else:
            report.warn(f"Pages directory not found (skipping JSON scan): {pages_dir}")
        return {}, False

    discovered: dict[int, Path] = {}
    for pfile in sorted(pages_dir.glob("*.json")):
        m = PAGE_FILE_RE.match(pfile.name)
        if m:
            discovered[int(m.group(1))] = pfile

    target_pages = expected_pages if expected_pages else sorted(discovered.keys())
    if not target_pages:
        report.warn(f"No pNNN.json files found in {pages_dir}")
        return {}, False

    loaded_pages: dict[int, dict[str, Any]] = {}
    missing_pages: list[int] = []

    for pno in target_pages:
        pfile = discovered.get(pno) or (pages_dir / f"p{pno:03d}.json")
        if not pfile.is_file():
            missing_pages.append(pno)
            continue
        try:
            data = json.loads(pfile.read_text(encoding="utf-8"))
        except Exception as exc:
            report.fail(f"Invalid JSON in {pfile.name}: {exc}")
            continue
        if data.get("pdf_page") != pno:
            report.fail(f"{pfile.name}: pdf_page={data.get('pdf_page')} != expected {pno}")
        blocks = data.get("blocks")
        if not isinstance(blocks, list) or len(blocks) == 0:
            report.fail(f"{pfile.name}: missing or empty 'blocks' list")
        loaded_pages[pno] = data

    if missing_pages:
        report.fail(
            f"Missing {len(missing_pages)} expected page JSONs in {pages_dir}: {missing_pages[:20]}"
        )

    unbalanced_math: list[str] = []
    has_math_delims = False
    for pno, pdata in sorted(loaded_pages.items()):
        for idx, blk in enumerate(pdata.get("blocks", [])):
            if not isinstance(blk, dict):
                report.fail(f"p{pno:03d}.json block[{idx}] is not a dict")
                continue
            strings_to_check: list[tuple[str, str]] = []
            for key in ("text", "title", "subtitle", "caption", "latex"):
                if isinstance(blk.get(key), str):
                    strings_to_check.append((key, blk[key]))
            for list_key in ("items", "steps"):
                if isinstance(blk.get(list_key), list):
                    for li, item in enumerate(blk[list_key]):
                        if isinstance(item, str):
                            strings_to_check.append((f"{list_key}[{li}]", item))
            if isinstance(blk.get("rows"), list):
                for ri, row in enumerate(blk["rows"]):
                    if isinstance(row, list):
                        for ci, cell in enumerate(row):
                            if isinstance(cell, str):
                                strings_to_check.append((f"rows[{ri}][{ci}]", cell))
            for field, s in strings_to_check:
                if field == "latex" and s.strip():
                    has_math_delims = True
                    continue
                if "$" in s:
                    has_math_delims = True
                no_disp = re.sub(r"\$\$.*?\$\$", "", s, flags=re.DOTALL)
                if "$$" in no_disp:
                    unbalanced_math.append(f"p{pno:03d} block[{idx}].{field}: stray '$$'")
                unescaped = re.findall(r"(?<!\\)\$", no_disp)
                if len(unescaped) % 2 != 0:
                    unbalanced_math.append(
                        f"p{pno:03d} block[{idx}].{field}: odd number of '$' ({len(unescaped)}) in {s[:80]!r}"
                    )

    if unbalanced_math:
        report.fail(
            f"Unbalanced LaTeX delimiters in page JSONs ({len(unbalanced_math)}): {unbalanced_math[:10]}"
        )

    report.metrics["json_pages_found"] = len(loaded_pages)
    report.metrics["json_pages_expected"] = len(target_pages)
    return loaded_pages, has_math_delims


def check_manifest_and_assets(
    root: Path,
    manifest_path: Path,
    assets_dir: Path,
    expected_figures: list[int] | None,
    report: VerificationReport,
) -> tuple[dict[str, dict[str, Any]], list[int]]:
    if not manifest_path.is_file():
        report.fail(f"Missing manifest: {manifest_path}")
        return {}, []
    if not assets_dir.is_dir():
        report.fail(f"Missing assets directory: {assets_dir}")
        return {}, []

    try:
        manifest_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        report.fail(f"Invalid manifest JSON: {exc}")
        return {}, []

    entries = _normalize_manifest_entries(manifest_raw)
    if not entries:
        report.fail("Manifest contains zero asset entries")
        return {}, []

    manifest_expected_pages = _extract_expected_pages_from_manifest(manifest_raw)
    covered_figs: set[int] = set()

    for asset_id, entry in entries.items():
        rel_file = entry.get("filename") or entry.get("file") or entry.get("path")
        if not rel_file:
            report.fail(f"Manifest entry '{asset_id}' missing filename/file/path")
            continue
        fpath = Path(str(rel_file))
        if not fpath.is_absolute():
            cand_dir = assets_dir / fpath
            cand_name = assets_dir / fpath.name
            if cand_dir.is_file():
                fpath = cand_dir
            elif cand_name.is_file():
                fpath = cand_name
            else:
                fpath = root / fpath
        if not fpath.is_file():
            report.fail(f"Asset file missing on disk for '{asset_id}': {rel_file}")
            continue

        raw_bytes = fpath.read_bytes()
        try:
            with Image.open(io.BytesIO(raw_bytes)) as im:
                w, h = im.size
        except Exception as exc:
            report.fail(f"Corrupted image '{asset_id}' ({fpath}): {exc}")
            continue
        if w <= 0 or h <= 0:
            report.fail(f"Zero-dimension image '{asset_id}': {w}x{h}")
            continue

        entry["_resolved_path"] = str(fpath)
        entry["_sha256"] = sha256_bytes(raw_bytes)
        covered_figs.update(_extract_fig_numbers_from_entry(asset_id, entry))

    if expected_figures:
        missing_figs = sorted(set(expected_figures) - covered_figs)
        if missing_figs:
            report.fail(
                f"Missing expected figures from manifest/assets ({len(missing_figs)}): {missing_figs[:20]}"
            )
        report.metrics["manifest_figures_covered"] = f"{len(covered_figs & set(expected_figures))}/{len(expected_figures)}"
    else:
        report.metrics["manifest_figures_detected"] = len(covered_figs)

    report.metrics["manifest_assets_count"] = len(entries)
    return entries, manifest_expected_pages


def check_steam_tables_json(
    loaded_pages: dict[int, dict[str, Any]],
    steam_pages: list[int] | None,
    report: VerificationReport,
) -> None:
    """Optional thermodynamic energy-balance check for steam property tables."""
    steam_rows_checked = 0
    max_residual = 0.0
    bad_rows: list[str] = []
    pressures_abs: list[float] = []
    temps_c: list[float] = []

    target_pages = steam_pages if steam_pages else sorted(loaded_pages.keys())
    for pno in target_pages:
        pdata = loaded_pages.get(pno)
        if not pdata:
            continue
        for bi, blk in enumerate(pdata.get("blocks", [])):
            if blk.get("type") != "table":
                continue
            headers = blk.get("headers") or []
            rows = blk.get("rows") or []
            if headers and isinstance(headers[0], list):
                max_cols = max(len(hr) for hr in headers)
                merged_headers: list[str] = []
                for ci in range(max_cols):
                    parts = [str(hr[ci]) for hr in headers if ci < len(hr) and str(hr[ci]).strip()]
                    merged_headers.append(" ".join(parts))
                norm_headers = [normalize_header(h) for h in merged_headers]
            else:
                norm_headers = [normalize_header(str(h)) for h in headers]

            hf_cols = [i for i, h in enumerate(norm_headers) if "hf" in h and "hfg" not in h]
            hfg_cols = [i for i, h in enumerate(norm_headers) if "hfg" in h]
            hg_cols = [i for i, h in enumerate(norm_headers) if "hg" in h]
            t_cols = [i for i, h in enumerate(norm_headers) if "temp" in h or h in {"t", "tc", "tsat"}]
            p_abs_cols = [i for i, h in enumerate(norm_headers) if "abs" in h or "bara" in h]

            if not (hf_cols and hfg_cols and hg_cols):
                continue

            group_count = min(len(hf_cols), len(hfg_cols), len(hg_cols))
            for ri, row in enumerate(rows):
                if not isinstance(row, list):
                    continue
                for g in range(group_count):
                    c_hf, c_hfg, c_hg = hf_cols[g], hfg_cols[g], hg_cols[g]
                    if max(c_hf, c_hfg, c_hg) >= len(row):
                        continue
                    v_hf = extract_numbers(str(row[c_hf]))
                    v_hfg = extract_numbers(str(row[c_hfg]))
                    v_hg = extract_numbers(str(row[c_hg]))
                    if not (v_hf and v_hfg and v_hg):
                        continue
                    hf, hfg, hg = v_hf[0], v_hfg[0], v_hg[0]
                    residual = abs((hf + hfg) - hg)
                    steam_rows_checked += 1
                    if residual > max_residual:
                        max_residual = residual
                    if residual > 0.25:
                        bad_rows.append(
                            f"p{pno:03d} table[{bi}] row[{ri}]: hf={hf} + hfg={hfg} = {hf+hfg:.2f} vs hg={hg} (|diff|={residual:.3f} > 0.25)"
                        )

                    if g < len(t_cols) and t_cols[g] < len(row):
                        vt = extract_numbers(str(row[t_cols[g]]))
                        if vt:
                            temps_c.append(vt[0])
                    if g < len(p_abs_cols) and p_abs_cols[g] < len(row):
                        vp = extract_numbers(str(row[p_abs_cols[g]]))
                        if vp:
                            pressures_abs.append(vp[0])

    if steam_rows_checked == 0:
        report.fail("Steam table check enabled (--steam-check), but no hf/hfg/hg rows were found")
    if bad_rows:
        report.fail(f"Steam table energy balance failures ({len(bad_rows)} rows > 0.25 kJ/kg): {bad_rows[:8]}")
    if len(temps_c) >= 2:
        non_mono_t = [
            (i, temps_c[i - 1], temps_c[i])
            for i in range(1, len(temps_c))
            if temps_c[i] < temps_c[i - 1]
        ]
        if non_mono_t:
            report.fail(f"Steam table temperatures are non-monotonic at {len(non_mono_t)} transitions: {non_mono_t[:5]}")
    if len(pressures_abs) >= 2:
        non_mono_p = [
            (i, pressures_abs[i - 1], pressures_abs[i])
            for i in range(1, len(pressures_abs))
            if pressures_abs[i] < pressures_abs[i - 1]
        ]
        if non_mono_p:
            report.fail(f"Steam table pressures are non-monotonic at {len(non_mono_p)} transitions: {non_mono_p[:5]}")

    report.metrics["steam_table_rows_verified"] = steam_rows_checked
    report.metrics["steam_table_max_residual_kj_kg"] = round(max_residual, 4)


def _is_inside_excluded_latex_scan(node: NavigableString) -> bool:
    for parent in node.parents:
        name = getattr(parent, "name", None)
        if name in {"script", "style", "code", "pre", "noscript", "textarea", "math", "annotation"}:
            return True
        classes = parent.get("class") or []
        if "katex-mathml" in classes:
            return True
    return False


def check_compiled_html(
    html_path: Path,
    manifest_entries: dict[str, dict[str, Any]],
    expected_pages: list[int],
    *,
    themes: list[str],
    landmarks: list[str],
    require_katex: bool,
    has_math_in_json: bool,
    steam_check: bool,
    report: VerificationReport,
) -> None:
    if not html_path.is_file():
        report.fail(f"Missing compiled HTML: {html_path}")
        return

    html_text = html_path.read_text(encoding="utf-8")
    report.metrics["html_file"] = html_path.name
    report.metrics["html_size_mb"] = round(len(html_text.encode("utf-8")) / (1024 * 1024), 2)

    parser_name = "lxml" if importlib.util.find_spec("lxml") else "html.parser"
    soup = BeautifulSoup(html_text, parser_name)

    # 1. Offline purity (no external http(s) script/link/img/source, all img must be Data URI)
    external_refs: list[str] = []
    for tag in soup.find_all(["script", "link", "img", "source"]):
        for attr in ("src", "href"):
            val = tag.get(attr)
            if not val:
                continue
            v = val.strip()
            if v.startswith(("http://", "https://", "//")):
                external_refs.append(f"<{tag.name} {attr}={v[:80]}>")
            elif tag.name == "img" and not v.startswith("data:image/"):
                external_refs.append(f"<img src={v[:80]}> (not Data URI)")
    if external_refs:
        report.fail(f"Non-offline or non-Data-URI references in HTML ({len(external_refs)}): {external_refs[:10]}")

    # 2. Check <img> strict Base64 validate=True + PIL decode + manifest coverage
    imgs = soup.find_all("img")
    uri_cache: dict[str, tuple[int, int, str]] = {}
    html_hashes: set[str] = set()
    html_asset_ids: set[str] = {
        str(el.get("data-asset-id")).lower()
        for el in soup.select("[data-asset-id]")
        if el.get("data-asset-id")
    }
    broken_imgs: list[str] = []

    for idx, img in enumerate(imgs):
        src = (img.get("src") or "").strip()
        if img.get("id") == "lightboxImg" and src == "":
            continue
        aid = img.get("data-asset-id") or img.get("alt") or f"img#{idx}"
        if img.get("data-asset-id"):
            html_asset_ids.add(img["data-asset-id"].lower())

        if src in uri_cache:
            _, _, hsh = uri_cache[src]
            html_hashes.add(hsh)
            continue

        m = DATA_URI_RE.match(src)
        if not m:
            broken_imgs.append(f"{aid}: invalid data URI")
            continue
        try:
            b64_payload = re.sub(r"\s+", "", m.group(2))
            raw = base64.b64decode(b64_payload, validate=True)
            with Image.open(io.BytesIO(raw)) as pil_im:
                w, h = pil_im.size
            if w <= 0 or h <= 0:
                broken_imgs.append(f"{aid}: zero dimensions {w}x{h}")
                continue
            hsh = sha256_bytes(raw)
            uri_cache[src] = (w, h, hsh)
            html_hashes.add(hsh)
        except Exception as exc:
            broken_imgs.append(f"{aid}: decode failed ({exc})")

    if broken_imgs:
        report.fail(f"Broken or non-decodable embedded <img> tags ({len(broken_imgs)}): {broken_imgs[:10]}")

    pages_with_tables: set[int] = set()
    for tbl in soup.find_all("table"):
        page_el = tbl.find_parent(attrs={"data-pdf-page": True})
        if page_el:
            for num in re.findall(r"\d+", str(page_el.get("data-pdf-page", ""))):
                pages_with_tables.add(int(num))
        else:
            # Also check if any descendant or sibling inside same section has data-pdf-page
            sec_el = tbl.find_parent(["section", "article", "div"])
            if sec_el and sec_el.get("data-pdf-page"):
                for num in re.findall(r"\d+", str(sec_el.get("data-pdf-page", ""))):
                    pages_with_tables.add(int(num))

    missing_from_html: list[str] = []
    for asset_id, entry in manifest_entries.items():
        if entry.get("skip_html_check") or entry.get("replaced_by_table"):
            continue
        hsh = entry.get("_sha256")
        if not hsh:
            continue
        present = (hsh in html_hashes) or (asset_id.lower() in html_asset_ids)
        if not present:
            # Support composite assets broken into `parts` / `sub_assets` or `_a.._d` tiles
            parts = entry.get("parts") or entry.get("sub_assets")
            if isinstance(parts, list) and parts:
                present = all(
                    (manifest_entries.get(p, {}).get("_sha256") in html_hashes or str(p).lower() in html_asset_ids)
                    for p in parts
                )
            else:
                sub_keys = [
                    k for k in manifest_entries
                    if k.lower().startswith(f"{asset_id.lower()}_")
                    and manifest_entries[k].get("_sha256")
                ]
                if len(sub_keys) >= 2:
                    present = all(
                        (manifest_entries[k].get("_sha256") in html_hashes or k.lower() in html_asset_ids)
                        for k in sub_keys
                    )
        if not present and (str(entry.get("kind", "")).lower() == "table" or asset_id.lower().startswith("table_")):
            pdf_page = entry.get("pdf_page") or entry.get("source_pdf_page")
            if isinstance(pdf_page, int) and pdf_page in pages_with_tables:
                present = True
            elif len(pages_with_tables) > 0 and soup.find("table") is not None and pdf_page is None:
                present = True
        if not present:
            missing_from_html.append(asset_id)

    if missing_from_html:
        report.fail(f"Assets in manifest missing from compiled HTML ({len(missing_from_html)}): {missing_from_html[:15]}")

    report.metrics["html_img_tags"] = len(imgs)
    report.metrics["html_unique_images_decoded"] = len(uri_cache)

    # 3. KaTeX checks (.katex-error == 0, raw LaTeX leak scan, embedded fonts)
    katex_errors = soup.select(".katex-error")
    if katex_errors:
        samples = [el.get_text(" ", strip=True)[:80] for el in katex_errors[:5]]
        report.fail(f"Found {len(katex_errors)} .katex-error elements in HTML: {samples}")

    katex_els = soup.select(".katex")
    msupsub_els = soup.select(".katex .msupsub")
    styles_text = "\n".join(st.get_text() for st in soup.find_all("style"))
    woff2_count = len(re.findall(r"data:font/woff2;base64,", styles_text))

    katex_expected = require_katex or has_math_in_json or len(katex_els) > 0
    if katex_expected:
        if len(katex_els) == 0:
            report.fail("Zero .katex elements found in compiled HTML (math expected)")
        if ".katex" not in styles_text:
            report.fail("Compiled HTML <style> is missing KaTeX CSS (.katex rules)")
        if woff2_count == 0:
            report.fail("Compiled HTML <style> does not embed KaTeX woff2 fonts as base64 Data URIs")

    # Walk visible text nodes for unrendered LaTeX / stray $...$
    leaked_latex: list[str] = []
    leaked_dollar: list[str] = []
    for text_node in soup.find_all(string=True):
        if isinstance(text_node, Comment):
            continue
        if _is_inside_excluded_latex_scan(text_node):
            continue
        txt = str(text_node)
        if not txt.strip():
            continue
        if "$$" in txt:
            leaked_dollar.append(txt.strip()[:100])
        else:
            for m in INLINE_MATH_LEAK_RE.finditer(txt):
                snippet = m.group(0)
                if any(ch in snippet for ch in ("\\", "_", "^", "=", "+", "/")) or len(snippet) <= 12:
                    leaked_dollar.append(snippet[:100])
        if RAW_LATEX_CMD_RE.search(txt) or RAW_BRACE_SCRIPT_RE.search(txt):
            leaked_latex.append(txt.strip()[:100])

    if leaked_dollar:
        report.fail(f"Unrendered $ / $$ math blocks visible in HTML ({len(leaked_dollar)}): {leaked_dollar[:8]}")
    if leaked_latex:
        report.fail(f"Raw unrendered LaTeX commands/scripts visible in HTML ({len(leaked_latex)}): {leaked_latex[:8]}")

    report.metrics["embedded_woff2_fonts"] = woff2_count
    report.metrics["html_katex_count"] = len(katex_els)
    report.metrics["html_msupsub_count"] = len(msupsub_els)
    report.metrics["html_katex_errors"] = len(katex_errors)

    # 4. Page completeness via [data-pdf-page]
    pdf_page_markers: set[int] = set()
    for el in soup.select("[data-pdf-page]"):
        raw = str(el.get("data-pdf-page", "")).strip()
        for num in re.findall(r"\d+", raw):
            pdf_page_markers.add(int(num))

    if not pdf_page_markers:
        report.fail("No [data-pdf-page] attributes found in HTML; page provenance markers are required.")
        report.metrics["html_pdf_pages_marked"] = 0
    else:
        if expected_pages:
            missing_html_pages = sorted(set(expected_pages) - pdf_page_markers)
            if missing_html_pages:
                report.fail(
                    f"PDF pages missing from HTML [data-pdf-page] markers ({len(missing_html_pages)}): {missing_html_pages[:20]}"
                )
            report.metrics["html_pdf_pages_marked"] = len(pdf_page_markers & set(expected_pages))
        else:
            report.metrics["html_pdf_pages_marked"] = len(pdf_page_markers)

    # 5. Optional Steam table DOM check
    if steam_check:
        unified_steam = soup.select_one("#unified-steam-table")
        if not unified_steam:
            report.warn("--steam-check enabled: #unified-steam-table container not present in HTML")
        else:
            steam_tbl = unified_steam.select_one("table.steam-table")
            if not steam_tbl:
                report.fail("#unified-steam-table is missing <table class='steam-table'>")
            else:
                data_rows = [
                    tr
                    for tr in steam_tbl.select("tbody tr")
                    if "steam-page-divider" not in (tr.get("class") or [])
                ]
                if len(data_rows) == 0:
                    report.fail("#unified-steam-table contains 0 data rows")
                report.metrics["html_unified_steam_rows"] = len(data_rows)

    # 6. Internal TOC anchor links
    toc_links = soup.select(
        "#tocNav a[href^='#'], nav a[href^='#'], .toc a[href^='#'], #toc a[href^='#'], aside a[href^='#']"
    )
    all_ids = {el.get("id") for el in soup.find_all(id=True)}
    broken_toc = [a.get("href") for a in toc_links if a.get("href", "#")[1:] not in all_ids]
    if not toc_links:
        report.fail("No TOC internal anchor links found in HTML")
    elif broken_toc:
        report.fail(f"Broken TOC anchor targets ({len(broken_toc)}): {broken_toc[:8]}")
    report.metrics["toc_links_count"] = len(toc_links)

    # 7. Optional landmarks & theme checks
    if landmarks:
        full_body_text = soup.body.get_text(" ", strip=True) if soup.body else ""
        for lm in landmarks:
            if lm.lower() not in full_body_text.lower():
                report.fail(f"Required book landmark missing from compiled HTML: '{lm}'")

    for theme in themes:
        if f'data-theme="{theme}"' not in html_text and f"data-theme='{theme}'" not in html_text:
            report.fail(f"Theme '{theme}' selector missing from compiled HTML")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify compiled offline HTML book, asset manifest, page JSONs, KaTeX, and links."
    )
    parser.add_argument("--root", default=".", help="Workspace/project root directory (default: .)")
    parser.add_argument(
        "--html",
        default=None,
        help="Path to compiled HTML (relative to --root if not absolute; auto-discovers single *.html if omitted)",
    )
    parser.add_argument(
        "--manifest",
        default="data/book_assets_manifest.json",
        help="Path to assets manifest JSON (default: data/book_assets_manifest.json)",
    )
    parser.add_argument(
        "--assets-dir",
        default="book_assets",
        help="Path to assets directory (default: book_assets)",
    )
    parser.add_argument(
        "--pages-dir",
        default="data/book_pages",
        help="Path to transcribed pNNN.json directory (default: data/book_pages)",
    )
    parser.add_argument(
        "--expected-pages",
        default=None,
        help="Comma-separated page numbers/ranges e.g. '1-19,23-39,43-61' (defaults to manifest/pages-dir)",
    )
    parser.add_argument(
        "--expected-figures",
        default=None,
        help="Optional figure numbers/ranges e.g. '1-90' to enforce in manifest",
    )
    parser.add_argument(
        "--steam-check",
        action="store_true",
        help="Enable thermodynamic steam table hf + hfg = hg & monotonicity checks",
    )
    parser.add_argument(
        "--steam-pages",
        default=None,
        help="Optional page range for --steam-check e.g. '15-19' (default: auto-scan all tables)",
    )
    parser.add_argument(
        "--themes",
        default="sepia,sage,charcoal,alabaster",
        help="Comma-separated reading themes to verify in HTML/CSS (pass '' to skip)",
    )
    parser.add_argument(
        "--landmarks",
        default="",
        help="Optional comma-separated text landmarks that must appear in <body>",
    )
    parser.add_argument(
        "--require-katex",
        action="store_true",
        help="Fail if zero .katex elements are found even when no math was detected in JSON",
    )
    parser.add_argument("--json-report", default=None, help="Optional path to write JSON report")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if args.html:
        html_path = _resolve_path(root, args.html)
    else:
        discovered = _discover_html(root)
        if not discovered:
            print(
                f"ERROR: Could not auto-discover a unique compiled HTML file in {root}. Pass --html <path>.",
                file=sys.stderr,
            )
            return 1
        html_path = discovered

    manifest_path = _resolve_path(root, args.manifest)
    assets_dir = _resolve_path(root, args.assets_dir)
    pages_dir = _resolve_path(root, args.pages_dir)

    cli_expected_pages = parse_int_spec(args.expected_pages)
    expected_figures = parse_int_spec(args.expected_figures)
    steam_pages = parse_int_spec(args.steam_pages)
    themes = [t.strip() for t in args.themes.split(",") if t.strip()]
    landmarks = [lm.strip() for lm in args.landmarks.split(",") if lm.strip()]

    report = VerificationReport()

    manifest_entries, manifest_pages = check_manifest_and_assets(
        root, manifest_path, assets_dir, expected_figures or None, report
    )
    effective_expected_pages = cli_expected_pages or manifest_pages or None
    loaded_pages, has_math_in_json = check_page_jsons(
        pages_dir, effective_expected_pages, report
    )

    if args.steam_check:
        check_steam_tables_json(loaded_pages, steam_pages or None, report)

    final_expected_pages = effective_expected_pages or sorted(loaded_pages.keys())
    check_compiled_html(
        html_path,
        manifest_entries,
        final_expected_pages,
        themes=themes,
        landmarks=landmarks,
        require_katex=args.require_katex,
        has_math_in_json=has_math_in_json,
        steam_check=args.steam_check,
        report=report,
    )

    summary = {
        "status": "PASS" if report.ok else "FAIL",
        "metrics": report.metrics,
        "warnings": report.warnings,
        "failures": report.failures,
    }
    if args.json_report:
        out_report = Path(args.json_report)
        out_report.parent.mkdir(parents=True, exist_ok=True)
        out_report.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("=" * 72)
    print(f"BOOK HTML VERIFICATION: {summary['status']}")
    print("=" * 72)
    for k, v in report.metrics.items():
        print(f"  {k}: {v}")
    if report.warnings:
        print("\nWARNINGS:")
        for w in report.warnings:
            print(f"  [WARN] {w}")
    if report.failures:
        print("\nFAILURES:")
        for f in report.failures:
            print(f"  [FAIL] {f}")
    print("=" * 72)
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
