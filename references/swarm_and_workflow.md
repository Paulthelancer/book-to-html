# Swarm Orchestration, `run_workflow` & Pitfalls Reference

Use this guide when executing a large PDF-to-HTML book build (20+ pages) with an Antigravity Swarm + `run_workflow` pipeline.

---

## 1. Apex Swarm Roster & Disjoint Ownership Matrix

Keep file ownership strictly disjoint so parallel workers never overwrite each other.

| Swarm Role | Primary Responsibility | Exclusive Write Scope (`YOU OWN ONLY`) | Never Touch |
| :--- | :--- | :--- | :--- |
| **`archivist`** | Pre-flight PDF triage, 200-DPI page renders, 250-DPI figure/cover crops, manifest creation | `scripts/book_build/extract_book_assets.py`, `scratch/book_pages/`, `book_assets/`, `data/book_assets_manifest.json` | `DESIGN.md`, `templates/`, `data/book_pages/`, `*.html` |
| **`typographer`** | `DESIGN.md` tokens, HTML reader shell, offline KaTeX compiler wrapper | `DESIGN.md`, `templates/book_reader_shell.html`, `scripts/book_build/render_katex.mjs` | `book_assets/`, `data/`, `compile_book_html.py`, `*.html` |
| **`workflow-lead`** | Author & dry-run `transcribe_workflow.py` (schema, deterministic gates, adversarial prompts) | `scripts/book_build/transcribe_workflow.py` | `book_assets/`, `templates/`, `compile_book_html.py`, `*.html` |
| **`coordinator`** | Launches `run_workflow` (`type_name="self"`), resolves blockers/recitation filters, gates handoffs | Swarm coordination & `run_workflow` execution | Avoid direct edits inside worker-owned files |
| **`book-compiler`** | Compiles Full + Lean editions, runs `optimize_lean_assets.py`, preserves errata & interactive drawers | `scripts/book_build/compile_book_html.py`, `scripts/book_build/optimize_lean_assets.py`, `book_assets_lean/`, `data/book_assets_manifest_lean.json`, output `.html` | `templates/`, `data/book_pages/*.json`, `verify_book.py`, `qa_browser.py` |
| **`qa-auditor`** | Static `verify_book.py`, Playwright `qa_browser.py`, visual screenshot inspection (`read_file`) | `scripts/book_build/verify_book.py`, `scripts/book_build/qa_browser.py`, `scratch/qa_shots*/` | `data/`, `templates/`, `compile_book_html.py`, `*.html` |
| **`monitor`** | Stall detection using `swarm_monitor` skill; wakes Coordinator only on genuine stalls | Read-only board status | Any project files |

### Optional Post-Build Polish Micro-Swarm
When visual QA uncovers structural inconsistencies across transcribed pages (e.g., mixed MCQ formatting across exam pages):
- **`auditor-q`**: Normalizes specific `data/book_pages/pNNN.json` exam/assessment schemas and re-validates KaTeX.
- **`shell-polish`**: Adds uniform CSS classes (e.g., `.exam-question`, `.exam-qnum`, `.mcq-options`, `.mcq-opt-key`) in `templates/book_reader_shell.html`.
- **`compiler-polish`**: Updates `compile_book_html.py` block rendering and recompiles Full + Lean editions, then hands off to `@qa-auditor`.

---

## 2. `run_workflow` Batching & Escaping Rules

1. **Right-Sized Parallel Batches**:
   - **Prose + standard figures**: `2–3` pages per transcription agent (`chunk_pages(pages, 3)`).
   - **Dense numeric tables (e.g., Steam Tables, reference charts)**: `1` page per agent (`chunk_pages(pages, 1)`) to eliminate row skips or digit drift.
   - **Repair pass**: `1–2` pages per agent, passing exact validation errors from Pass 1.
   - **Adversarial verification pass**: `5–8` pages per auditor for prose, capped at `3` pages per auditor for dense tables.

2. **Deterministic Pre-Gate Inside `transcribe_workflow.py`**:
   Before declaring transcription done, validate every `pNNN.json` programmatically:
   - `BAD_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")` — catches unescaped `\f` (`\frac`), `\t` (`\times`, `\text`), `\b` inside JSON.
   - `RAW_LATEX_LEAK_RE` — catches `\frac`, `\times`, `\circ`, `\text`, `\approx`, `\leq`, `\geq`, `\Delta`, `\eta` outside `$...$`.
   - Unmatched `$` scanner — catches unescaped currency `$` outside math (must be `\$` if literal).
   - Batch KaTeX check via `render_katex.mjs --batch-json` (`throwOnError: true, strict: "warn"`).
   - Domain numeric invariants (e.g., Steam Table `|(h_f + h_{fg}) - h_g| <= 0.25` and monotonic pressure/temperature).
   - Manifest coverage check — confirms every expected `asset_id` is referenced (accounting for masthead logos or split composite figures like `fig_final_q25_a..d`).

3. **Recitation-Filter Fallback Protocol**:
   If a page triggers an upstream recitation/content filter during `run_workflow`:
   1. Let the remaining parallel batches complete cleanly (do not abort the whole workflow).
   2. Re-run `run_workflow` with `args={"pages": [blocked_page], "skip_adversarial": True}` using a structured visual-extraction framing (or split top/bottom halves of `page_NNN.png`).
   3. If still blocked, notify the user with the exact PDF page number and wait for user-supplied text or approval before proceeding to Phase 4. Never fabricate or paraphrase unverified textbook pages.

---

## 3. Hard-Won Technical Pitfalls

| Pitfall | Root Cause | Exact Prevention / Fix |
| :--- | :--- | :--- |
| **`run_workflow` fails or is unavailable inside swarm worker** | Swarm workers should not orchestrate `run_workflow` (`type_name="self"` runs in the primary Coordinator session). | Have `workflow-lead` write and syntax-check `transcribe_workflow.py`, then post `[done] [go]` to `@coordinator` to invoke `run_workflow`. |
| **PowerShell `&&` syntax error** | Windows PowerShell 5.1 rejects `cmd1 && cmd2` as an invalid token. | Use `;` with `$LASTEXITCODE` checks (`python a.py; if ($LASTEXITCODE -eq 0) { python b.py }`) or separate commands. |
| **Python f-string corrupting LaTeX braces** | Writing `f"... $h_{fg}$ ..."` raises `NameError: name 'fg' is not defined` or eats braces. | Double all literal braces inside Python f-strings: `$h_{{fg}}$`, `$100^\\circ\\text{{C}}$`, `$\\frac{{a}}{{b}}$`. |
| **`position: sticky` stops working on TOC or table headers** | Any ancestor with `overflow: hidden` or `overflow-x: hidden` disables `position: sticky`. | Use `overflow-x: clip` on `.book-layout` / page wrappers (keep `overflow-x: auto` only inside `.table-wrap`). |
| **Sticky TOC or `#anchor` overlaps wrapped mobile topbar** | Fixed `--topbar-height` (e.g., `58px`) breaks when controls wrap onto 2 lines on narrow viewports. | Attach a `ResizeObserver` on `.reader-topbar` that writes `--topbar-actual-height` dynamically, and base `top`, `height`, and `scroll-margin-top` on `var(--topbar-actual-height)`. |
| **Docked TOC toggle desyncs on window resize** | Desktop (`>= 1080px`) uses collapsed class `.toc-collapsed`, while mobile (`<= 1079px`) uses `.toc-mobile-open`. | Sync state on `matchMedia('(min-width: 1080px)')` change events and update `aria-expanded` / `aria-label` consistently. |
| **Model Answer drawer absorbs repeated page headers** | Pages like `ANSWERS` carry repeated running headers (`"Steam Utilisation Course"`, `"ANSWERS"`) that look like content blocks. | Filter repeated running headers inside `build_model_answer_index()` before attaching inline drawers. |
| **Lazy `<img>` reports `naturalWidth === 0` in Playwright** | `loading="lazy"` defers off-screen Data URI decoding until scrolled into view. | Force `img.loading = 'eager'` + `await img.decode()` inside `qa_browser.py` before asserting all images loaded cleanly. |
