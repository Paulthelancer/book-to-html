#!/usr/bin/env python3
"""
Portable Single-File Offline Book Compiler (`book-to-html` Skill).

Merges structured per-page JSONs (`data/book_pages/pNNN.json`), extracted
assets (`data/book_assets_manifest*.json` + `book_assets*/`), offline KaTeX
(`scripts/render_katex.mjs`), and `resources/book_reader_shell.html` into a
100% self-contained single-file HTML edition.

Usage:
  python scripts/compile_book_html.py \\
    --pages-dir data/book_pages \\
    --manifest data/book_assets_manifest.json \\
    --assets-dir book_assets \\
    --katex-dir assets/katex \\
    --title "My Technical Course" \\
    --output output/Book.html
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = SKILL_ROOT / "resources" / "book_reader_shell.html"
DEFAULT_RENDER_KATEX = Path(__file__).resolve().parent / "render_katex.mjs"

MATH_PATTERN = re.compile(
    r"(?<!\\)\$\$(.+?)(?<!\\)\$\$|(?<!\\)\$([^$\n]+?)(?<!\\)\$",
    re.DOTALL,
)
RAW_LATEX_LEAK_RE = re.compile(
    r"\\(?:frac|times|circ|text|mathrm|mathbf|sqrt|approx|leq|geq|neq|pm|Delta|eta|sum|cdot)\b"
)


@dataclass
class BuildStats:
    pages_compiled: int = 0
    sections_compiled: int = 0
    figures_embedded: int = 0
    unique_assets_embedded: int = 0
    equations_inline: int = 0
    equations_display: int = 0
    tables_rendered: int = 0
    steam_table_rows: int = 0
    model_answer_toggles: int = 0
    toc_entries: int = 0
    warnings: list[str] = field(default_factory=list)


def slugify(text: str, existing: set[str] | None = None) -> str:
    clean = re.sub(r"\$\$?.*?\$\$?", "", text)
    clean = re.sub(r"[^a-zA-Z0-9]+", "-", clean.lower()).strip("-") or "section"
    if existing is None:
        return clean
    candidate = clean
    idx = 2
    while candidate in existing:
        candidate = f"{clean}-{idx}"
        idx += 1
    existing.add(candidate)
    return candidate


def strip_math_delimiters(expr: str) -> str:
    s = expr.strip()
    if s.startswith("$$") and s.endswith("$$") and len(s) >= 4:
        return s[2:-2].strip()
    if s.startswith("$") and s.endswith("$") and len(s) >= 2:
        return s[1:-1].strip()
    return s


class AssetStore:
    """Loads asset metadata from manifest and encodes images once as base64 Data URIs."""

    def __init__(self, manifest_path: Path, assets_dir: Path, project_root: Path | None = None) -> None:
        if not manifest_path.exists():
            raise FileNotFoundError(f"Missing assets manifest: {manifest_path}")
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.manifest_path = manifest_path
        self.assets_dir = assets_dir
        self.project_root = project_root or manifest_path.resolve().parent
        self.assets: dict[str, dict[str, Any]] = {}
        self._uri_cache: dict[str, str] = {}

        if isinstance(raw, dict):
            if "assets" in raw and isinstance(raw["assets"], (dict, list)):
                items = raw["assets"]
                if isinstance(items, dict):
                    for k, v in items.items():
                        entry = dict(v) if isinstance(v, dict) else {"filename": str(v)}
                        entry.setdefault("asset_id", k)
                        self.assets[k] = entry
                else:
                    for item in items:
                        self.assets[item["asset_id"]] = item
            else:
                for k, v in raw.items():
                    if isinstance(v, dict) and ("filename" in v or "file" in v or "path" in v):
                        entry = dict(v)
                        entry.setdefault("asset_id", k)
                        self.assets[k] = entry
        elif isinstance(raw, list):
            for item in raw:
                self.assets[item["asset_id"]] = item

    def has(self, asset_id: str) -> bool:
        return asset_id in self.assets

    def get_meta(self, asset_id: str) -> dict[str, Any]:
        if asset_id not in self.assets:
            raise KeyError(f"Asset '{asset_id}' not found in {self.manifest_path}")
        return self.assets[asset_id]

    def resolve_path(self, asset_id: str) -> Path:
        meta = self.get_meta(asset_id)
        rel = meta.get("filename") or meta.get("file") or meta.get("path")
        if not rel:
            raise ValueError(f"Asset '{asset_id}' has no filename/path in manifest")
        p = Path(rel)
        if not p.is_absolute():
            for base in (self.assets_dir, self.project_root, self.manifest_path.parent):
                cand = base / p
                if cand.exists():
                    return cand
            p = self.assets_dir / p
        if not p.exists():
            raise FileNotFoundError(f"Asset file missing on disk for '{asset_id}': {p}")
        return p

    def get_data_uri(self, asset_id: str) -> str:
        if asset_id in self._uri_cache:
            return self._uri_cache[asset_id]
        path = self.resolve_path(asset_id)
        data = path.read_bytes()
        if not data:
            raise ValueError(f"Asset file is empty for '{asset_id}': {path}")
        mime, _ = mimetypes.guess_type(path.name)
        if not mime:
            mime = "image/webp" if path.suffix.lower() == ".webp" else "image/png"
        uri = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        self._uri_cache[asset_id] = uri
        return uri


class KatexBatchEngine:
    """Build-time LaTeX renderer backed by `render_katex.mjs --batch-json`."""

    def __init__(self, render_mjs_path: Path, katex_dir: Path | None = None, allow_no_katex: bool = False) -> None:
        self.render_mjs_path = render_mjs_path
        self.katex_dir = katex_dir
        self.allow_no_katex = allow_no_katex
        self._cache: dict[tuple[str, bool], str] = {}
        self.katex_css: str = ""

    def compile_css_and_formulas(self, items: list[tuple[str, bool]]) -> str:
        unique_items = [item for item in dict.fromkeys(items) if item not in self._cache]
        if self.katex_dir is None and not (Path.cwd() / "assets" / "katex").exists():
            if not unique_items and self.allow_no_katex:
                return ""
        if not self.render_mjs_path.exists():
            if self.allow_no_katex and not unique_items:
                return ""
            raise FileNotFoundError(f"Missing KaTeX renderer script: {self.render_mjs_path}")

        cmd = ["node", str(self.render_mjs_path), "--batch-json"]
        if self.katex_dir is not None:
            cmd.extend(["--katex-dir", str(self.katex_dir)])
        payload: dict[str, Any] = {
            "css": not bool(self.katex_css),
            "items": [{"id": i, "latex": expr, "display": disp} for i, (expr, disp) in enumerate(unique_items)],
        }
        res = subprocess.run(cmd, input=json.dumps(payload, ensure_ascii=False), capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0:
            if self.allow_no_katex and not unique_items:
                return ""
            raise RuntimeError(f"render_katex.mjs failed (exit {res.returncode}):\n{res.stderr}\n{res.stdout[:800]}")
        parsed = json.loads(res.stdout)
        if payload["css"]:
            css = parsed.get("css", "")
            if not css or "data:font/woff2;base64," not in css:
                raise RuntimeError("render_katex.mjs did not return base64 font-embedded CSS")
            self.katex_css = css
        for key, out_obj in zip(unique_items, parsed.get("items", [])):
            rendered_html = out_obj.get("html", "")
            if not rendered_html or "katex-error" in rendered_html:
                raise RuntimeError(f"Invalid KaTeX output for {key!r}")
            self._cache[key] = rendered_html
        return self.katex_css

    def get(self, latex: str, display_mode: bool = False) -> str:
        key = (latex, display_mode)
        if key not in self._cache:
            self.compile_css_and_formulas([key])
        return self._cache[key]


def extract_math_from_text(text: str) -> list[tuple[str, bool]]:
    found: list[tuple[str, bool]] = []
    for match in MATH_PATTERN.finditer(text or ""):
        if match.group(1) is not None:
            found.append((match.group(1).strip(), True))
        elif match.group(2) is not None:
            found.append((match.group(2).strip(), False))
    return found


def format_inline_markdown_segment(segment: str, preserve_newlines: bool = True) -> str:
    escaped = html.escape(segment, quote=False).replace("\\$", "$")
    code_spans: list[str] = []

    def _protect_code(match: re.Match[str]) -> str:
        tok = f"\x00CODESPAN{len(code_spans)}\x00"
        code_spans.append(f"<code>{match.group(1)}</code>")
        return tok

    escaped = re.sub(r"`([^`]+?)`", _protect_code, escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^\s*][^*]*?[^\s*]|[^\s*])\*(?!\*)", r"<em>\1</em>", escaped)
    for idx, span_html in enumerate(code_spans):
        escaped = escaped.replace(f"\x00CODESPAN{idx}\x00", span_html)
    if preserve_newlines:
        escaped = re.sub(r"\r?\n", "<br>", escaped)
    return escaped


def _check_plain_segment_for_leaks(segment: str, context_label: str) -> None:
    stripped = segment.replace("\\$", "")
    if "$" in stripped and re.search(r"\$[^$\n]*\\[A-Za-z]+", stripped):
        raise ValueError(f"Unmatched '$' math delimiter in {context_label}: {segment!r}")
    leak = RAW_LATEX_LEAK_RE.search(stripped)
    if leak:
        raise ValueError(f"Unwrapped LaTeX command '{leak.group(0)}' outside $...$ in {context_label}: {segment!r}")


def render_rich_text(
    text: str,
    katex: KatexBatchEngine,
    stats: BuildStats,
    context_label: str = "",
    preserve_newlines: bool = True,
) -> str:
    if not text:
        return ""
    parts: list[str] = []
    last_idx = 0
    for match in MATH_PATTERN.finditer(text):
        before = text[last_idx : match.start()]
        if before:
            _check_plain_segment_for_leaks(before, context_label)
            parts.append(format_inline_markdown_segment(before, preserve_newlines=preserve_newlines))
        if match.group(1) is not None:
            rendered = katex.get(match.group(1).strip(), display_mode=True)
            stats.equations_display += 1
            parts.append(f'<div class="equation-block"><div class="eq-body">{rendered}</div></div>')
        else:
            rendered = katex.get(match.group(2).strip(), display_mode=False)
            stats.equations_inline += 1
            parts.append(rendered)
        last_idx = match.end()
    tail = text[last_idx:]
    if tail:
        _check_plain_segment_for_leaks(tail, context_label)
        parts.append(format_inline_markdown_segment(tail, preserve_newlines=preserve_newlines))
    return "".join(parts)


def strip_for_search(text: str) -> str:
    if not text:
        return ""
    out = re.sub(r"\$\$(.+?)\$\$", r" \1 ", text, flags=re.DOTALL)
    out = re.sub(r"\$([^$\n]+?)\$", r" \1 ", out)
    out = re.sub(r"[`*_]", "", out)
    out = re.sub(r"\^\{?\s*\\circ\s*\}?", "°", out)
    out = re.sub(r"\\circ\b", "°", out)
    out = re.sub(r"\\times\b", "×", out)
    out = re.sub(r"\\text\{([^}]*)\}", r"\1", out)
    return re.sub(r"\s+", " ", out).strip()


def collect_all_math(pages: list[dict[str, Any]]) -> list[tuple[str, bool]]:
    exprs: list[tuple[str, bool]] = []

    def scan_value(val: Any) -> None:
        if isinstance(val, str):
            exprs.extend(extract_math_from_text(val))
        elif isinstance(val, list):
            for item in val:
                scan_value(item)
        elif isinstance(val, dict):
            if val.get("type") == "equation":
                clean = strip_math_delimiters(val.get("latex") or val.get("text") or "")
                if clean:
                    exprs.append((clean, True))
            else:
                for k, v in val.items():
                    if k not in {"type", "asset_id", "section_id", "table_kind"}:
                        scan_value(v)

    for page in pages:
        scan_value(page.get("blocks", []))
    return exprs


def load_pages(pages_dir: Path) -> list[dict[str, Any]]:
    if not pages_dir.exists():
        raise FileNotFoundError(f"Missing pages directory: {pages_dir}")
    files = sorted(pages_dir.glob("p*.json"))
    if not files:
        raise FileNotFoundError(f"No pNNN.json files found in {pages_dir}")
    pages = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    pages.sort(key=lambda p: int(p["pdf_page"]))
    return pages


def is_numeric_cell(cell_text: str) -> bool:
    plain = strip_for_search(str(cell_text)).strip()
    return bool(re.match(r"^[+-]?\d+(?:[.,]\d+)?(?:\s*%|\s*-\s*\d+(?:[.,]\d+)?)?$", plain))


def render_table_block(block: dict[str, Any], katex: KatexBatchEngine, stats: BuildStats, ctx: str) -> str:
    table_kind = block.get("table_kind", "standard")
    caption = block.get("caption") or ""
    headers = block.get("headers") or []
    rows = block.get("rows") or []

    stats.tables_rendered += 1
    if table_kind == "steam_table":
        stats.steam_table_rows += len(rows)

    wrap_cls, tbl_cls = "table-wrap", "book-table"
    is_steam = table_kind == "steam_table"
    if is_steam:
        wrap_cls, tbl_cls = "table-wrap steam-table-wrap", "steam-table"
    elif table_kind == "discharge_table":
        wrap_cls, tbl_cls = "table-wrap discharge-table-wrap", "discharge-table"
    elif table_kind == "toc":
        wrap_cls, tbl_cls = "table-wrap toc-table-wrap", "toc-table"

    out = [f'<div class="{wrap_cls}">']
    if caption:
        out.append(f'<div class="table-caption">{render_rich_text(caption, katex, stats, f"{ctx}.table.caption")}</div>')
    out.append(f'<table class="{tbl_cls}">')

    if headers:
        out.append("<thead>")
        header_rows = headers if isinstance(headers[0], list) else [headers]
        for hr in header_rows:
            out.append("<tr>")
            for idx, cell in enumerate(hr):
                cls = ' class="num"' if (is_steam or (table_kind == "discharge_table" and idx > 0)) else ""
                out.append(f"<th{cls}>{render_rich_text(str(cell), katex, stats, f'{ctx}.table.th')}</th>")
            out.append("</tr>")
        out.append("</thead>")

    out.append("<tbody>")
    for row in rows:
        out.append("<tr>")
        for cell in row:
            cell_str = "" if cell is None else str(cell)
            cls = ' class="num"' if (is_numeric_cell(cell_str) or is_steam) else ""
            out.append(f"<td{cls}>{render_rich_text(cell_str, katex, stats, f'{ctx}.table.td')}</td>")
        out.append("</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def render_unified_steam_table(steam_pages: list[dict[str, Any]], katex: KatexBatchEngine, stats: BuildStats) -> str:
    first_block = steam_pages[0]["blocks"][0]
    headers = first_block.get("headers") or []
    col_count = max(len(headers), 1)
    total_rows = sum(len(pg["blocks"][0].get("rows") or []) for pg in steam_pages)
    first_pr = steam_pages[0].get("printed_page") or steam_pages[0]["pdf_page"]
    last_pr = steam_pages[-1].get("printed_page") or steam_pages[-1]["pdf_page"]
    lbl = f"p. {first_pr}" if first_pr == last_pr else f"pp. {first_pr}–{last_pr}"

    stats.tables_rendered += 1
    stats.steam_table_rows += total_rows

    out = [
        '<div class="book-page book-page-steam-tables">',
        f'<div class="page-marker" aria-label="Original pages {html.escape(lbl)}">{html.escape(lbl)}</div>',
        '<div class="table-wrap steam-table-wrap" id="unified-steam-table">',
        '<div class="steam-filter-bar">'
        '<label for="steamTableFilter">Quick Lookup:</label>'
        '<input type="search" id="steamTableFilter" class="steam-filter-input" placeholder="Filter table rows..." autocomplete="off">'
        f'<span id="steamFilterCount" class="steam-filter-count">{total_rows} rows</span>'
        "</div>",
        '<table class="steam-table">',
    ]
    if headers:
        out.append("<thead><tr>")
        for cell in headers:
            out.append(f'<th class="num">{render_rich_text(str(cell), katex, stats, "unified_table.th")}</th>')
        out.append("</tr></thead>")

    out.append("<tbody>")
    for pg in steam_pages:
        pdf_p = int(pg["pdf_page"])
        pr_p = str(pg.get("printed_page") or "")
        tbl_blk = pg["blocks"][0]
        cap = str(tbl_blk.get("caption") or "Reference Table")
        out.append(
            f'<tr class="steam-page-divider" id="pdf-p{pdf_p:03d}" data-pdf-page="{pdf_p}" '
            f'data-printed-page="{html.escape(pr_p, quote=True)}">'
            f'<td colspan="{col_count}">Page {html.escape(pr_p or str(pdf_p))} &mdash; {html.escape(cap)}</td></tr>'
        )
        for row in tbl_blk.get("rows") or []:
            out.append("<tr>")
            for cell in row:
                out.append(f'<td class="num">{render_rich_text("" if cell is None else str(cell), katex, stats, f"p{pdf_p:03d}.td")}</td>')
            out.append("</tr>")
    out.append("</tbody></table></div></div>")
    return "".join(out)


def render_figure_block(
    block: dict[str, Any],
    assets: AssetStore,
    katex: KatexBatchEngine,
    stats: BuildStats,
    ctx: str,
    used_ids: set[str] | None = None,
) -> str:
    asset_id = block["asset_id"]
    uri = assets.get_data_uri(asset_id)
    meta = assets.get_meta(asset_id)
    caption = block.get("caption") or meta.get("caption") or ""
    alt_text = html.escape(strip_for_search(caption) or asset_id, quote=True)
    cap_html = render_rich_text(caption, katex, stats, f"{ctx}.fig.caption") if caption else ""
    stats.figures_embedded += 1

    fig_id = slugify(asset_id, used_ids)
    parts = [
        f'<figure class="book-figure" id="{fig_id}" data-asset-id="{html.escape(asset_id, quote=True)}">',
        '<div class="book-figure-mat">',
        f'<img src="{uri}" alt="{alt_text}" loading="lazy">',
        '<span class="figure-zoom-hint">Click to zoom</span>',
        "</div>",
    ]
    if cap_html:
        cap_fmt = re.sub(r"^(Fig(?:ure)?\.?\s*\d+[a-z]?)", r'<span class="fig-label">\1</span>', cap_html, count=1, flags=re.IGNORECASE)
        parts.append(f"<figcaption>{cap_fmt}</figcaption>")
    parts.append("</figure>")
    return "".join(parts)


def render_block(
    block: dict[str, Any],
    page: dict[str, Any],
    assets: AssetStore,
    katex: KatexBatchEngine,
    stats: BuildStats,
    used_ids: set[str],
    toc_items: list[dict[str, Any]],
    config: dict[str, Any],
) -> str:
    btype = block.get("type", "p")
    pdf_page = int(page["pdf_page"])
    printed_page = page.get("printed_page")
    section_id = page.get("section_id", "main")
    ctx = f"p{pdf_page:03d}"

    exam_sections = set(config.get("exam_sections", ["final", "assess"]))
    answer_sections = set(config.get("answer_sections", ["answers"]))

    if btype == "cover":
        asset_id = block.get("asset_id")
        title = block.get("title") or page.get("section_title") or ""
        subtitle = block.get("subtitle") or ""
        kicker = html.escape(str(block.get("kicker") or page.get("section_title") or section_id.upper()))
        cover_id = slugify(f"cover-{section_id}", used_ids)
        img_html = ""
        if asset_id and assets.has(asset_id):
            uri = assets.get_data_uri(asset_id)
            stats.figures_embedded += 1
            img_html = f'<div class="section-cover-art"><img src="{uri}" alt="{html.escape(strip_for_search(title), quote=True)}"></div>'
        return (
            f'<header class="section-cover" id="{cover_id}" data-section-id="{html.escape(section_id, quote=True)}">'
            f'<div class="section-cover-kicker">{kicker}</div>'
            f'<h1 class="section-cover-title">{render_rich_text(title, katex, stats, f"{ctx}.cover.title")}</h1>'
            + (f'<p class="section-cover-subtitle">{render_rich_text(subtitle, katex, stats, f"{ctx}.cover.subtitle")}</p>' if subtitle else "")
            + img_html
            + "</header>"
        )

    if btype in {"h1", "h2", "h3", "h4"}:
        text = str(block.get("text", ""))
        hid = slugify(f"{section_id}-{text}", used_ids)
        level = int(btype[1])
        if level <= 3:
            toc_items.append({"id": hid, "level": level, "section_id": section_id, "text": strip_for_search(text), "printed_page": printed_page, "pdf_page": pdf_page})
        return f'<{btype} id="{hid}" class="book-heading book-{btype}">{render_rich_text(text, katex, stats, f"{ctx}.{btype}")}</{btype}>'

    if btype == "p":
        raw_text = str(block.get("text", ""))
        if section_id in exam_sections:
            qm = re.match(r"^\s*(\d{1,3})\.\s+(.*)$", raw_text, re.DOTALL)
            if qm:
                return f'<p class="exam-question" data-qnum="{qm.group(1)}"><span class="exam-qnum">{qm.group(1)}.</span>{render_rich_text(qm.group(2), katex, stats, f"{ctx}.p")}</p>'
        elif section_id in answer_sections:
            am = re.match(r"^\s*(\d{1,3})\.(?:\s+(.*))?$", raw_text, re.DOTALL)
            if am:
                rest = (am.group(2) or "").strip()
                return f'<p class="answer-item-start" data-ansnum="{am.group(1)}"><span class="answer-qnum">{am.group(1)}.</span>{render_rich_text(rest, katex, stats, f"{ctx}.p") if rest else ""}</p>'
        return f"<p>{render_rich_text(raw_text, katex, stats, f'{ctx}.p')}</p>"

    if btype == "list":
        ordered = bool(block.get("ordered", False))
        tag = "ol" if ordered else "ul"
        items = block.get("items", [])
        mcq_count = sum(1 for x in items if re.match(r"^\s*[a-d]\)", str(x), re.IGNORECASE))
        is_mcq = not ordered and bool(items) and (mcq_count == len(items) or (len(items) >= 2 and mcq_count / len(items) >= 0.75))
        cls = "book-list mcq-options" if is_mcq else "book-list"
        rendered_items: list[str] = []
        for item in items:
            s = str(item)
            if is_mcq:
                om = re.match(r"^\s*([a-d]\))\s+(.*)$", s, re.IGNORECASE | re.DOTALL)
                if om:
                    rendered_items.append(f'<li><span class="mcq-opt-key">{html.escape(om.group(1))}</span> {render_rich_text(om.group(2), katex, stats, f"{ctx}.li")}</li>')
                    continue
            rendered_items.append(f"<li>{render_rich_text(s, katex, stats, f'{ctx}.li')}</li>")
        return f'<{tag} class="{cls}">{"".join(rendered_items)}</{tag}>'

    if btype == "equation":
        latex = strip_math_delimiters(block.get("latex") or block.get("text") or "")
        rendered = katex.get(latex, display_mode=True)
        stats.equations_display += 1
        lbl = block.get("label") or ""
        lbl_html = f'<span class="equation-num">{html.escape(str(lbl))}</span>' if lbl else ""
        return f'<div class="equation-block"><div class="eq-body">{rendered}</div>{lbl_html}</div>'

    if btype == "worked_example":
        title_html = render_rich_text(block.get("title") or "Worked Example", katex, stats, f"{ctx}.we.title")
        steps_html = "".join(f"<p>{render_rich_text(str(s), katex, stats, f'{ctx}.we.step')}</p>" for s in block.get("steps", []))
        return f'<aside class="callout-worked-example"><div class="callout-header">{title_html}</div>{steps_html}</aside>'

    if btype == "figure":
        return render_figure_block(block, assets, katex, stats, ctx, used_ids=used_ids)

    if btype == "figure_grid":
        figs = "".join(render_figure_block(f, assets, katex, stats, ctx, used_ids=used_ids) for f in block.get("figures", []))
        return f'<div class="q25-options-grid">{figs}</div>'

    if btype == "table":
        return render_table_block(block, katex, stats, ctx)

    if btype == "response_sheet":
        q_count = int(block.get("questions") or 30)
        title = html.escape(str(block.get("title") or f"Assessment Response Sheet ({q_count} Items)"))
        note = html.escape(str(block.get("note") or "Record your answers below. Responses persist locally in your browser and format cleanly for A4 printing."))
        key_attr = f" data-answer-key='{html.escape(json.dumps(block['answer_key']), quote=True)}'" if block.get("answer_key") else ""
        toc_items.append({"id": "final-response-sheet", "level": 2, "section_id": section_id, "text": title, "printed_page": printed_page, "pdf_page": pdf_page})
        return (
            f'<div class="book-callout callout-note"><div class="callout-header">{title}</div><p>{note}</p></div>'
            f'<section class="response-sheet" id="final-response-sheet" data-questions="{q_count}"{key_attr}></section>'
        )

    if btype in {"callout", "note"}:
        cls_map = {
            "note": "callout-note", "concept": "callout-concept", "important": "callout-important",
            "warning": "callout-warning", "caution": "callout-caution", "advantage": "callout-advantage",
            "disadvantage": "callout-disadvantage", "worked_example": "callout-worked-example",
        }
        cls = cls_map.get(block.get("variant", "note"), "callout-note")
        title_html = render_rich_text(block.get("title") or "Note", katex, stats, f"{ctx}.callout.title")
        body_html = render_rich_text(block.get("text", ""), katex, stats, f"{ctx}.callout.body")
        return f'<aside class="{cls}"><div class="callout-header">{title_html}</div><p>{body_html}</p></aside>'

    if btype == "advantages_disadvantages":
        adv_li = "".join(f"<li>{render_rich_text(str(x), katex, stats, f'{ctx}.adv')}</li>" for x in (block.get("advantages") or []))
        dis_li = "".join(f"<li>{render_rich_text(str(x), katex, stats, f'{ctx}.disadv')}</li>" for x in (block.get("disadvantages") or []))
        return (
            '<div class="pros-cons-grid">'
            f'<div class="callout-advantage"><div class="callout-header">Advantages</div><ul>{adv_li}</ul></div>'
            f'<div class="callout-disadvantage"><div class="callout-header">Disadvantages</div><ul>{dis_li}</ul></div>'
            "</div>"
        )

    fallback = block.get("text") or ""
    return f"<p>{render_rich_text(str(fallback), katex, stats, ctx)}</p>" if fallback else ""


def build_model_answer_index(pages: list[dict[str, Any]], answer_sections: set[str]) -> dict[int, list[dict[str, Any]]]:
    by_assess: dict[int, list[dict[str, Any]]] = {}
    current_sa: int | None = None
    for page in pages:
        if page.get("section_id") not in answer_sections:
            continue
        for block in page.get("blocks", []):
            btype = block.get("type", "")
            text = str(block.get("text") or block.get("title") or "").strip()
            m = re.search(r"(?:Self[- ]Assessment|Section|Quiz|Exercise)\s*(\d+)", text, re.IGNORECASE)
            if btype in {"h1", "h2", "h3"} and m:
                current_sa = int(m.group(1))
                by_assess.setdefault(current_sa, [])
                continue
            if current_sa is not None:
                by_assess.setdefault(current_sa, []).append(block)
    return by_assess


def render_inline_model_answer_drawer(
    sa_num: int,
    answer_blocks: list[dict[str, Any]],
    assets: AssetStore,
    katex: KatexBatchEngine,
    stats: BuildStats,
    used_ids: set[str],
    config: dict[str, Any],
) -> str:
    if not answer_blocks:
        return ""
    stats.model_answer_toggles += 1
    scratch_stats = BuildStats()
    dummy_page = {"pdf_page": 999, "printed_page": None, "section_id": "answers"}
    inner = "".join(render_block(blk, dummy_page, assets, katex, scratch_stats, used_ids, [], config) for blk in answer_blocks)
    return (
        f'<details class="model-answer" id="sa-{sa_num}-model-answer">'
        f"<summary>Show Model Answer &mdash; Assessment {sa_num}</summary>"
        f'<div class="model-answer-body">{inner}'
        f'<p><a href="#section-answers">Jump to full Model Answers section &rarr;</a></p></div>'
        "</details>"
    )


def build_toc_html(sections_meta: list[dict[str, Any]], toc_items: list[dict[str, Any]]) -> str:
    by_section: dict[str, list[dict[str, Any]]] = {}
    for item in toc_items:
        by_section.setdefault(item["section_id"], []).append(item)

    parts = ['<ul class="toc-root">']
    for sec in sections_meta:
        sid = sec["section_id"]
        parts.append('<li class="toc-section">')
        parts.append(
            f'<a href="#{sec["anchor"]}" class="toc-section-link" data-section-id="{html.escape(sid, quote=True)}">'
            f'<span>{html.escape(sec["title"])}</span>'
            + (f'<span class="toc-page-num">{html.escape(sec["page_range"])}</span>' if sec.get("page_range") else "")
            + "</a>"
        )
        children = by_section.get(sid, [])
        if children:
            parts.append('<ul class="toc-sublist">')
            for ch in children:
                pg = f"p. {ch['printed_page']}" if ch.get("printed_page") else f"PDF {ch['pdf_page']}"
                parts.append(f'<li class="toc-lvl-{ch["level"]}"><a href="#{ch["id"]}"><span>{html.escape(ch["text"])}</span><span class="toc-page-num">{html.escape(pg)}</span></a></li>')
            parts.append("</ul>")
        parts.append("</li>")
    parts.append("</ul>")
    return "".join(parts)


def _format_section_page_range(sec_pages: list[dict[str, Any]]) -> str:
    first_pr = sec_pages[0].get("printed_page")
    last_pr = sec_pages[-1].get("printed_page")
    if first_pr and last_pr:
        return f"pp. {first_pr}–{last_pr}" if first_pr != last_pr else f"p. {first_pr}"
    if not first_pr and last_pr:
        first_printed = next((pg.get("printed_page") for pg in sec_pages if pg.get("printed_page")), None)
        if first_printed:
            return f"pp. {first_printed}–{last_pr}" if first_printed != last_pr else f"p. {last_pr}"
        return f"p. {last_pr}"
    p0, p1 = sec_pages[0]["pdf_page"], sec_pages[-1]["pdf_page"]
    return f"PDF pp. {p0}–{p1}" if p0 != p1 else f"PDF p. {p0}"


def compile_book(
    pages_dir: Path,
    manifest_path: Path,
    assets_dir: Path,
    output_html: Path,
    template_path: Path = DEFAULT_TEMPLATE,
    render_katex_script: Path = DEFAULT_RENDER_KATEX,
    katex_dir: Path | None = None,
    title: str = "Technical Book",
    subtitle: str = "Offline Single-File Edition",
    storage_prefix: str = "book_reader_v1",
    config_path: Path | None = None,
    allow_no_katex: bool = False,
) -> BuildStats:
    if not template_path.exists():
        raise FileNotFoundError(f"Missing reader shell template: {template_path}")
    template_html = template_path.read_text(encoding="utf-8")
    config = json.loads(config_path.read_text(encoding="utf-8")) if config_path else {}

    title = str(config.get("title") or title)
    subtitle = str(config.get("subtitle") or subtitle)
    storage_prefix = re.sub(r"[^a-zA-Z0-9_]", "_", str(config.get("storage_prefix") or storage_prefix))

    assets = AssetStore(manifest_path, assets_dir, project_root=pages_dir.parent.parent)
    pages = load_pages(pages_dir)
    katex = KatexBatchEngine(render_katex_script, katex_dir=katex_dir, allow_no_katex=allow_no_katex)

    all_math = collect_all_math(pages)
    katex_css = katex.compile_css_and_formulas(all_math)

    stats = BuildStats(pages_compiled=len(pages))
    used_ids: set[str] = {"unified-steam-table", "interactive-study-log", "final-response-sheet"}
    toc_items: list[dict[str, Any]] = []
    sections_meta: list[dict[str, Any]] = []
    answer_sections = set(config.get("answer_sections", ["answers"]))
    suppress_markers = set(config.get("suppress_page_marker_sections", ["final"]))
    model_answer_index = build_model_answer_index(pages, answer_sections)

    grouped: list[tuple[str, str, list[dict[str, Any]]]] = []
    section_labels = config.get("section_labels", {})
    for page in pages:
        sid = str(page.get("section_id", "main"))
        stitle = str(page.get("section_title") or section_labels.get(sid) or sid)
        if not grouped or grouped[-1][0] != sid:
            grouped.append((sid, stitle, [page]))
        else:
            grouped[-1][2].append(page)

    stats.sections_compiled = len(grouped)
    content_parts: list[str] = []

    logo_id = config.get("logo_asset_id")
    if logo_id and assets.has(logo_id):
        logo_uri = assets.get_data_uri(logo_id)
        stats.figures_embedded += 1
        kicker = html.escape(str(config.get("brand_kicker") or f"{title} · {subtitle}"))
        content_parts.append(
            f'<div class="book-brand-bar"><img src="{logo_uri}" alt="{html.escape(title, quote=True)}" class="spirax-logo">'
            f'<div class="section-cover-kicker">{kicker}</div></div>'
        )

    sa_attached: set[int] = set()
    for sid, stitle, sec_pages in grouped:
        sec_anchor = slugify(f"section-{sid}", used_ids)
        sections_meta.append({"section_id": sid, "anchor": sec_anchor, "title": stitle, "page_range": _format_section_page_range(sec_pages)})
        content_parts.append(f'<section class="book-section" id="{sec_anchor}" data-section-id="{html.escape(sid, quote=True)}" data-toc-label="{html.escape(stitle, quote=True)}">')

        idx = 0
        while idx < len(sec_pages):
            cur_blocks = sec_pages[idx].get("blocks") or []
            if len(cur_blocks) == 1 and cur_blocks[0].get("type") == "table" and cur_blocks[0].get("table_kind") == "steam_table":
                steam_run: list[dict[str, Any]] = []
                while idx < len(sec_pages):
                    b = sec_pages[idx].get("blocks") or []
                    if len(b) == 1 and b[0].get("type") == "table" and b[0].get("table_kind") == "steam_table":
                        steam_run.append(sec_pages[idx])
                        idx += 1
                    else:
                        break
                content_parts.append(render_unified_steam_table(steam_run, katex, stats))
                continue

            page = sec_pages[idx]
            idx += 1
            pdf_p = int(page["pdf_page"])
            pr_p = page.get("printed_page")
            marker_lbl = f"p. {pr_p}" if pr_p else f"PDF {pdf_p}"
            has_resp = any(blk.get("type") == "response_sheet" for blk in (page.get("blocks") or []))
            page_cls = "book-page response-sheet-page" if has_resp else "book-page"

            page_open = f'<div class="{page_cls}" id="pdf-p{pdf_p:03d}" data-pdf-page="{pdf_p}" data-printed-page="{html.escape(str(pr_p or ""), quote=True)}">'
            if sid not in suppress_markers and not has_resp:
                page_open += f'<div class="page-marker" aria-label="Original page {html.escape(marker_lbl)}">{html.escape(marker_lbl)}</div>'
            content_parts.append(page_open)

            detected_sa: int | None = None
            for blk in page.get("blocks") or []:
                content_parts.append(render_block(blk, page, assets, katex, stats, used_ids, toc_items, config))
                if sid == "assess" and blk.get("type") in {"h1", "h2", "h3"}:
                    m = re.search(r"(?:Self[- ]Assessment|Section|Quiz|Exercise)\s*(\d+)", str(blk.get("text", "")), re.IGNORECASE)
                    if m:
                        detected_sa = int(m.group(1))

            if sid == "assess" and detected_sa in model_answer_index and detected_sa not in sa_attached:
                content_parts.append(render_inline_model_answer_drawer(detected_sa, model_answer_index[detected_sa], assets, katex, stats, used_ids, config))
                sa_attached.add(detected_sa)

            content_parts.append("</div>")
        content_parts.append("</section>")

    stats.unique_assets_embedded = len(assets._uri_cache)
    stats.toc_entries = len(toc_items)

    sde = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    ts_part = f" &middot; Compiled {datetime.fromtimestamp(int(sde), tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}" if sde else ""
    build_meta = (
        f"{html.escape(title)} &middot; {html.escape(subtitle)} &middot; "
        f"{stats.pages_compiled} Pages &middot; {stats.unique_assets_embedded} Embedded Figures &middot; "
        f"{stats.equations_inline + stats.equations_display} Pre-Rendered KaTeX Equations{ts_part}"
    )

    replacements = {
        "{{BOOK_TITLE}}": html.escape(title, quote=True),
        "{{BOOK_SUBTITLE}}": html.escape(subtitle, quote=True),
        "{{STORAGE_PREFIX}}": storage_prefix,
        "{{KATEX_CSS}}": katex_css,
        "{{TOC_HTML}}": build_toc_html(sections_meta, toc_items),
        "{{BOOK_CONTENT_HTML}}": "\n".join(content_parts),
        "{{BUILD_META}}": build_meta,
    }
    for ph in replacements:
        if ph not in template_html:
            raise RuntimeError(f"Missing expected template placeholder: {ph}")
    final_html = re.compile("|".join(re.escape(ph) for ph in replacements)).sub(lambda m: replacements[m.group(0)], template_html)

    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(final_html, encoding="utf-8")
    size_mb = output_html.stat().st_size / (1024 * 1024)
    print(
        f"[compile_book_html] SUCCESS -> {output_html} ({size_mb:.2f} MB) | "
        f"pages={stats.pages_compiled}, sections={stats.sections_compiled}, "
        f"unique_assets={stats.unique_assets_embedded}, eq_inline={stats.equations_inline}, "
        f"eq_display={stats.equations_display}, tables={stats.tables_rendered}"
    )
    return stats


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compile structured page JSONs and assets into an offline single-file HTML book.")
    parser.add_argument("--pages-dir", type=Path, default=Path("data/book_pages"), help="Directory containing pNNN.json files")
    parser.add_argument("--manifest", type=Path, default=Path("data/book_assets_manifest.json"), help="Assets manifest JSON")
    parser.add_argument("--assets-dir", type=Path, default=Path("book_assets"), help="Directory containing figure/cover image files")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE, help="HTML reader shell template path")
    parser.add_argument("--render-katex-script", type=Path, default=DEFAULT_RENDER_KATEX, help="Path to render_katex.mjs")
    parser.add_argument("--katex-dir", type=Path, default=None, help="Path to node_modules/katex (or ./assets/katex)")
    parser.add_argument("--config", type=Path, default=None, help="Optional book_config.json overrides")
    parser.add_argument("--title", type=str, default="Technical Book", help="Book title")
    parser.add_argument("--subtitle", type=str, default="Offline Single-File Edition", help="Book subtitle")
    parser.add_argument("--storage-prefix", type=str, default="book_reader_v1", help="localStorage key prefix")
    parser.add_argument("--output", type=Path, default=Path("output/Book.html"), help="Output HTML file path")
    parser.add_argument("--allow-no-katex", action="store_true", help="Allow compilation without KaTeX when a book contains zero math")
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = parse_args()
        compile_book(
            pages_dir=args.pages_dir,
            manifest_path=args.manifest,
            assets_dir=args.assets_dir,
            output_html=args.output,
            template_path=args.template,
            render_katex_script=args.render_katex_script,
            katex_dir=args.katex_dir,
            title=args.title,
            subtitle=args.subtitle,
            storage_prefix=args.storage_prefix,
            config_path=args.config,
            allow_no_katex=args.allow_no_katex,
        )
    except Exception as exc:
        print(f"[compile_book_html] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
