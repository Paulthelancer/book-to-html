# Portable Technical Book Design System (`book_reader_shell.html`)

This specification defines the complete visual, typographic, accessibility, interactive, and print architecture implemented in [`../resources/book_reader_shell.html`](../resources/book_reader_shell.html). Every generated book compiles into a **100% self-contained single-file HTML** with zero external network requests, zero remote font fetches, and zero runtime CDN dependencies.

---

## 1. Design Philosophy

1. **Zero-Glare Reading Comfort**: Pure `#ffffff` viewport backgrounds are avoided in favor of four low-glare paper palettes (**Sepia** default, **Sage**, **Charcoal**, and **Alabaster**), paired with 1 px structural borders and subtle SVG fractal-noise paper grain.
2. **Editorial Technical Textbook Craft**: Classical Transitional Serif body prose constrained to a `68ch` measure, paired with Humanist Sans headings/UI chrome and tabular Monospace data (`font-variant-numeric: tabular-nums`), marginal page badges (`p. N`), `#ffffff`-matted figures with accessible zoom lightbox, offline KaTeX math plates, sticky-header wide tables, pedagogical callouts, and A4 print fidelity.

---

## 2. Template Placeholders & `data-*` Configuration Contract

[`../resources/book_reader_shell.html`](../resources/book_reader_shell.html) uses `{{PLACEHOLDER}}` tokens for build-time substitution and `data-*` attributes on `<html>` so `<script>` blocks remain valid JavaScript (passing `node --check` even before compilation) and safely fall back to generic defaults if unreplaced.

| Token / Attribute | Location in Shell | Purpose & Example Value | Fallback if Unreplaced |
| :--- | :--- | :--- | :--- |
| `{{BOOK_TITLE}}` | `<title>`, `<html data-book-title>`, `.topbar-book-title` | Full book title (e.g., `Thermodynamics & Steam Engineering`) | `'Technical Book'` |
| `{{BOOK_SUBTITLE}}` | `<html data-book-subtitle>`, `#activeSectionIndicator` | Course/edition subtitle shown before scrolling into sections | Falls back to `BOOK_TITLE` |
| `{{STORAGE_PREFIX}}` | `<html data-storage-prefix>` | Safe `localStorage` namespace prefix (alphanumeric + `_`, e.g. `thermo_book_v1`) | `'book_reader'` |
| `{{KATEX_CSS}}` | `<style id="katex-offline-css">` | Output of `render_katex.mjs --css` with embedded `data:font/woff2;base64,...` URIs | Empty `<style>` |
| `{{TOC_HTML}}` | `<nav id="tocNav">` | Hierarchical `<ul class="toc-root">` sidebar navigation links | Empty nav |
| `{{BOOK_CONTENT_HTML}}` | `<article class="book-paper" id="bookContent">` | Pre-rendered semantic HTML sections, `.book-page` wrappers, figures, tables, equations, and assessments | Empty paper sheet |
| `{{BUILD_META}}` | `<div class="build-meta-strip">` | Footer colophon summary (edition, page count, embedded asset count, equation count) | Empty colophon |

### `localStorage` Keys Derived from `{{STORAGE_PREFIX}}`

All client-side persistence keys are scoped dynamically from `STORAGE_PREFIX`:
- `${STORAGE_PREFIX}_theme` — Active palette (`sepia` | `sage` | `charcoal` | `alabaster`)
- `${STORAGE_PREFIX}_font_scale` — Numeric font scale (`0.85`–`1.30`)
- `${STORAGE_PREFIX}_toc_collapsed` — Desktop Book Spine state (`'1'` collapsed | `'0'` expanded)
- `${STORAGE_PREFIX}_bookmark` — JSON `{ scrollY, sectionId, label, page, savedAt }`
- `${STORAGE_PREFIX}_study_log_v1` — Interactive study log fields & hours table
- `${STORAGE_PREFIX}_final_assessment_v1` — MCQ radio selections (`q1`..`qN`)
- `${STORAGE_PREFIX}_final_candidate_v1` — Candidate header fields (`name`, `company`, `address`, `postcode`)

---

## 3. Four Reading Comfort Palettes

Controlled via `data-theme="sepia|sage|charcoal|alabaster"` on `<html>` (restored in an inline `<head>` script before first paint to eliminate FOUC).

| CSS Token | **Sepia** *(Default · Daytime)* | **Sage** *(E-Ink Strain Relief)* | **Charcoal** *(Low-Light Night)* | **Alabaster** *(Crisp Daylight)* |
| :--- | :--- | :--- | :--- | :--- |
| `--bg` *(Desk Canvas)* | `#f4eee2` | `#eaf0e9` | `#181b20` | `#f8f6f0` |
| `--header-bg` | `rgba(244, 238, 226, 0.94)` | `rgba(234, 240, 233, 0.94)` | `rgba(24, 27, 32, 0.94)` | `rgba(248, 246, 240, 0.94)` |
| `--surface` *(Paper Sheet)* | `#fbf7f0` | `#f4f8f3` | `#21252d` | `#ffffff` |
| `--surface-subtle` | `#ede4d5` | `#dde7dc` | `#2a2f3a` | `#efece4` |
| `--surface-border` | `#ded3c1` | `#ccd8cb` | `#373e4b` | `#e0dacf` |
| `--surface-border-hover` | `#c4b6a0` | `#b1c4b0` | `#4f5869` | `#cbbfac` |
| `--text-heading` | `#261c14` | `#142417` | `#edf0f5` | `#1c1917` |
| `--text-body` | `#3c3227` | `#27382a` | `#d2d7df` | `#383531` |
| `--text-muted` | `#6e6152` | `#516654` | `#969fae` | `#68635c` |
| `--text-subtle` | `#8f816f` | `#6f8673` | `#737d8d` | `#878179` |
| `--primary-accent` | `#8b4513` | `#1f5c34` | `#60a5fa` | `#1e3a5f` |
| `--accent-soft` | `#ece0cd` | `#d7e6d9` | `#2a3648` | `#e8eef5` |
| `--accent-border` | `#d4bfa1` | `#b6cfb9` | `#3f526d` | `#c6d4e4` |
| `--link-color` | `#783b11` | `#194d2b` | `#7cb8fc` | `#193c69` |
| `--eq-bg` | `#f4ede0` | `#e8f0e7` | `#262b35` | `#f7f5ef` |
| `--table-head-bg` | `#e4d8c5` | `#d3e2d3` | `#2c3340` | `#eae6dd` |
| `--answer-bg` | `#f2eadc` | `#e5efe4` | `#1b1f27` | `#f6f4ee` |
| `--mark-bg` / `--mark-text` | `#fde08d` / `#261c14` | `#d9ee9a` / `#142417` | `#7c5c10` / `#fff3c4` | `#fef08a` / `#1c1917` |

### Semantic Callout Palettes
- **Worked Example** (`.callout-worked-example`, `.worked-example`): Blueprint blue tint (`--callout-example-bg`, `--callout-example-border`, `--callout-example-text`) with 4 px left structural border.
- **Note / Key Concept / Important** (`.callout-note`, `.callout-concept`, `.callout-important`): Warm parchment/slate tint (`--callout-note-*`).
- **Advantages** (`.callout-advantage`): Sage/emerald tint (`--callout-adv-*`).
- **Disadvantages** (`.callout-disadvantage`): Warm amber/terracotta tint (`--callout-disadv-*`).
- **Warning / Caution** (`.callout-warning`, `.callout-caution`): Crimson/coral alert tint (`--callout-warn-*`).

---

## 4. Fluid `clamp()` Typography & Prose Alignment Rules

### System Font Stacks (Zero Network Requests)
```css
--font-serif: Charter, "Bitstream Charter", "Sitka Text", Cambria, Georgia, serif;
--font-sans:  Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
--font-mono:  ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, Monaco, Consolas, "Liberation Mono", monospace;
```

### Fluid `clamp()` Scale (`vi` Viewport-Inline Units)
User controls (`A-` / `A` / `A+`) step `--reader-font-scale` in `0.075` increments across `0.85`–`1.30` (default `1`).

| Token | CSS Definition | Role |
| :--- | :--- | :--- |
| `--fs-xs` | `clamp(0.74rem, 0.14vi + 0.71rem, 0.82rem)` | Marginal page badges, kickers, micro-labels |
| `--fs-sm` | `clamp(0.86rem, 0.20vi + 0.82rem, 0.94rem)` | Captions, TOC links, callout headers, table cells |
| `--fs-base` | `calc(clamp(1.02rem, 0.30vi + 0.96rem, 1.15rem) * var(--reader-font-scale))` | Serif body prose (`--measure: 68ch`, `--lh-body: 1.68`) |
| `--fs-md` | `calc(clamp(1.16rem, 0.45vi + 1.07rem, 1.36rem) * var(--reader-font-scale))` | `h3` headings, cover subtitles |
| `--fs-lg` | `calc(clamp(1.38rem, 0.78vi + 1.22rem, 1.72rem) * var(--reader-font-scale))` | `h2` headings (`border-bottom: 1.5px solid`) |
| `--fs-xl` | `calc(clamp(1.72rem, 1.25vi + 1.44rem, 2.25rem) * var(--reader-font-scale))` | `h1` module & cover titles |
| `--fs-hero` | `clamp(2.05rem, 2.20vi + 1.60rem, 3.00rem)` | Book title plate |

### Justified Desktop vs. Left-Aligned Mobile & Callout Prose
- **Desktop (`>= 720px`)**: Main editorial prose (`.book-paper p`, `.book-paper li`) uses `text-align: justify; text-align-last: left; hyphens: auto; overflow-wrap: break-word;` for classic book justification.
- **Mobile (`<= 719px`)**: `@media (max-width: 719px)` forces `.book-paper p, .book-paper li { text-align: left; hyphens: none; }` so narrow viewports never suffer stretched word gaps.
- **Always Left-Aligned & Unhyphenated (All Viewports)**: Callouts (`.callout-worked-example`, `.callout-note`, `.callout-advantage`, `.callout-disadvantage`, `.callout-warning`, etc.), `.question-card`, `.model-answer-body`, `.book-figure figcaption`, `.section-cover-subtitle`, `.response-sheet p`, `.exam-question`, `.answer-item-start`, and `ul.mcq-options li` explicitly override to `text-align: left; hyphens: none;`.

---

## 5. Spatial Shell, Dynamic Topbar Height & Sideways Collapsible Spine

### Dynamic `--topbar-actual-height`
`.reader-topbar` wraps cleanly on intermediate screen widths. A `ResizeObserver` on `.reader-topbar` (with `window.addEventListener('resize', ...)` fallback) measures `Math.ceil(topbarEl.getBoundingClientRect().height)` and updates `--topbar-actual-height` on `<html>` live. This guarantees:
- Sticky `.toc-drawer` starts cleanly at `top: var(--topbar-actual-height)` with height `calc(100vh - var(--topbar-actual-height))`.
- Sticky `table.steam-table thead th` pins cleanly at `top: var(--topbar-actual-height)`.
- Heading and page `scroll-margin-top` clears the topbar by `+ 18px` (`+ 52px` for steam table dividers).

### Sideways Collapsible Book Spine (`.toc-drawer`) & `matchMedia` Resize Sync
- **Desktop (`>= 1080px`)**: `296px` sticky left drawer (`--spine-width`). Clicking either `#tocToggleBtn` (topbar), `#tocCollapseBtn` (inside spine header), or `#tocEdgeToggleBtn` (`.spine-edge-toggle` docked pill/arrowhead straddling the spine-desk seam) toggles `body.toc-collapsed`, sliding `.toc-drawer` out via `margin-left: calc(-1 * var(--spine-width))`, rotating `.spine-arrow-icon` `180deg`, and persisting state in `${STORAGE_PREFIX}_toc_collapsed`.
- **Mobile (`<= 1079px`)**: `.toc-drawer` transforms into an off-canvas fixed slide-over (`width: min(310px, 86vw)`) controlled by `body.toc-mobile-open` with `.toc-backdrop` dimming and `aria-modal="true"`.
- **Live Viewport Sync**: `window.matchMedia('(min-width: 1080px)')` triggers `reconcileTocForViewport()` on breakpoint crossings so resizing between desktop and mobile never leaves orphaned `toc-collapsed` or `toc-mobile-open` states or stale `aria-expanded` attributes.
- **Active Tracking & Bookmarks**: `IntersectionObserver` (`rootMargin: '-12% 0px -72% 0px'`) highlights the visible TOC entry (`.is-active`, `aria-current="location"`), updates `#activeSectionIndicator`, and enables automatic scroll persistence + manual Pin/Resume bookmarking.

### Centered Paper Sheet & Marginal Page Badges
- `.book-paper` (`max-width: 920px`) centers inside `.reader-main`. On viewports `>= 900px`, `--gutter-left: 92px` provides a dedicated left margin where `.page-marker` / `.printed-page-badge` anchors cleanly (`position: absolute; left: calc(-1 * var(--gutter-left) + 12px); width: calc(var(--gutter-left) - 24px); text-align: right;`). On narrow screens (`< 900px`) and on pure steam-table pages, `.page-marker` flows inline as a clean pill badge.

---

## 6. Figures (`#ffffff` Matting) & WCAG Focus-Trapped Lightbox

- **White Figure Matting**: Every `<figure class="book-figure">` wraps its image in `.book-figure-mat` with hard `background: #ffffff`, `1px solid var(--surface-border)`, `border-radius: 7px`, and `padding: clamp(10px, 1.8vw, 18px)` (with fallback matting if `<img>` is placed directly inside `.book-figure`). This guarantees crisp line-art contrast even in **Charcoal** dark mode.
- **Generated / Redrawn Diagrams (`diagram-design` Profile)**: When creating new or redrawn schematic diagrams via the companion `diagram-design` skill, use the saved profile `~/.diagram-design/profiles/book-to-html.md` (`paper: #ffffff`, espresso `#261c14` ink, saddle `#8b4513` accent, `Font source: system`), run `self_check.py --offline` + `verify_geometry.py`, and rasterize at 2x scale (`export_png.py ... 2`) so diagrams drop straight into `.book-figure-mat` and lossless WebP compression with zero external font requests.
- **Interactive Lightbox (`#figureLightbox`)**:
  - Every figure and cover illustration receives `role="button"`, `tabindex="0"`, `aria-haspopup="dialog"`, and descriptive `aria-label="Enlarge figure: ..."`.
  - Opening `#figureLightbox` (`role="dialog"`, `aria-modal="true"`) locks body scroll (`overflow: hidden`), renders the figure inside `.lightbox-img-mat` (`#ffffff`), and moves focus to `#lightboxCloseBtn`.
  - **WCAG Focus Trap**: `Tab` and `Shift+Tab` cycle strictly among visible enabled controls returned by `getLightboxFocusables()` inside `.lightbox-dialog`.
  - **Keyboard & Pointer Controls**: `ArrowLeft` / `ArrowRight` step across figures (rescuing focus if `Prev`/`Next` becomes disabled at bounds), `Zoom`/`Fit` toggles 1:1 native pixel inspection (`.zoomed`), and `Esc` or backdrop click closes the dialog and restores focus to `lastFocusedEl`.

---

## 7. Wide Landscape Tables & Quick Filter Bar

- **Overflow Safety**: On load, the shell wraps any bare `<table>` lacking a `.table-wrap` or `.steam-table-wrap` ancestor inside `<div class="table-wrap">` so wide tables never cause mobile horizontal page overflow.
- **Wide Landscape Expansion (`>= 900px`)**: `.steam-table-wrap` and `.discharge-table-wrap` break into the left and right `.book-paper` padding gutters (`margin-left: calc(-1 * var(--gutter-left) + 20px); margin-right: calc(-1 * clamp(20px, 4.5vw, 60px) + 20px);`).
- **Steam / Reference Table Styling**: `table.steam-table` uses `table-layout: fixed` with proportional column widths, sticky `thead th` at `top: var(--topbar-actual-height)`, `--font-mono` with `font-variant-numeric: tabular-nums`, right-aligned numeric cells, zebra striping, and clear row hover highlighting.
- **Quick Filter Bar (`.steam-filter-bar`)**: When `#steamTableFilter` is present inside `#unified-steam-table` (or `.steam-table-wrap`), typing filters `tbody tr:not(.steam-page-divider)` live by case-insensitive text match, updates `#steamFilterCount` (`"N / Total rows"`), and hides `.steam-page-divider` rows while a filter query is active.

---

## 8. Assessment, Exam & Pedagogical Components

| Component | Required Markup / Classes | Visual & Interactive Behavior |
| :--- | :--- | :--- |
| **Numbered Exam Question** | `<p class="exam-question" data-qnum="N"><span class="exam-qnum">N.</span>...</p>` | Left-aligned unhyphenated stem with bold sans-serif accent `.exam-qnum` (`tabular-nums`) and `break-after: avoid` in print. |
| **Dotless MCQ Options** | `<ul class="book-list mcq-options"><li><span class="mcq-opt-key">a)</span> ...</li></ul>` | `list-style: none; padding-left: 1.55rem;` removes disc bullets; `.mcq-opt-key` renders bold heading-colored `a)`–`d)`; `break-inside: avoid` in print. |
| **2x2 Diagram Options Grid** | `<div class="q25-options-grid">...4 × .book-figure...</div>` | 2-column CSS Grid (`repeat(2, minmax(0, 1fr))`) with `max-height: 140px` image sizing and centered `.q25-opt-badge`; collapses to 1 column at `<= 600px`, stays 2x2 in print. |
| **Model Answer Pill Badges** | `<p class="answer-item-start" data-ansnum="N"><span class="answer-qnum">N.</span>...</p>` | Dashed top rule separating answers (`border-top: 1px dashed var(--surface-border)`, suppressed on first child) + accented pill badge `.answer-qnum`. |
| **Collapsible Model Answers** | `<details class="model-answer"><summary>Show Model Answer...</summary><div class="model-answer-body">...</div></details>` | Native `<details>` accordion with `+` / `−` indicator and `"Show"`/`"Hide"` label sync (or `.model-answer-toggle` + `.model-answer-panel[hidden]`). Auto-opens when jumped to from full-text search (`/`). |
| **Response Sheet** | `<section class="response-sheet" id="final-response-sheet" data-questions="30"></section>` | Hydrates candidate details card (`.rs-candidate-card`), toolbar (`Copy / Export`, `Clear Sheet`, `Print Response Sheet`, optional `Check Score` when `data-answer-key` JSON or `window.FINAL_ASSESSMENT_KEY` is provided), and 3-column radio grid (2-col `<= 820px`, 1-col `<= 520px`). |
| **Interactive Study Log** | `<section class="study-log-interactive" id="interactive-study-log" data-rows="24">...</section>` | Converts blank `Name ____` paragraphs and 2-column date/hours tables into persisted inputs with automatic `TOTAL STUDY TIME` summation. |

---

## 9. Print & PDF Rules (`@media print`)

- **Page Setup**: `@page { size: A4 portrait; margin: 18mm 16mm 18mm 16mm; }`.
- **Chrome Stripping**: Hides `.reader-topbar`, `.toc-drawer`, `.spine-edge-toggle`, `.toc-collapse-btn`, `.toc-backdrop`, `.lightbox-backdrop`, `.search-results-panel`, `.reader-toast`, `.figure-zoom-hint`, `.response-sheet-actions`, `.assessment-toolbar`, `.model-answer-toggle`, `.steam-filter-bar`, and `.study-log-actions`.
- **Ink & Paper**: Forces `#ffffff` background and `#111827` / `#0f172a` ink, strips shadows and outer padding on `.book-paper`, and enforces `print-color-adjust: exact`.
- **Pagination Safety**:
  - `break-after: avoid` on `h1, h2, h3, h4, .exam-question`.
  - `break-inside: avoid` on `.book-figure`, `.katex-display`, `.equation-block`, `.book-callout`, `.worked-example`, `.callout-*`, `.question-card`, `.section-cover`, `ul.mcq-options`, `.q25-options-grid`, `.rs-candidate-card`, and `.rs-row`.
  - `thead { display: table-header-group; }` repeats table headers across page breaks, while `.table-wrap` removes `max-height` and `overflow`.
- **Full-Book vs. Scoped Response Sheet Print**:
  - `#printBookBtn` ensures `body.classList.remove('print-response-sheet-only')` before calling `window.print()`.
  - `#rsPrintBtn` adds `body.print-response-sheet-only`, which hides `.book-brand-bar`, `.book-colophon`, `.book-section:not(#section-final)`, non-sheet `.book-page` elements, and sibling callouts so ONLY `#final-response-sheet` prints cleanly; `afterprint` (plus a 1500 ms fallback timer) removes the body class cleanly afterward.
