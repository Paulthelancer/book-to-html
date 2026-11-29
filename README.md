<div align="center">

# Book-to-HTML Architect

**Convert scanned or mixed PDF textbooks, technical manuals, and correspondence courses into eye-soothing, mathematically exact, 100% offline single-file HTML editions.**

[![Skill Format](https://img.shields.io/badge/Agent_Skill-SKILL.md-6366f1?style=flat-square)](./SKILL.md)
[![Python](https://img.shields.io/badge/Python-3.10+-3776ab?style=flat-square&logo=python&logoColor=white)](./scripts/)
[![Node.js](https://img.shields.io/badge/Node.js-KaTeX_Offline-339933?style=flat-square&logo=nodedotjs&logoColor=white)](./scripts/render_katex.mjs)
[![Playwright](https://img.shields.io/badge/QA-Playwright_Chromium-2ead33?style=flat-square)](./scripts/qa_browser.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)](./LICENSE)

</div>

---

## Overview

Generic PDF-to-HTML converters and naive OCR routinely break engineering textbooks and technical manuals: math formulas shatter, black-ink line diagrams vanish in dark mode, multi-page tables split awkwardly, and external CDNs fail offline.

**Book-to-HTML Architect** is a reusable Agent Skill (`SKILL.md` + design system + Node/Python tooling) that encodes a battle-tested **7-Phase Digitization Pipeline** producing two verified, zero-dependency outputs from any PDF:

- **Archival Full Edition**: 250 DPI lossless PNG figures + pre-rendered offline KaTeX + self-contained single-file HTML.
- **Lean Portable Edition**: Lossless WebP line-art diagrams + quality-90 WebP covers (~75%+ smaller file size with identical pixel crispness).

---

## Features

- **Four Low-Glare Reading Comfort Palettes**:
  - **Sepia** *(Default Daytime)*, **Sage** *(E-Ink Strain Relief)*, **Charcoal** *(Low-Light Night)*, and **Alabaster** *(Crisp Daylight)* with zero-FOUC persistence in `localStorage`.
- **100% Offline Self-Contained Output**:
  - Zero CDN links, zero external fonts, and zero runtime network requests; includes an offline KaTeX compiler ([`scripts/render_katex.mjs`](./scripts/render_katex.mjs)) that embeds `.woff2` fonts directly as base64 Data URIs.
- **Dark-Mode-Safe Technical Figures & Lightbox**:
  - Every diagram is matted on a `#ffffff` frame (`.book-figure-mat`) so black-ink schematics remain crisp in Charcoal mode, paired with an accessible `1x / 2x` zoom lightbox modal.
- **Editorial Typography & Sticky Book Spine TOC**:
  - System serif prose (`68ch` measure), humanist sans headings, tabular monospace numbers, fluid `clamp()` font scaling (`A- / A / A+`), sideways collapsible TOC drawer, full-text `/` search combobox, and scroll bookmarks.
- **Interactive Assessments & Scoped Print**:
  - Uniform numbered MCQs, `2x2` diagram option grids, collapsible inline Model Answer `<details>` drawers, editable `localStorage`-backed Response Sheet with **Print Sheet Only** isolation, and A4-optimized full-book print CSS.
- **Multimodal Workflow & Rigorous Verification**:
  - Supports Antigravity Swarm + `run_workflow` parallel page transcription with adversarial vision audits, static verification ([`scripts/verify_book.py`](./scripts/verify_book.py)), and headless Playwright Chromium QA ([`scripts/qa_browser.py`](./scripts/qa_browser.py)).

---

## Repository Structure

```text
book-to-html/
├── SKILL.md                              # Core 7-Phase Agent Skill instructions & invariants
├── references/
│   ├── design_system.md                  # 4-palette tokens, typography, shell & print contracts
│   ├── json_schema_and_latex.md          # Per-page pNNN.json schema, manifest & KaTeX escaping rules
│   ├── swarm_and_workflow.md             # Swarm ownership matrix, run_workflow batching & pitfalls
│   └── devils_advocate_checklist.md      # 3-lens pre-ship QA checklist (DevOps, Web/a11y, Editor)
├── resources/
│   └── book_reader_shell.html            # Parameterized 4-theme HTML/CSS/JS reader shell
├── scripts/
│   ├── render_katex.mjs                  # Offline Node KaTeX renderer + base64 .woff2 CSS builder
│   ├── optimize_lean_assets.py           # Lossless WebP diagram + q90 cover asset optimizer
│   ├── verify_book.py                    # Static HTML, Base64, KaTeX, leak & purity verifier
│   └── qa_browser.py                     # Playwright Chromium DOM, theme, ARIA & screenshot QA
├── .gitignore
├── LICENSE
└── README.md
```

---

## Installation

### Antigravity / Global Agent Skills

Clone directly into your global skills directory:

```bash
git clone https://github.com/Paulthelancer/book-to-html.git ~/.gemini/config/skills/book-to-html
```

Or on Windows PowerShell:

```powershell
git clone https://github.com/Paulthelancer/book-to-html.git "$env:USERPROFILE\.gemini\config\skills\book-to-html"
```

### Claude Code / Project-Local `.agents` Skills

```bash
git clone https://github.com/Paulthelancer/book-to-html.git .agents/skills/book-to-html
```

### Runtime Dependencies (for Helper Scripts)

- **Python 3.10+**: `pip install pillow beautifulsoup4 pymupdf playwright` (`playwright install chromium` for browser QA)
- **Node.js 18+**: Local `katex` package placed at `./assets/katex` (or passed via `--katex-dir` / `KATEX_DIR`)

---

## Quick Start & CLI Scripts

### 1. Trigger via AI Agent
Ask your agent to activate the `book-to-html` skill:
> *"Use the `book-to-html` skill to convert `manual.pdf` into a 100% offline interactive single-file HTML edition (both Full and Lean WebP)."*

### 2. Helper Script Reference

**Test offline KaTeX rendering:**
```bash
node scripts/render_katex.mjs --katex-dir assets/katex --test
```

**Generate Lean WebP assets & manifest:**
```bash
python scripts/optimize_lean_assets.py \
  --manifest data/book_assets_manifest.json \
  --src-dir book_assets \
  --out-dir book_assets_lean \
  --out-manifest data/book_assets_manifest_lean.json \
  --cover-quality 90
```

**Run static offline purity & fidelity verification:**
```bash
python scripts/verify_book.py \
  --html output/Book_Lean.html \
  --manifest data/book_assets_manifest_lean.json \
  --assets-dir book_assets_lean \
  --pages-dir data/book_pages
```

**Run Playwright headless Chromium visual & accessibility QA:**
```bash
python scripts/qa_browser.py \
  --html output/Book_Lean.html \
  --out-dir scratch/qa_shots \
  --check-tables --check-lightbox --check-search --check-toc
```

---

## License

Licensed under the [MIT License](./LICENSE).
