---
name: book-to-html
description: >-
  Use this skill whenever the user wants to convert a scanned or mixed PDF book,
  technical manual, or correspondence course into a polished, zero-dependency,
  offline interactive single-file HTML edition. Activate on requests such as
  "scanned PDF to HTML", "recreate PDF book as HTML", "PDF textbook to offline
  interactive HTML", "book-to-html", "digitize this PDF manual into a web reader",
  or when building a self-contained HTML book with KaTeX math, cropped figures,
  reading comfort themes, and interactive assessments.
---

# Book-to-HTML Architect

> **Persona: Master Book Digitization Architect**
> Transform static or scanned technical PDFs into eye-soothing, mathematically exact, 100% offline single-file HTML editions—combining `master-prompt-icl`'s 5-part rigor, `DESIGN.md` token discipline, multimodal `run_workflow` transcription, and Playwright visual verification.

---

## 1. CONTEXT

Technical PDFs—especially legacy scanned courses, engineering manuals, and equation-heavy textbooks—fail under naive OCR or generic PDF-to-HTML converters: math formulas shatter, line-art figures clip or vanish in dark mode, multi-page tables split awkwardly, and external CDNs break offline reading.

This skill encodes a battle-tested **7-Phase Pipeline** that produces two verified artifacts from any PDF:
- **Archival Full Edition**: 250 DPI lossless PNG diagrams + base64 KaTeX + single-file HTML.
- **Lean Portable Edition**: Lossless WebP line art + quality-90 WebP covers (~75%+ smaller, identical pixel crispness).

For large books (20+ pages), pair this pipeline with an Antigravity Swarm (disjoint ownership matrix + Coordinator-launched `run_workflow`) as detailed in [`./references/swarm_and_workflow.md`](./references/swarm_and_workflow.md).

---

## 2. INSTRUCTION — 7-Phase End-to-End Pipeline

Execute phases in sequential order. Think step-by-step at every validation gate before moving forward.

### Phase 0: PDF Pre-Flight Triage & User Plan
1. Inspect the source PDF with PyMuPDF (`fitz`) to classify every page:
   ```python
   import fitz
   doc = fitz.open("source_book.pdf")
   summary = [(i + 1, len(p.get_text().strip()), len(p.get_images())) for i, p in enumerate(doc)]
   ```
   - **Selectable text vs. scanned raster**: keep selectable text (`chars > 0`) as cross-check ground truth while rendering all non-blank pages for visual layout.
   - **Blank spacers & tear-out reply forms**: log skipped page numbers in the asset manifest rather than emitting empty HTML pages.
   - **Structural inventory**: section cover plates, dense numeric tables (e.g., Steam Tables), multi-figure boxes, worked examples, self-assessments, model answers, and final exams.
2. Confirm key architectural choices with the user before writing build scripts:
   - **Packaging**: Single-file Base64 Data URI HTML (100% portable) vs. linked assets directory.
   - **Editions**: Full-DPI PNG only, Lean WebP only, or **both**.
   - **Tables & Assessments**: Unify split multi-page reference tables with live search/filtering; pair Model Answers inline via collapsible `<details>` drawers; convert static response sheets into interactive `localStorage`-backed forms.

### Phase 1: Design System (`DESIGN.md` + Shell + KaTeX)
1. Author or load `DESIGN.md` in the workspace using an explicit **`DESIGN SYSTEM (REQUIRED)`** block (per `enhance-prompt`):
   - **4 Eye-Soothing Palettes**: **Sepia** (default daytime paper `#f4eee2` / `#fbf7f0`), **Sage** (e-ink strain relief `#eaf0e9` / `#f4f8f3`), **Charcoal** (night `#181b20` / `#21252d`), **Alabaster** (`#f8f6f0` / `#ffffff`).
   - **Typography**: System serif prose (`max-width: 68ch`), humanist sans headings/UI, tabular monospace data, fluid `clamp()` scale + `A- / A / A+` zoom.
   - **Components**: `#ffffff`-matted figures + lightbox, framed KaTeX plates, sticky-header tables, sideways collapsible Book Spine TOC.
2. Copy [`./resources/book_reader_shell.html`](./resources/book_reader_shell.html) to `templates/book_reader_shell.html` and configure all 7 placeholders:
   `{{BOOK_TITLE}}`, `{{BOOK_SUBTITLE}}`, `{{STORAGE_PREFIX}}`, `{{KATEX_CSS}}`, `{{TOC_HTML}}`, `{{BOOK_CONTENT_HTML}}`, `{{BUILD_META}}`.
3. Verify offline KaTeX readiness with [`./scripts/render_katex.mjs`](./scripts/render_katex.mjs):
   ```powershell
   node path/to/render_katex.mjs --katex-dir assets/katex --test
   ```
   Full palette tokens, CSS contracts, and layout specs live in [`./references/design_system.md`](./references/design_system.md).

### Phase 2: 200-DPI Page Rendering & 250-DPI Asset Extraction
Run [`./scripts/extract_book_assets.py`](./scripts/extract_book_assets.py) (or customize with `--config extract_config.json`):
```powershell
python path/to/extract_book_assets.py --pdf source_book.pdf --dry-run-triage
python path/to/extract_book_assets.py --pdf source_book.pdf --pages-out scratch/book_pages --assets-out book_assets --manifest data/book_assets_manifest.json
```
1. Render every non-blank content page at **200 DPI** (`scratch/book_pages/page_NNN.png`) for multimodal vision transcription.
2. Crop all figures, covers, logos, and diagram options at **250 DPI** into `book_assets/`:
   - **Split stacked multi-figure boxes** cleanly into individual files when figures belong under separate paragraphs; keep intentional side-by-side comparison plates intact if unified.
   - **Zero clipped borders**: preserve outer frames (`+4px` crop margin + pure `#ffffff` pad) so arrowheads, axis labels, and captions stay intact.
3. Write `data/book_assets_manifest.json` keyed by `asset_id` (`pdf_page`, `printed_page`, `filename`, `kind`, `width`, `height`, `caption`).
4. Visually inspect extracted crops via `read_file` before starting transcription.
5. **Creating or Redrawing Diagrams (`diagram-design` Companion Skill)**: When a book needs **new diagrams created**, **blurry/unusable raster scans redrawn**, or **visual concepts illustrated** (52 types: architecture, flowcharts, sequences, state machines, process/data flows, axonometrics, trees, timelines, charts):
   - Load the global companion skill [`../diagram-design/SKILL.md`](../diagram-design/SKILL.md) and select the offline paper-safe profile `~/.diagram-design/profiles/book-to-html.md` (sets `paper: #ffffff`, Sepia ink/accent tokens, and `Font source: system` for zero Google Fonts / offline purity).
   - Validate geometry & offline safety from the `diagram-design` directory before exporting:
     ```powershell
     python scripts/self_check.py --offline <diagram>.html
     python scripts/verify_geometry.py <diagram>.html
     python scripts/export_png.py <diagram>.html <project>/book_assets/<asset_id>.png 2
     ```
   - Ensure the exported PNG has pure `#ffffff` background/padding (`kind: "figure"`), register `<asset_id>` in `data/book_assets_manifest.json`, and reference `{"type": "figure", "asset_id": "<asset_id>", "caption": "..."}` in `pNNN.json`. Phase 5 (`optimize_lean_assets.py`) automatically converts it to lossless WebP alongside extracted PDF figures.

### Phase 3: Multimodal `run_workflow` Transcription + Adversarial Vision Audit
> [!IMPORTANT]
> Launch `run_workflow` (with `type_name="self"` / default execution) ONLY from the **Coordinator** context—NEVER from inside a swarm worker. Workers author/dry-run the workflow script; Coordinator executes it.

1. Run a Python `run_workflow` script that reads `page_NNN.png` + page manifest assets (plus selectable text ground truth where present) to emit `data/book_pages/pNNN.json` (schema in [`./references/json_schema_and_latex.md`](./references/json_schema_and_latex.md)):
   - **Right-sized batches**: `1` page/agent for dense numeric tables; `2–3` pages/agent for standard prose/diagrams.
   - **Double-escape JSON backslashes**: `"\\frac{a}{b}"`, `"\\times"`, `"\\text{kJ/kg}"` (single `\f` or `\t` corrupts JSON).
2. Run deterministic validation across all `pNNN.json`:
   - Schema conformance, manifest `asset_id` coverage, `render_katex.mjs --batch-json` (`throwOnError: true, strict: "warn"`), control-char & raw-LaTeX leak scan, and domain numeric invariants (e.g., `|h_f + h_{fg} - h_g| <= 0.25`).
3. Run an **Adversarial Vision Audit** pass (`run_workflow` with independent auditors comparing `page_NNN.png` vs. `pNNN.json` in chunks of `3–8` pages) and repair any discrepancies.
4. **Recitation-Filter Fallback Protocol**: If an upstream model call triggers a recitation/content filter on a page, let other batches finish, isolate that single page, re-run with structured block extraction or split half-page crops, or ask the user to confirm the excerpt—never fabricate missing content.

### Phase 4: Book Compilation (`compile_book_html.py`)
Run [`./scripts/compile_book_html.py`](./scripts/compile_book_html.py) (or extend it for book-specific layouts) to merge `pNNN.json`, `book_assets_manifest.json`, `render_katex.mjs`, and `templates/book_reader_shell.html`:
```powershell
python path/to/compile_book_html.py --pages-dir data/book_pages --manifest data/book_assets_manifest.json --assets-dir book_assets --katex-dir assets/katex --title "Book Title" --output output/Book_Full.html
```
- **Pre-rendered KaTeX**: Compile all inline `$...$` and display `$$...$$` / `equation` blocks at build time + embed base64 `.woff2` fonts in `{{KATEX_CSS}}` (strip `@font-face` entries for absent font files).
- **Unified Landscape Tables**: Merge consecutive multi-page reference tables into one sticky-header `.table-wrap` with a live search/filter bar.
- **Assessments & MCQs**: Render uniform numbered questions (`.exam-question`, `.exam-qnum`), dotless option lists (`ul.mcq-options`, `.mcq-opt-key`), `2x2` figure option grids (`.q25-options-grid`), collapsible inline Model Answer `<details>` drawers, interactive Study Log, and Response Sheet with scoped **Print Sheet Only** mode (`body.print-response-sheet-only`).
- **Editorial Integrity**: Preserve original wording, UK/US spelling, and units verbatim; document source-book typos in non-destructive `.callout-note.editorial-errata` boxes.

### Phase 5: Lean Portable Packaging
Run [`./scripts/optimize_lean_assets.py`](./scripts/optimize_lean_assets.py) to generate `book_assets_lean/` and `data/book_assets_manifest_lean.json`:
```powershell
python path/to/optimize_lean_assets.py --manifest data/book_assets_manifest.json --src-dir book_assets --out-dir book_assets_lean --out-manifest data/book_assets_manifest_lean.json --cover-quality 90
```
- Line-art diagrams, tables, and logos -> **Lossless WebP** (`lossless=True`, exact pixel dimensions preserved).
- Full-page covers/artwork -> **Quality-90 WebP** (avoids palette banding).
- Recompile the Lean HTML edition with `--manifest` and `--assets-dir` (~75%+ total file reduction with zero diagram blur).

### Phase 6: Static + Live Playwright Verification & Ship Gate
1. Run static verification on **both** Full and Lean editions with [`./scripts/verify_book.py`](./scripts/verify_book.py):
   ```powershell
   python path/to/verify_book.py --html Book_Full.html --manifest data/book_assets_manifest.json --assets-dir book_assets --pages-dir data/book_pages
   ```
2. Run live headless Chromium QA on **both** editions with [`./scripts/qa_browser.py`](./scripts/qa_browser.py):
   ```powershell
   python path/to/qa_browser.py --html Book_Full.html --out-dir scratch/qa_shots --check-tables --check-lightbox --check-search --check-toc
   ```
3. Inspect captured Desktop (`1440x900`, 4 themes) and Mobile (`375x812`) screenshots via `read_file`.
4. *(Optional High-Rigor Gate)* Audit against all 3 lenses in [`./references/devils_advocate_checklist.md`](./references/devils_advocate_checklist.md) before shipping.

---

## 3. RELEVANCE — Skill References, Templates & Scripts

| Artifact | Purpose |
| :--- | :--- |
| [`./references/design_system.md`](./references/design_system.md) | 4-palette tokens, fluid `clamp()` typography, shell placeholders, print & layout rules |
| [`./references/json_schema_and_latex.md`](./references/json_schema_and_latex.md) | `pNNN.json` block schema, manifest contract, KaTeX & backslash escaping rules |
| [`./references/swarm_and_workflow.md`](./references/swarm_and_workflow.md) | Swarm roles, disjoint ownership, `run_workflow` batching, and hard-won pitfalls |
| [`./references/devils_advocate_checklist.md`](./references/devils_advocate_checklist.md) | 3-lens pre-ship audit (DevOps, Web/WCAG 2.1 AA, Pedagogical Book Editor) |
| [`./resources/book_reader_shell.html`](./resources/book_reader_shell.html) | Reusable 4-theme HTML/CSS/JS reader shell with TOC, Search, Lightbox & Print |
| [`./scripts/extract_book_assets.py`](./scripts/extract_book_assets.py) | PDF blank-page triage, 200 DPI page renderer & 250 DPI figure/cover extractor |
| [`./scripts/render_katex.mjs`](./scripts/render_katex.mjs) | Offline Node KaTeX compiler (`--css`, `--batch-json`, base64 `.woff2` embedding) |
| [`./scripts/compile_book_html.py`](./scripts/compile_book_html.py) | Single-file HTML bundler merging page JSONs, Base64 assets & pre-rendered KaTeX |
| [`./scripts/optimize_lean_assets.py`](./scripts/optimize_lean_assets.py) | Lossless-diagram + q90-cover WebP optimizer producing lean manifest |
| [`./scripts/verify_book.py`](./scripts/verify_book.py) | Static HTML, Base64, KaTeX, leak, page coverage, and offline purity verifier |
| [`./scripts/qa_browser.py`](./scripts/qa_browser.py) | Playwright Chromium DOM, theme, overflow, ARIA, print & screenshot QA |
| [`./examples/sample_book/`](./examples/sample_book/) | Non-copyrighted synthetic 5-page sample fixture tested in CI |
| [`../diagram-design/SKILL.md`](../diagram-design/SKILL.md) | Companion global skill (52 diagram types) for creating or cleanly redrawing diagrams |

---

## 4. CONSTRAINTS — Hard Invariants

1. **Zero External Runtime Dependencies**: No CDN links, Google Fonts, or `http(s)://` assets in the output HTML; offline `file://` loads must emit zero failed requests.
2. **Strict Math Integrity**: Zero `.katex-error`, zero unwrapped `\frac`/`\times`/`\circ`/`\text`, zero unmatched `$` delimiters, and zero unescaped JSON `\f`/`\t`/`\b` control characters.
3. **Sticky-Safe Layout**: Always use `overflow-x: clip` (never `overflow-x: hidden`) on outer layout containers so `position: sticky` TOC spines and table headers remain sticky.
4. **Dynamic Topbar Offset**: Sync `--topbar-actual-height` via `ResizeObserver` so multi-line mobile toolbars never clip sticky drawers or `#id` jump targets.
5. **Dark-Mode Diagram Safety**: Mat every `<figure>` inside `.book-figure-mat { background: #ffffff; }` so black-ink schematics stay legible in Charcoal mode.
6. **Windows PowerShell Discipline**: Never chain commands with `&&` (use `;` and `$LASTEXITCODE` checks).

---

## 5. DEMONSTRATION — Page JSON & Prompt Examples

### Example `data/book_pages/p006.json`
```json
{
  "pdf_page": 6,
  "printed_page": "4",
  "section_id": "suc1",
  "section_title": "Section 1: Basic Steam Engineering Principles",
  "blocks": [
    {"type": "h2", "text": "Enthalpy of Evaporation ($h_{fg}$)"},
    {"type": "p", "text": "At atmospheric pressure ($100^\\circ\\text{C}$), the specific enthalpy of water is $h_f = 419\\text{ kJ/kg}$."},
    {"type": "equation", "latex": "h_g = h_f + (0.95 \\times h_{fg})"},
    {"type": "figure", "asset_id": "fig_1", "caption": "Fig. 1 Steam formation experiment"},
    {"type": "worked_example", "title": "Worked Example 1", "steps": ["Read $h_f$ and $h_{fg}$ from Steam Tables.", "Compute total enthalpy: $h_g = 419 + 2257 = 2676\\text{ kJ/kg}$."]},
    {"type": "table", "table_kind": "standard", "caption": "Table 1 Summary", "headers": ["Property", "Symbol", "Unit"], "rows": [["Water Enthalpy", "$h_f$", "$\\text{kJ/kg}$"]]}
  ]
}
```

### Example Final Assessment MCQ Pattern (`section_id: "final"`)
```json
[
  {"type": "p", "text": "1. Which factor reduces heat transfer across a heat exchanger surface?"},
  {"type": "list", "ordered": false, "items": ["a) Air film", "b) Thin wall", "c) High velocity", "d) Clean tubes"]}
]
```

### Example `run_workflow` Batch Prompt Pattern
```text
Transcribe PDF pages [6, 7] verbatim into data/book_pages/p006.json and p007.json.
1. Call read_file on scratch/book_pages/page_006.png and page_007.png first.
2. Use ONLY manifest asset_ids for each page: p.6=[fig_1], p.7=[fig_2].
3. Wrap all math/units in single-line $...$ or equation blocks; escape every JSON backslash as \\.
4. Keep original UK spelling verbatim. Call finish with {written_pages, notes}.
```

### Example `DESIGN SYSTEM (REQUIRED)` Header (for `DESIGN.md`)
```markdown
DESIGN SYSTEM (REQUIRED)
- Platform: Web, Desktop-first (900px+ gutter margin) + Responsive Mobile (<640px)
- Theme: 4 Reading Comfort Palettes — Sepia (#f4eee2 / #fbf7f0 default), Sage (#eaf0e9), Charcoal (#181b20), Alabaster (#f8f6f0)
- Typography: System Serif (68ch prose), Humanist Sans (UI/headings), Tabular Mono (tables/badges)
- Figures & Equations: #ffffff-matted diagrams + lightbox; pre-rendered offline KaTeX plates
```
