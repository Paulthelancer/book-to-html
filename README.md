<div align="center">

# Book-to-HTML Architect

**Convert scanned or mixed PDF textbooks, technical manuals, and correspondence courses into eye-soothing, mathematically exact, 100% offline single-file HTML editions.**

[![Verification CI](https://github.com/Paulthelancer/book-to-html/actions/workflows/ci.yml/badge.svg)](https://github.com/Paulthelancer/book-to-html/actions/workflows/ci.yml)
[![Skill Format](https://img.shields.io/badge/Agent_Skill-SKILL.md-6366f1?style=flat-square)](./SKILL.md)
[![Python](https://img.shields.io/badge/Python-3.10+-3776ab?style=flat-square&logo=python&logoColor=white)](./requirements.txt)
[![Node.js](https://img.shields.io/badge/Node.js-KaTeX_Offline-339933?style=flat-square&logo=nodedotjs&logoColor=white)](./package.json)
[![Playwright](https://img.shields.io/badge/QA-Playwright_Chromium-2ead33?style=flat-square)](./scripts/qa_browser.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)](./LICENSE)

</div>

---

## Visual Showcase

Generated directly from [`examples/sample_book/`](./examples/sample_book/) via the pipeline and verified in headless Chromium:

| Sepia Theme & Cover Plate | Charcoal Dark Mode & `#ffffff`-Matted Diagram |
| :---: | :---: |
| ![Sepia Cover View](./docs/screenshots/sepia_cover.png) | ![Charcoal Mode & KaTeX Math](./docs/screenshots/charcoal_diagram_math.png) |

| Sage E-Ink Theme & Filterable Table | Accessible Lightbox Modal (`Prev / Next / Zoom`) |
| :---: | :---: |
| ![Sage Theme & Searchable Table](./docs/screenshots/sage_table_assessment.png) | ![Figure Lightbox Modal](./docs/screenshots/lightbox_modal.png) |

<details>
<summary>📱 View Mobile Responsive Capture (375×812, 0px Horizontal Overflow)</summary>

<p align="center">
  <img src="./docs/screenshots/mobile_sepia.png" alt="Mobile Responsive Layout (375x812)" width="360">
</p>

</details>

---

## Overview

Generic PDF-to-HTML converters and naive OCR routinely break engineering textbooks and technical manuals: math formulas shatter, black-ink line diagrams vanish in dark mode, multi-page tables split awkwardly, and external CDNs fail offline.

**Book-to-HTML Architect** works both as a **reusable AI Agent Skill** ([`SKILL.md`](./SKILL.md)) and a **standalone CLI pipeline** producing two verified, zero-dependency outputs from any PDF:

- **Archival Full Edition**: 250 DPI lossless PNG figures + pre-rendered offline KaTeX + self-contained single-file HTML.
- **Lean Portable Edition**: Lossless WebP line-art diagrams + quality-90 WebP covers (~75%+ smaller file size with identical pixel crispness).

---

## Features

- **Four Low-Glare Reading Comfort Palettes**:
  - **Sepia** *(Default Daytime)*, **Sage** *(E-Ink Strain Relief)*, **Charcoal** *(Low-Light Night)*, and **Alabaster** *(Crisp Daylight)* with zero-FOUC persistence in `localStorage`.
- **100% Offline Self-Contained Output**:
  - Zero CDN links, zero external fonts, and zero runtime network requests; [`scripts/render_katex.mjs`](./scripts/render_katex.mjs) compiles math at build time and embeds `.woff2` fonts inline as Base64 Data URIs.
- **Dark-Mode-Safe Technical Figures & WCAG Focus-Trapped Lightbox**:
  - Every diagram is matted on a `#ffffff` frame (`.book-figure-mat`) so black-ink schematics stay sharp in Charcoal mode, paired with an accessible `1x / 2x` zoom lightbox.
- **Editorial Typography & Sideways Collapsible Book Spine**:
  - System serif prose (`68ch` measure), humanist sans headings, tabular monospace tables, fluid `clamp()` font scaling (`A- / A / A+`), sticky Book Spine TOC, `/` search combobox, and scroll bookmarks.
- **Interactive Assessments, Model Answers & Scoped A4 Print**:
  - Uniform numbered MCQs, `2x2` diagram grids, collapsible inline Model Answer `<details>` drawers, editable `localStorage`-backed Response Sheet with **Print Response Sheet Only** isolation, and A4 print CSS.
- **End-to-End CI Verification**:
  - Includes PDF triage & extraction ([`scripts/extract_book_assets.py`](./scripts/extract_book_assets.py)), compiler ([`scripts/compile_book_html.py`](./scripts/compile_book_html.py)), static & thermodynamic verifier ([`scripts/verify_book.py`](./scripts/verify_book.py)), and Playwright Chromium QA ([`scripts/qa_browser.py`](./scripts/qa_browser.py)).
- **Companion Diagram Creation ([`diagram-design`](https://github.com/cathrynlavery/diagram-design))**:
  - Connects cleanly to the `diagram-design` skill (52 editorial SVG/PNG diagram types) when a book requires newly authored schematics or crisp redraws of blurry scanned figures, using offline system fonts and `#ffffff` figure matting.

---

## Repository Structure

```text
book-to-html/
├── SKILL.md                               # Core 7-Phase Agent Skill instructions & invariants
├── requirements.txt                       # Python dependencies (PyMuPDF, Pillow, BS4, Playwright)
├── package.json                           # Node.js dependency (KaTeX) + test script
├── .github/workflows/ci.yml               # Full end-to-end sample build, static & Playwright CI
├── references/
│   ├── design_system.md                   # 4-palette tokens, typography, shell & print contracts
│   ├── json_schema_and_latex.md           # Per-page pNNN.json schema, manifest & KaTeX escaping rules
│   ├── swarm_and_workflow.md              # Swarm ownership matrix, run_workflow batching & pitfalls
│   └── devils_advocate_checklist.md       # 3-lens pre-ship QA checklist (DevOps, Web/a11y, Editor)
├── resources/
│   └── book_reader_shell.html             # Parameterized 4-theme HTML/CSS/JS reader shell
├── scripts/
│   ├── extract_book_assets.py             # PDF blank triage, 200 DPI pages & 250 DPI asset extractor
│   ├── render_katex.mjs                   # Offline Node KaTeX renderer + base64 .woff2 CSS builder
│   ├── compile_book_html.py               # Single-file HTML compiler & placeholder bundler
│   ├── optimize_lean_assets.py            # Lossless WebP diagram + q90 cover asset optimizer
│   ├── verify_book.py                     # Static HTML, Base64, KaTeX, leak & purity verifier
│   └── qa_browser.py                      # Playwright Chromium DOM, theme, ARIA & screenshot QA
├── examples/sample_book/                  # Non-copyrighted 5-page synthetic fixture & generator
└── docs/screenshots/                      # Verified Chromium showcase screenshots
```

---

## Installation

### Clone as an AI Agent Skill

**Antigravity / Global Skills:**
```bash
git clone https://github.com/Paulthelancer/book-to-html.git ~/.gemini/config/skills/book-to-html
```

**Windows PowerShell:**
```powershell
git clone https://github.com/Paulthelancer/book-to-html.git "$env:USERPROFILE\.gemini\config\skills\book-to-html"
```

**Claude Code / Project-Local `.agents` Skills:**
```bash
git clone https://github.com/Paulthelancer/book-to-html.git .agents/skills/book-to-html
```

### Local Runtime Setup (Optional for Standalone CLI)

```bash
pip install -r requirements.txt
playwright install chromium
npm install
npm run test:katex
```

---

## Quick Start: Run the Included Sample Pipeline

Try the complete Full PNG + Lean WebP + Verification + Playwright QA pipeline on the non-copyrighted synthetic sample in [`examples/sample_book/`](./examples/sample_book/):

```bash
# 1. Generate synthetic cover/diagram PNGs and a 3-page test PDF
python examples/sample_book/generate_sample.py

# 2. Test PDF triage & extraction
python scripts/extract_book_assets.py --pdf examples/sample_book/build/sample_primer.pdf --dry-run-triage

# 3. Create Lean WebP assets (lossless diagrams + q90 cover)
python scripts/optimize_lean_assets.py \
  --manifest examples/sample_book/data/book_assets_manifest.json \
  --src-dir examples/sample_book/book_assets \
  --out-dir examples/sample_book/build/book_assets_lean \
  --out-manifest examples/sample_book/build/book_assets_manifest_lean.json

# 4. Compile offline single-file HTML (Lean WebP edition)
python scripts/compile_book_html.py \
  --pages-dir examples/sample_book/data/book_pages \
  --manifest examples/sample_book/build/book_assets_manifest_lean.json \
  --assets-dir examples/sample_book/build/book_assets_lean \
  --katex-dir node_modules/katex/dist \
  --title "Thermal Systems Field Primer" \
  --subtitle "Synthetic Sample Edition (Lean WebP)" \
  --storage-prefix sample_primer_v1 \
  --output examples/sample_book/build/Sample_Lean.html

# 5. Run static + thermodynamic + offline purity checks
python scripts/verify_book.py \
  --html examples/sample_book/build/Sample_Lean.html \
  --manifest examples/sample_book/build/book_assets_manifest_lean.json \
  --assets-dir examples/sample_book/build/book_assets_lean \
  --pages-dir examples/sample_book/data/book_pages \
  --steam-check --require-katex

# 6. Run live Playwright Chromium QA
python scripts/qa_browser.py \
  --html examples/sample_book/build/Sample_Lean.html \
  --out-dir examples/sample_book/build/qa_shots \
  --check-tables --check-lightbox --check-search --check-toc
```

### Trigger via AI Agent
> *"Use the `book-to-html` skill to convert `manual.pdf` into a 100% offline interactive single-file HTML edition (both Full PNG and Lean WebP)."*

---

## License

Licensed under the [MIT License](./LICENSE).
