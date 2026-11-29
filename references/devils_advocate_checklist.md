# Devil's Advocate Pre-Ship Audit Checklist

Run this 3-lens adversarial audit after Phase 6 (`verify_book.py` and `qa_browser.py`) before declaring a converted HTML book production-ready. Each lens hunts for failure modes the builder may have normalized.

---

## Lens 1: Apex DevOps & Offline Portability Auditor
Focus: single-file self-containment, determinism, asset encoding, zero hidden runtime dependencies.

- [ ] **Zero External Network Calls**: Static scan and Playwright `page.on("request")` confirm `0` `http://` or `https://` requests for images, fonts, scripts, or stylesheets when opened via `file://`.
- [ ] **Strict Base64 & Font Embedding**: Every `data:image/...;base64,...` decodes cleanly with `base64.b64decode(..., validate=True)` and opens in Pillow with `width > 0, height > 0`; `{{KATEX_CSS}}` embeds `.woff2` fonts inline and strips missing `@font-face` rules (`0` `ERR_FILE_NOT_FOUND` console errors).
- [ ] **No Leftover Placeholders or Workspace Paths**: `{{KATEX_CSS}}`, `{{TOC_HTML}}`, `{{BOOK_CONTENT_HTML}}`, and `{{BUILD_META}}` are 100% replaced; zero `C:\Users\...` or local file paths appear in HTML/JS.
- [ ] **Full vs. Lean Parity**: Both Full PNG and Lean WebP editions report identical page count, section count, unique asset count, equation count, table row count, and TOC anchor count, with zero dimension drift and crisp line art.
- [ ] **Reproducible Build**: Running `compile_book_html.py` with `SOURCE_DATE_EPOCH` yields clean deterministic metadata and exits `0`.

---

## Lens 2: Full-Stack Web & WCAG 2.1 AA Engineer
Focus: cross-theme legibility, responsive geometry, keyboard accessibility, print fidelity.

- [ ] **4-Theme Visual & Contrast Integrity**: Sepia, Sage, Charcoal, and Alabaster all render cleanly (`localStorage` persists choice); every `<figure>` retains its `#ffffff` `.book-figure-mat` in Charcoal dark mode so black-ink line art never disappears.
- [ ] **Zero Horizontal Overflow**: `document.documentElement.scrollWidth <= window.innerWidth` (`0px` overflow) at both Desktop (`1440x900`) and Mobile (`375x812`), while wide tables scroll smoothly inside `.table-wrap`.
- [ ] **Sticky & Topbar Geometry**: Outer wrappers use `overflow-x: clip` (never `hidden`); `ResizeObserver` updates `--topbar-actual-height` so wrapped mobile controls never cover sticky TOC links or `#section` jump targets.
- [ ] **Accessible Interactive Controls**:
  - Lightbox (`#figureLightbox`): `role="dialog"`, `aria-modal="true"`, active focus trap on `Tab`, `Esc` / backdrop close, `1x / 2x` zoom, `Prev / Next` keyboard/button navigation, focus restored to trigger element on close.
  - Search (`/`): `aria-expanded`, `aria-controls`, arrow-key/Enter navigation, `Esc` close.
  - TOC Spine: Desktop collapse/expand (`toc-collapsed`, `>= 1080px`) and mobile drawer (`toc-mobile-open`, `<= 1079px`) stay synchronized across `matchMedia('(min-width: 1080px)')` transitions.
- [ ] **Print Fidelity (`@media print`)**: Full-book print hides UI chrome, forces white paper + high-contrast ink, repeats table `thead`, avoids mid-figure/equation splits; **Print Sheet Only** (`body.print-response-sheet-only`) isolates strictly the Response Sheet and resets cleanly on `afterprint`.

---

## Lens 3: Pedagogical & Technical Book Editor
Focus: verbatim source fidelity, mathematical correctness, assessment usability.

- [ ] **100% Page & Asset Completeness**: Every non-blank PDF page appears in exact sequence (`[data-pdf-page]`); every figure, cover plate, and diagram from the manifest renders with unclipped borders, captions, and legible labels.
- [ ] **Zero Equation & Notation Defects**: `0` `.katex-error` nodes, `0` raw LaTeX leaks (`\frac`, `\times`, `\circ`, `\text`), `0` unmatched `$` signs, and visible `.msupsub` subscripts/superscripts (`h_f`, `h_{fg}`, `100^\circ\text{C}`).
- [ ] **Domain Table Accuracy**: Multi-page reference tables are unified cleanly with searchable filtering; numeric columns use tabular monospace alignment and pass domain consistency checks (e.g., `|(h_f + h_{fg}) - h_g| <= 0.25` for Steam Tables).
- [ ] **Verbatim Text + Non-Destructive Errata**: Original terminology, UK/US spelling, and unit conventions match the scanned source; any arithmetic/typographical errors in the original print are preserved faithfully and clarified via `.callout-note.editorial-errata`.
- [ ] **Uniform Assessment & Study UX**: All exam/assessment questions share consistent `.exam-question` / `.exam-qnum` typography, dotless `ul.mcq-options` alignment, `2x2` figure grids where applicable, working inline Model Answer `<details>` drawers, and persistent `localStorage` Study Log + Response Sheet export/clear/print actions.
