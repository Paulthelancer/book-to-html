# Page JSON Schema, Asset Manifest & KaTeX Rules

This document defines the exact intermediate data contracts between PDF transcription/extraction workers, asset optimization, and the HTML compiler/verifier.

---

## 1. Per-Page JSON Schema (`data/book_pages/pNNN.json`)

Every rendered PDF page (excluding intentionally skipped blank/spacer pages) is stored as a UTF-8 JSON file named `pNNN.json` (zero-padded 3+ digits, e.g., `p001.json`, `p015.json`, `p103.json`).

### Top-Level Page Object
```json
{
  "pdf_page": 15,
  "printed_page": "13",
  "section_id": "suc1",
  "section_title": "Section 1: Basic Steam Engineering Principles",
  "blocks": [ ... ]
}
```

| Field | Type | Required | Rules |
| :--- | :--- | :--- | :--- |
| `pdf_page` | `integer` | Yes | 1-based PDF page index matching `pNNN.json` filename. |
| `printed_page` | `string \| null` | Yes | Exact printed page number shown in the page corner/footer (e.g., `"13"`, `"iv"`), or `null` if unnumbered (covers, front matter, response forms). |
| `section_id` | `string` | Yes | Short slug identifier for the book section (e.g., `"guide"`, `"ch01"`, `"suc1"`, `"assess"`, `"answers"`, `"final"`). Must be **contiguous** across PDF pages. |
| `section_title` | `string` | Yes | Human-readable section title shown in the TOC spine and topbar indicator. |
| `blocks` | `array<object>` | Yes | Ordered list of content blocks on the page matching top-to-bottom reading order. |

---

## 2. Supported `blocks` Types

### `cover` — Section / Chapter Cover Plate
```json
{
  "type": "cover",
  "asset_id": "cover_sec1",
  "title": "Section 1: Basic Steam Engineering Principles",
  "subtitle": "Course Module 1"
}
```
- `asset_id` is optional; if omitted or absent from the manifest, renders the typographic cover card without an image plate.

### `h1`, `h2`, `h3`, `h4` — Headings
```json
{ "type": "h2", "text": "1.2 Sensible Heat and Latent Heat" }
```
- `h1`–`h3` are automatically indexed into the sidebar Table of Contents (`toc_items`); `h4` renders inline without cluttering the TOC.

### `p` — Paragraph
```json
{ "type": "p", "text": "The enthalpy of saturated water at $100^\\circ\\text{C}$ is $h_f = 419.04\\text{ kJ/kg}$." }
```
- **Assessment / Exam Auto-Detection**: Inside assessment sections (`section_id` in `{"final", "assess"}`), paragraphs matching `^\s*(\d{1,2})\.\s+(.*)$` (numbered `1`–`30` or configured exam range) render as `<p class="exam-question" data-qnum="N"><span class="exam-qnum">N.</span>...</p>`.
- **Model Answer Auto-Detection**: Inside `section_id == "answers"`, paragraphs matching `^\s*(\d{1,2})\.(?:\s+(.*))?$` render as `<p class="answer-item-start" data-ansnum="N"><span class="answer-qnum">N.</span>...</p>`.

### `list` — Ordered or Unordered List (and Dotless MCQ Options)
```json
{
  "type": "list",
  "ordered": false,
  "items": [
    "a) $100^\\circ\\text{C}$",
    "b) $120.4^\\circ\\text{C}$",
    "c) $151.8^\\circ\\text{C}$",
    "d) $184.1^\\circ\\text{C}$"
  ]
}
```
- When `ordered` is `false` and >= 75% of items (or all items) begin with `a)`–`d)` (case-insensitive), the compiler applies `ul.mcq-options` (no bullet dot) and wraps the option key in `<span class="mcq-opt-key">a)</span>`.

### `equation` — Standalone Display Equation
```json
{
  "type": "equation",
  "latex": "h_g = h_f + (x \\times h_{fg})",
  "label": "(1.4)"
}
```
- `latex` MUST contain raw LaTeX **WITHOUT** outer `$$...$$` delimiters (compiler strips outer `$`/`$$` defensively if accidentally supplied, but workers should emit clean raw LaTeX).
- `label` is optional; when present, renders right-aligned `.equation-num`.

### `worked_example` — Stepped Engineering Calculation Card
```json
{
  "type": "worked_example",
  "title": "Worked Example 1: Flash Steam Calculation",
  "steps": [
    "Condensate at $7\\text{ bar g}$ ($h_f = 721.4\\text{ kJ/kg}$) discharges to atmospheric pressure ($0\\text{ bar g}$, $h_f = 419.0\\text{ kJ/kg}$, $h_{fg} = 2257.0\\text{ kJ/kg}$).",
    "$$\\text{Flash \\%} = \\frac{721.4 - 419.0}{2257.0} \\times 100 = 13.4\\%$$"
  ]
}
```
- Renders `<aside class="callout-worked-example">` with `.callout-header` and one `<p>` per item in `steps`.

### `figure` — Embedded Diagram / Plate
```json
{
  "type": "figure",
  "asset_id": "fig_12",
  "caption": "Fig. 12 Thermostatic bellows steam trap cross-section."
}
```
- `asset_id` MUST exist in the `assets` dictionary of the manifest.
- `caption` is optional; if omitted, falls back to the manifest asset's `caption`. Leading `Fig. N` / `Figure N` labels are styled with `.fig-label`.

### `table` — Structured Data Table
```json
{
  "type": "table",
  "caption": "Table 2.1 Trap Selection Summary",
  "headers": ["Application", "Pressure ($\\text{bar g}$)", "Recommended Trap"],
  "rows": [
    ["Mains drainage", "0.5 - 17.0", "Thermodynamic / Inverted Bucket"]
  ],
  "table_kind": "standard"
}
```
- **`table_kind` values**:
  - `"standard"` — General data/reference table.
  - `"steam_table"` — Numeric thermodynamic/reference table; right-aligned tabular monospace (`table.steam-table`), expanded into paper gutters on desktop (`>= 900px`). Contiguous pure `steam_table` pages may be merged into `#unified-steam-table` with `.steam-filter-bar`.
  - `"discharge_table"` — Wide prose/numeric engineering matrix (`table.discharge-table`); expands into gutters on desktop while wrapping prose cleanly.
  - `"toc"` — Printed table of contents block (`table.toc-table`).
- **Strict Shape Rule**: `headers` MUST be a flat 1D array of strings, and EVERY row in `rows` MUST have the exact same number of columns as `headers`.

### `callout` / `note` — Pedagogical Callout Box
```json
{
  "type": "callout",
  "variant": "warning",
  "title": "Waterhammer Hazard",
  "text": "Always install a strainer upstream and ensure condensate lines drain with gravity fall."
}
```
- Supported `variant` values: `"note"` (default), `"concept"`, `"important"`, `"warning"`, `"caution"`, `"advantage"`, `"disadvantage"`, `"worked_example"`.

### `advantages_disadvantages` — Side-by-Side Comparison Grid
```json
{
  "type": "advantages_disadvantages",
  "advantages": ["Simple rugged construction", "Resists waterhammer"],
  "disadvantages": ["Requires minimum differential pressure"]
}
```
- Renders `.pros-cons-grid` containing `.callout-advantage` and `.callout-disadvantage` cards.

### Inline Rich-Text Formatting (All Prose, Caption, Cell, and Step Strings)
Outside `$...$` / `$$...$$` math spans, strings support lightweight inline markdown:
- `**bold**` -> `<strong>bold</strong>`
- `*italic*` -> `<em>italic</em>`
- `` `code` `` -> `<code>code</code>` (protected before bold/italic matching)
- `\n` -> `<br>`
- Raw HTML characters (`<`, `>`, `&`) are safely escaped (`html.escape(..., quote=False)`).

---

## 3. Asset Manifest Schema (`data/book_assets_manifest.json`)

The manifest indexes rendered PDF pages (for transcription/audit), intentionally skipped pages, and cropped image assets keyed by `asset_id`.

```json
{
  "source_pdf": "Technical_Book.pdf",
  "total_pdf_pages": 104,
  "page_render_dpi": 200,
  "asset_dpi": 250,
  "rendered_page_count": 93,
  "skipped_page_count": 11,
  "asset_count": 98,
  "rendered_pages": [
    {
      "pdf_page": 1,
      "filename": "page_001.png",
      "path": "scratch/book_pages/page_001.png",
      "width": 1654,
      "height": 2338,
      "dpi": 200
    }
  ],
  "skipped_pages": [
    { "pdf_page": 20, "reason": "blank_spacer" }
  ],
  "assets": {
    "cover_sec1": {
      "asset_id": "cover_sec1",
      "filename": "cover_sec1.png",
      "path": "book_assets/cover_sec1.png",
      "kind": "cover",
      "section_id": "suc1",
      "source_pdf_page": 3,
      "printed_page": null,
      "figure_numbers": [],
      "width": 2035,
      "height": 2698,
      "dpi": 250,
      "caption": "Section 1 Cover"
    },
    "fig_1": {
      "asset_id": "fig_1",
      "filename": "fig_1.png",
      "path": "book_assets/fig_1.png",
      "kind": "figure",
      "section_id": "suc1",
      "source_pdf_page": 5,
      "printed_page": "3",
      "figure_numbers": [1],
      "width": 1120,
      "height": 640,
      "dpi": 250,
      "caption": "Fig. 1 Temperature vs. enthalpy diagram"
    }
  }
}
```

### Asset Field Notes
- **`assets` keying**: Must be a JSON object keyed by `asset_id` (matching `"asset_id"` inside each entry).
- **`filename` vs `path`**: Compilers and optimizers resolve `filename` relative to `--assets-dir` (e.g., `book_assets/` or `book_assets_lean/`) first, falling back to `path` relative to project root. Keeping `filename` as the basename (e.g., `fig_1.webp`) enables switching between full-resolution PNG and lean WebP asset directories seamlessly.
- **`kind`**: `"logo"` | `"cover"` | `"figure"` | `"table"` | `"artwork"`. Used by `optimize_lean_assets.py` to choose lossless WebP for crisp line-art figures/tables vs. quality-90 WebP for full-page cover artwork.

---

## 4. KaTeX & LaTeX Formatting Rules

All formulas are compiled at build time via `render_katex.mjs` using `{ throwOnError: true, strict: "warn" }`. Zero client-side math parsing occurs at runtime.

### Delimiter Rules
1. **Inline Math (`$...$`)**: Must stay on a **SINGLE LINE** (never embed `\n` inside `$...$`).
   - Regex used by compiler/verifier: `(?<!\\)\$([^$\n]+?)(?<!\\)\$`
   - Examples: `$h_f$`, `$h_{fg}$`, `$V_g$`, `$100^\circ\text{C}$`, `$\text{kJ/kg}$`, `$\text{m}^3/\text{kg}$`, `$\text{bar g}$`.
2. **Display Math (`$$...$$`)**: Used inside prose or `worked_example` steps; rendered inside `<div class="equation-block"><div class="eq-body">...</div></div>`.
   - Regex: `(?<!\\)\$\$(.+?)(?<!\\)\$\$` (`re.DOTALL`).
3. **Standalone `equation` Blocks**: Store raw LaTeX in `"latex"` **without** outer `$$...$$`.

### JSON Backslash Escaping (Critical Pitfall)
Inside JSON string literals, every LaTeX backslash MUST be doubled (`\\`):
- Correct: `"$100^\\circ\\text{C}$"`, `"\\frac{a}{b}"`, `"\\times"`, `"\\text{kJ/kg}"`
- **Broken**: `"\frac{a}{b}"` or `"\times"` — JSON silently parses `\f` as ASCII form-feed (`0x0c`) and `\t` as tab (`0x09`), corrupting the LaTeX command and failing KaTeX compilation.
- Verifiers check every JSON string against `[\x00-\x08\x0b\x0c\x0e-\x1f]` to catch accidental single-backslash `\f`, `\t`, `\b`, `\r` escapes immediately.

### Zero Raw LaTeX Leaks
Never leave LaTeX commands outside `$...$` or `$$...$$`. Compilers and verifiers scan plain-text segments for unwrapped commands matching:
```regex
\\(?:frac|times|circ|text|mathrm|mathbf|sqrt|approx|leq|geq|neq|pm|Delta|eta|sum|cdot)\b
```
Any match outside math delimiters raises a build error.

### Currency `$` vs. Math `$`
- **Escaping Literal `$`**: Any literal currency or dollar symbol outside math MUST be escaped in JSON text as `\$` (written `"\\$"` in JSON, e.g., `"saves \\$1,200/year"`). The compiler ignores `\$` during math matching and converts `\$` to literal `$` in HTML output.
- **Unmatched `$` Delimiters**: Never leave an unescaped single `$` that pairs accidentally with a distant `$` or leaves math commands dangling after `$`.

### Math Balance & Scientific Verification Checks
1. **Delimiter Balance**: Outside escaped `\$`, every `$` and `$$` in a string must close cleanly (`re.sub(r"(?<!\\)\$\$.*?(?<!\\)\$\$", "", s, flags=re.S)` followed by removing paired `$...$` leaves zero unescaped `$` near math tokens).
2. **Zero KaTeX Errors**: `render_katex.mjs` runs with `throwOnError: true`; compiled HTML must contain **zero** `.katex-error` elements and embed all `@font-face` `.woff2` fonts inline.
3. **Table Row Invariants**: For physical property tables (such as Saturated Steam Tables), verify domain conservation laws on every transcribed row (e.g., $|(h_f + h_{fg}) - h_g| \le 0.25\text{ kJ/kg}$ and monotonic pressure/temperature ordering) to catch OCR digit swaps before compilation.
