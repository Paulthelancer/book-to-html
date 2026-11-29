#!/usr/bin/env python3
"""
Portable Playwright Headless Chromium QA & Visual Screenshot Capture for Offline HTML Books.

Loads the compiled HTML via file:// URL and verifies:
  - Zero browser console errors, uncaught page errors, or external HTTP(S) requests
    on both Desktop (1440x900) and Mobile (375x812) via `page.on("request", ...)`.
  - Complete image decoding (zero broken images), KaTeX rendering (`.katex-error == 0`),
    zero raw LaTeX / stray `$$` leaks in visible DOM text, and zero horizontal overflow.
  - Optional interactive checks (`--check-toc`, `--check-search`, `--check-lightbox`,
    `--check-tables`):
      * TOC drawer navigation, desktop collapse focus handoff, mobile resize sync
      * Search combobox ARIA (`role="combobox"`, `aria-controls`, `aria-expanded`,
        `aria-activedescendant`, `aria-selected`, `/` shortcut, zero duplicate snippets)
      * Lightbox zoom modal, focus-trap (`Tab` / `Shift+Tab`), and focus restoration
      * Table horizontal/vertical overflow across breakpoints + filter bar if present
  - Captures Desktop (1440x900) screenshots across all configured `--themes` plus
    cover view and Mobile (375x812) screenshot into `--out-dir`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

DEFAULT_SHOT_DIR = Path("scratch/qa_shots")
DEFAULT_THEMES = ("sepia", "sage", "charcoal", "alabaster")


class QAResult:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.checks: dict[str, Any] = {}
        self.screenshots: list[tuple[str, str]] = []

    def fail(self, msg: str) -> None:
        self.failures.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    @property
    def ok(self) -> bool:
        return len(self.failures) == 0


def _discover_html(cwd: Path) -> Path | None:
    index_html = cwd / "index.html"
    if index_html.is_file():
        return index_html
    candidates = [
        p
        for p in sorted(cwd.glob("*.html"))
        if p.name.lower() != "book_reader_shell.html"
    ]
    if len(candidates) == 1:
        return candidates[0]
    return None


def _first_visible(page: Page, selectors: list[str]):
    for sel in selectors:
        loc = page.locator(sel)
        try:
            cnt = loc.count()
            for i in range(min(cnt, 5)):
                cand = loc.nth(i)
                if cand.is_visible():
                    return cand
        except Exception:
            continue
    return None


def _first_existing(page: Page, selectors: list[str]):
    for sel in selectors:
        loc = page.locator(sel)
        try:
            if loc.count() > 0:
                return loc.first
        except Exception:
            continue
    return None


def run_dom_and_katex_audit(page: Page, qa: QAResult) -> None:
    dom_stats = page.evaluate(
        """async () => {
            if (document.fonts && document.fonts.ready) {
                await document.fonts.ready;
            }
            const allImgs = Array.from(document.querySelectorAll('img'));
            const imgs = allImgs.filter(img => !(img.id === 'lightboxImg' && !img.getAttribute('src')));
            const lazyImgCount = imgs.filter(img => img.getAttribute('loading') === 'lazy').length;
            const prevY = window.scrollY;
            for (const img of imgs) {
                if (img.loading === 'lazy') img.loading = 'eager';
                if (!img.complete || img.naturalWidth === 0) {
                    img.scrollIntoView({ behavior: 'instant', block: 'center' });
                }
            }
            await Promise.all(imgs.map(img => (img.decode ? img.decode().catch(() => {}) : Promise.resolve())));
            window.scrollTo({ top: prevY, behavior: 'instant' });
            const brokenImgs = imgs
                .filter(img => !img.complete || img.naturalWidth === 0)
                .map(img => img.getAttribute('data-asset-id') || img.alt || img.src.slice(0, 60));

            const katexErrors = document.querySelectorAll('.katex-error').length;
            const katexEls = document.querySelectorAll('.katex');
            const msupsubEls = document.querySelectorAll('.katex .msupsub');
            let visibleMsupsub = 0;
            for (const el of msupsubEls) {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) visibleMsupsub++;
            }

            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            const rawLatexHits = [];
            const dollarHits = [];
            const rawCmdRe = /\\\\(?:frac|times|circ|text|sqrt|Delta|eta|alpha|beta|gamma|approx|leq|geq|cdot|div|pm)\\b/;
            const rawScriptRe = /(?:_|\\^)\\{[^{}\\n]{1,40}\\}/;
            let node;
            while ((node = walker.nextNode())) {
                const val = node.nodeValue || '';
                if (!val.trim()) continue;
                const el = node.parentElement;
                if (!el) continue;
                if (el.closest('script, style, code, pre, noscript, textarea, math, annotation, .katex-mathml')) continue;
                if (val.includes('$$')) dollarHits.push(val.trim().slice(0, 80));
                if (rawCmdRe.test(val) || rawScriptRe.test(val)) rawLatexHits.push(val.trim().slice(0, 80));
            }

            const loadedFonts = document.fonts ? Array.from(document.fonts).filter(f => f.status === 'loaded').map(f => f.family) : [];
            return {
                imgCount: imgs.length,
                lazyImgCount,
                brokenImgCount: brokenImgs.length,
                brokenImgs: brokenImgs.slice(0, 10),
                katexCount: katexEls.length,
                katexErrors,
                msupsubCount: msupsubEls.length,
                visibleMsupsub,
                rawLatexHits: rawLatexHits.slice(0, 8),
                dollarHits: dollarHits.slice(0, 8),
                overflowPx: document.documentElement.scrollWidth - window.innerWidth,
                loadedFontFamiliesCount: new Set(loadedFonts).size,
            };
        }"""
    )

    qa.checks["dom_audit"] = dom_stats
    if dom_stats["brokenImgCount"] > 0:
        qa.fail(f"Broken images in browser ({dom_stats['brokenImgCount']}): {dom_stats['brokenImgs']}")
    if dom_stats["imgCount"] == 0:
        qa.warn("Zero <img> elements found in browser DOM")
    if dom_stats["katexErrors"] > 0:
        qa.fail(f"Browser found {dom_stats['katexErrors']} .katex-error elements")
    if dom_stats["katexCount"] > 0 and dom_stats["msupsubCount"] > 0 and dom_stats["visibleMsupsub"] == 0:
        qa.fail("KaTeX .msupsub elements exist but none rendered with visible bounding box")
    if dom_stats["rawLatexHits"]:
        qa.fail(f"Raw LaTeX leaked in visible browser text: {dom_stats['rawLatexHits']}")
    if dom_stats["dollarHits"]:
        qa.fail(f"Unrendered $$ delimiters leaked in visible browser text: {dom_stats['dollarHits']}")
    if dom_stats["overflowPx"] > 2:
        qa.fail(f"Desktop horizontal overflow detected: +{dom_stats['overflowPx']}px")


def test_toc_navigation(page: Page, qa: QAResult) -> None:
    toc_toggle = _first_visible(
        page,
        [
            "#tocToggleBtn",
            "#toc-toggle",
            "[data-action='toggle-toc']",
            "button[aria-controls='tocDrawer']",
            "button:has-text('Contents')",
        ],
    )
    toc_links = page.locator("#tocNav a[href^='#'], nav a[href^='#'], aside a[href^='#']")
    link_count = toc_links.count()
    if link_count == 0:
        qa.fail("TOC drawer has 0 anchor links")
        return

    toggle_worked = False
    if toc_toggle:
        initially_collapsed = page.evaluate("document.body.classList.contains('toc-collapsed')")
        toc_toggle.click()
        page.wait_for_timeout(150)
        after_first_click = page.evaluate("document.body.classList.contains('toc-collapsed')")
        if after_first_click != initially_collapsed:
            toggle_worked = True
        if after_first_click:
            toc_toggle.click()
            page.wait_for_timeout(150)

    target_idx = min(2, link_count - 1)
    target_link = toc_links.nth(target_idx)
    before_y = page.evaluate("window.scrollY")
    target_href = target_link.get_attribute("href")
    target_link.click()
    page.wait_for_timeout(350)
    after_y = page.evaluate("window.scrollY")

    qa.checks["toc_test"] = {
        "link_count": link_count,
        "toggle_worked": toggle_worked,
        "clicked_href": target_href,
        "scroll_y_before": before_y,
        "scroll_y_after": after_y,
    }
    if not toggle_worked and toc_toggle:
        qa.fail("TOC drawer toggle button did not toggle drawer state")
    if after_y == before_y and target_href:
        exists = page.evaluate("(id) => !!document.getElementById(id)", target_href.lstrip("#"))
        if not exists:
            qa.fail(f"TOC click failed: target {target_href} missing")
        else:
            qa.warn(f"TOC click on {target_href} did not change scrollY (may already be in view)")


def test_toc_resize_and_focus(page: Page, qa: QAResult) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(150)

    if page.evaluate("document.body.classList.contains('toc-collapsed')"):
        edge_btn = _first_visible(page, ["#tocEdgeToggleBtn"])
        if edge_btn:
            edge_btn.click()
            page.wait_for_timeout(150)

    collapse_btn = _first_visible(page, ["#tocCollapseBtn"])
    if not collapse_btn:
        qa.warn("#tocCollapseBtn not present; skipping desktop/mobile resize focus check")
        return

    collapse_btn.click()
    page.wait_for_timeout(150)

    collapsed_state = page.evaluate(
        """() => ({
            collapsed: document.body.classList.contains('toc-collapsed'),
            activeId: document.activeElement ? document.activeElement.id : '',
            toggleAriaExpanded: document.getElementById('tocToggleBtn')?.getAttribute('aria-expanded') || '',
            edgeAriaExpanded: document.getElementById('tocEdgeToggleBtn')?.getAttribute('aria-expanded') || '',
        })"""
    )
    if not collapsed_state["collapsed"]:
        qa.fail("Clicking #tocCollapseBtn did not collapse desktop TOC")
    if collapsed_state["activeId"] != "tocEdgeToggleBtn":
        qa.fail(
            f"#tocCollapseBtn did not move focus to #tocEdgeToggleBtn (activeId={collapsed_state['activeId']!r})"
        )
    if collapsed_state["toggleAriaExpanded"] != "false" or collapsed_state["edgeAriaExpanded"] != "false":
        qa.fail(f"Collapsed TOC aria-expanded mismatch: {collapsed_state}")

    page.set_viewport_size({"width": 900, "height": 900})
    page.wait_for_timeout(200)
    mob_initial = page.evaluate(
        """() => ({
            mobileOpen: document.body.classList.contains('toc-mobile-open'),
            toggleAriaExpanded: document.getElementById('tocToggleBtn')?.getAttribute('aria-expanded') || '',
        })"""
    )
    if mob_initial["mobileOpen"] or mob_initial["toggleAriaExpanded"] != "false":
        qa.fail(f"TOC state at 900px invalid before opening mobile drawer: {mob_initial}")

    toc_toggle = _first_visible(page, ["#tocToggleBtn"])
    if toc_toggle:
        toc_toggle.click()
        page.wait_for_timeout(150)

    mob_opened = page.evaluate(
        """() => ({
            mobileOpen: document.body.classList.contains('toc-mobile-open'),
            toggleAriaExpanded: document.getElementById('tocToggleBtn')?.getAttribute('aria-expanded') || '',
            drawerAriaModal: document.getElementById('tocDrawer')?.getAttribute('aria-modal') || '',
        })"""
    )
    if not mob_opened["mobileOpen"] or mob_opened["toggleAriaExpanded"] != "true":
        qa.fail(f"Mobile TOC failed to open cleanly at 900px: {mob_opened}")

    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(200)
    reconciled = page.evaluate(
        """() => ({
            mobileOpen: document.body.classList.contains('toc-mobile-open'),
            collapsed: document.body.classList.contains('toc-collapsed'),
            toggleAriaExpanded: document.getElementById('tocToggleBtn')?.getAttribute('aria-expanded') || '',
            edgeAriaExpanded: document.getElementById('tocEdgeToggleBtn')?.getAttribute('aria-expanded') || '',
        })"""
    )
    expected_expanded = "false" if reconciled["collapsed"] else "true"
    if reconciled["mobileOpen"]:
        qa.fail("Stale 'toc-mobile-open' remained after resizing 900px -> 1440px")
    if reconciled["toggleAriaExpanded"] != expected_expanded or reconciled["edgeAriaExpanded"] != expected_expanded:
        qa.fail(f"ARIA expanded mismatch after resize 900px -> 1440px: {reconciled}")

    if reconciled["collapsed"]:
        edge_btn = _first_visible(page, ["#tocEdgeToggleBtn"])
        if edge_btn:
            edge_btn.click()
            page.wait_for_timeout(150)
    page.evaluate(
        """() => {
            try {
                for (let i = localStorage.length - 1; i >= 0; i--) {
                    const k = localStorage.key(i);
                    if (k && k.endsWith('_toc_collapsed')) localStorage.removeItem(k);
                }
            } catch (e) {}
        }"""
    )

    qa.checks["toc_resize_and_focus"] = {
        "collapse_moved_focus_to_edge_btn": collapsed_state["activeId"] == "tocEdgeToggleBtn",
        "mobile_900_opened": mob_opened,
        "reconciled_1440": reconciled,
    }


def _pick_search_query(page: Page, explicit_query: str | None) -> str:
    if explicit_query and explicit_query.strip():
        return explicit_query.strip()
    picked = page.evaluate(
        """() => {
            const root = document.querySelector('.book-paper, main, article') || document.body;
            const text = (root.innerText || '').slice(0, 40000);
            const counts = new Map();
            const stop = new Set(['which', 'their', 'there', 'these', 'those', 'where', 'about', 'would', 'could', 'should', 'other', 'section', 'chapter', 'figure', 'table']);
            for (const m of text.matchAll(/\\b[a-zA-Z]{5,14}\\b/g)) {
                const w = m[0].toLowerCase();
                if (stop.has(w)) continue;
                counts.set(w, (counts.get(w) || 0) + 1);
            }
            let best = '';
            let bestCount = 0;
            for (const [w, c] of counts.entries()) {
                if (c > bestCount && c >= 2) {
                    best = w;
                    bestCount = c;
                }
            }
            return best || 'chapter';
        }"""
    )
    return str(picked)


def test_search_shortcut(page: Page, qa: QAResult, explicit_query: str | None = None) -> None:
    page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    search_input = _first_visible(
        page,
        [
            "#bookSearchInput",
            "#search-input",
            "input[type='search']",
            "input[placeholder*='Search' i]",
        ],
    )
    if not search_input:
        qa.fail("Search input not found or not visible")
        return

    initial_aria = search_input.evaluate(
        """el => ({
            role: el.getAttribute('role') || '',
            ariaExpanded: el.getAttribute('aria-expanded') || '',
            ariaControls: el.getAttribute('aria-controls') || '',
            ariaActiveDescendant: el.getAttribute('aria-activedescendant') || '',
        })"""
    )
    if initial_aria["role"] != "combobox":
        qa.fail(f"Search input role expected 'combobox', got {initial_aria['role']!r}")
    if initial_aria["ariaControls"] != "searchResultsPanel":
        qa.fail(f"Search input aria-controls expected 'searchResultsPanel', got {initial_aria['ariaControls']!r}")
    if initial_aria["ariaExpanded"] != "false":
        qa.fail(f"Search input initial aria-expanded expected 'false', got {initial_aria['ariaExpanded']!r}")

    page.keyboard.press("/")
    page.wait_for_timeout(150)

    focused_id = page.evaluate("() => document.activeElement ? document.activeElement.id : ''")
    focused_is_input = page.evaluate(
        "() => { const a = document.activeElement; return !!a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA'); }"
    )
    if not focused_is_input:
        qa.fail(f"Pressing '/' did not focus the search input (activeElement id={focused_id!r})")
        search_input.click()

    query = _pick_search_query(page, explicit_query)
    search_input.fill(query)
    page.wait_for_timeout(250)

    open_expanded = search_input.get_attribute("aria-expanded")
    if open_expanded != "true":
        qa.fail(f"Search input aria-expanded expected 'true' when results open, got {open_expanded!r}")

    results = page.locator(
        "#searchResultsPanel .search-result-item, #search-results a, .search-results a, .search-result-item"
    )
    res_count = results.count()

    item_meta = page.evaluate(
        """() => {
            const items = Array.from(document.querySelectorAll('#searchResultsPanel .search-result-item'));
            return items.map(it => ({
                id: it.id || '',
                ariaSelected: it.getAttribute('aria-selected') || '',
                head: (it.querySelector('.search-result-head')?.innerText || '').replace(/\\s+/g, ' ').trim(),
                snippet: (it.querySelector('.search-result-snippet')?.innerText || '').replace(/\\s+/g, ' ').trim(),
            }));
        }"""
    )
    seen_pairs: set[tuple[str, str]] = set()
    duplicate_snippets: list[str] = []
    missing_ids = [idx for idx, m in enumerate(item_meta) if not m["id"]]
    missing_aria_selected = [idx for idx, m in enumerate(item_meta) if m["ariaSelected"] not in ("true", "false")]
    for m in item_meta:
        key = (m["head"], m["snippet"])
        if key in seen_pairs:
            duplicate_snippets.append(f"{m['head']} :: {m['snippet'][:60]}")
        seen_pairs.add(key)

    if missing_ids:
        qa.fail(f"Search result items missing unique id: indices {missing_ids[:5]}")
    if missing_aria_selected:
        qa.fail(f"Search result items missing aria-selected: indices {missing_aria_selected[:5]}")
    if duplicate_snippets:
        qa.fail(f"Search returned duplicate snippet entries ({len(duplicate_snippets)}): {duplicate_snippets[:5]}")

    active_desc_1 = ""
    active_desc_2 = ""
    aria_selected_synced = False
    if res_count > 0:
        search_input.press("ArrowDown")
        page.wait_for_timeout(80)
        active_desc_1 = search_input.get_attribute("aria-activedescendant") or ""
        nav_state_1 = page.evaluate(
            """() => Array.from(document.querySelectorAll('#searchResultsPanel .search-result-item')).map(it => ({
                id: it.id || '',
                sel: it.getAttribute('aria-selected') || ''
            }))"""
        )
        if (
            not active_desc_1
            or not nav_state_1
            or active_desc_1 != nav_state_1[0]["id"]
            or nav_state_1[0]["sel"] != "true"
        ):
            qa.fail(
                f"ArrowDown #1 failed aria-activedescendant/aria-selected sync: active={active_desc_1!r}, first={nav_state_1[:1]}"
            )
        else:
            aria_selected_synced = True

        if res_count >= 2:
            search_input.press("ArrowDown")
            page.wait_for_timeout(80)
            active_desc_2 = search_input.get_attribute("aria-activedescendant") or ""
            nav_state_2 = page.evaluate(
                """() => Array.from(document.querySelectorAll('#searchResultsPanel .search-result-item')).map(it => ({
                    id: it.id || '',
                    sel: it.getAttribute('aria-selected') || ''
                }))"""
            )
            if (
                active_desc_2 != nav_state_2[1]["id"]
                or nav_state_2[1]["sel"] != "true"
                or nav_state_2[0]["sel"] != "false"
            ):
                qa.fail(
                    f"ArrowDown #2 failed aria-activedescendant/aria-selected sync: active={active_desc_2!r}, items={nav_state_2[:2]}"
                )
                aria_selected_synced = False

    if res_count == 0:
        qa.fail(f"Search for {query!r} returned 0 result items")
    else:
        first_res = results.first
        if first_res.is_visible():
            first_res.click()
            page.wait_for_timeout(250)

    clear_btn = _first_visible(page, ["#bookSearchClear"])
    if clear_btn:
        clear_btn.click()
    else:
        search_input.fill("")
    page.keyboard.press("Escape")
    page.wait_for_timeout(120)

    closed_expanded = search_input.get_attribute("aria-expanded")
    closed_active = search_input.get_attribute("aria-activedescendant") or ""
    if closed_expanded != "false" or closed_active != "":
        qa.fail(
            f"Search close did not reset ARIA: aria-expanded={closed_expanded!r}, aria-activedescendant={closed_active!r}"
        )

    qa.checks["search_test"] = {
        "slash_focused": focused_is_input,
        "combobox_role": initial_aria["role"],
        "aria_controls": initial_aria["ariaControls"],
        "aria_expanded_open": open_expanded,
        "aria_expanded_closed": closed_expanded,
        "aria_activedescendant_nav": [active_desc_1, active_desc_2],
        "aria_selected_synced": aria_selected_synced,
        "duplicate_snippets_count": len(duplicate_snippets),
        "query": query,
        "results_count": res_count,
    }


def test_font_size_controls(page: Page, qa: QAResult) -> None:
    prose_selector = ".book-paper p, main p, article p"
    get_fs = f"() => {{ const p = document.querySelector({json.dumps(prose_selector)}) || document.body; return parseFloat(getComputedStyle(p).fontSize); }}"
    base_fs = page.evaluate(get_fs)

    inc_btn = _first_visible(page, ["#fontIncBtn", "button:has-text('A+')", "[data-font='inc']"])
    dec_btn = _first_visible(page, ["#fontDecBtn", "button:has-text('A-')", "[data-font='dec']"])
    reset_btn = _first_visible(page, ["#fontResetBtn", "button:text-is('A')", "[data-font='reset']"])

    if not inc_btn or not dec_btn:
        qa.warn("Font size controls (A+ / A-) not found")
        return

    inc_btn.click()
    page.wait_for_timeout(120)
    up_fs = page.evaluate(get_fs)

    if reset_btn:
        reset_btn.click()
    else:
        dec_btn.click()
    page.wait_for_timeout(120)
    restored_fs = page.evaluate(get_fs)

    qa.checks["font_size_test"] = {
        "base_px": base_fs,
        "after_inc_px": up_fs,
        "after_reset_px": restored_fs,
    }
    if up_fs <= base_fs:
        qa.fail(f"Clicking A+ did not increase font size ({base_fs}px -> {up_fs}px)")


def test_lightbox_zoom(page: Page, qa: QAResult) -> None:
    fig_img = _first_existing(
        page,
        [
            "figure.book-figure img",
            ".book-figure img",
            "figure img",
            "img[data-asset-id]",
        ],
    )
    if not fig_img:
        qa.warn("No figure image found; skipping lightbox zoom check")
        return

    fig_img.scroll_into_view_if_needed()
    page.wait_for_timeout(120)
    trigger_attrs = fig_img.evaluate(
        """el => {
            window.__qaLightboxTrigger = el;
            el.focus();
            return {
                role: el.getAttribute('role') || '',
                tabindex: el.getAttribute('tabindex') || '',
                ariaHaspopup: el.getAttribute('aria-haspopup') || '',
                ariaLabel: el.getAttribute('aria-label') || '',
            };
        }"""
    )
    fig_img.click()
    page.wait_for_timeout(200)

    modal_img = _first_visible(
        page,
        [
            "#figureLightbox.open #lightboxImg",
            "#lightbox img",
            ".lightbox-backdrop.open img",
            "[role='dialog'] img",
        ],
    )
    opened = modal_img is not None
    nat_w = 0
    focus_moved_in = False
    focus_trapped = False
    if modal_img:
        nat_w = modal_img.evaluate("el => el.naturalWidth")
        focus_moved_in = page.evaluate(
            "() => !!document.activeElement && !!document.activeElement.closest('#figureLightbox, [role=\"dialog\"]')"
        )
        trap_steps: list[bool] = []
        for _ in range(6):
            page.keyboard.press("Tab")
            page.wait_for_timeout(40)
            trap_steps.append(
                page.evaluate(
                    "() => !!document.activeElement && !!document.activeElement.closest('#figureLightbox, [role=\"dialog\"]')"
                )
            )
        for _ in range(2):
            page.keyboard.press("Shift+Tab")
            page.wait_for_timeout(40)
            trap_steps.append(
                page.evaluate(
                    "() => !!document.activeElement && !!document.activeElement.closest('#figureLightbox, [role=\"dialog\"]')"
                )
            )
        focus_trapped = all(trap_steps)

        zoom_btn = _first_visible(page, ["#lightboxZoomBtn"])
        if zoom_btn:
            zoom_btn.click()
            page.wait_for_timeout(100)

    close_btn = _first_visible(
        page,
        [
            "#lightboxCloseBtn",
            "#figureLightbox button[aria-label*='Close' i]",
            "[role='dialog'] button[aria-label*='Close' i]",
        ],
    )
    if close_btn:
        close_btn.click()
    else:
        page.keyboard.press("Escape")
    page.wait_for_timeout(150)

    still_open = _first_visible(page, ["#figureLightbox.open #lightboxImg", ".lightbox-backdrop.open img"])
    focus_restored = page.evaluate("() => document.activeElement === window.__qaLightboxTrigger")

    qa.checks["lightbox_test"] = {
        "opened": opened,
        "modal_img_natural_width": nat_w,
        "trigger_attrs": trigger_attrs,
        "focus_moved_into_lightbox": focus_moved_in,
        "tab_focus_trapped": focus_trapped,
        "focus_restored_to_trigger": focus_restored,
        "closed_cleanly": still_open is None,
    }
    if not opened or nat_w <= 0:
        qa.fail("Lightbox modal did not open with a valid zoomed image")
    if not focus_moved_in:
        qa.fail("Lightbox open did not move focus inside modal")
    if not focus_trapped:
        qa.fail("Tab / Shift+Tab escaped lightbox focus trap")
    if not focus_restored:
        qa.fail("Closing lightbox did not restore focus to trigger <img>")
    if still_open is not None:
        qa.fail("Lightbox modal did not close after clicking close/Escape")


def test_tables_and_filters(page: Page, qa: QAResult) -> None:
    table_info = page.evaluate(
        """() => {
            const tables = Array.from(document.querySelectorAll('table'));
            const wraps = Array.from(document.querySelectorAll('.table-wrap, .steam-table-wrap, #unified-steam-table'));
            return { tableCount: tables.length, wrapCount: wraps.length };
        }"""
    )
    if table_info["tableCount"] == 0:
        qa.checks["tables_test"] = {"table_count": 0}
        return

    viewport_checks: dict[str, dict[str, Any]] = {}
    for w in (1440, 1280, 1090, 960, 768):
        page.set_viewport_size({"width": w, "height": 900})
        page.wait_for_timeout(120)
        ov = page.evaluate(
            """() => {
                const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
                const wraps = Array.from(document.querySelectorAll('.table-wrap, .steam-table-wrap, #unified-steam-table'));
                let maxWrapV = 0;
                let maxWrapH = 0;
                for (const el of wraps) {
                    const vh = el.scrollHeight - el.clientHeight;
                    const wh = el.scrollWidth - el.clientWidth;
                    if (vh > maxWrapV) maxWrapV = vh;
                    if (wh > maxWrapH) maxWrapH = wh;
                }
                return { doc_h_overflow: docOverflow, max_wrap_v_overflow: maxWrapV, max_wrap_h_overflow: maxWrapH };
            }"""
        )
        viewport_checks[str(w)] = ov
        if ov["doc_h_overflow"] > 2:
            qa.fail(f"Table viewport {w}px caused document horizontal overflow: +{ov['doc_h_overflow']}px")
        if ov["max_wrap_v_overflow"] > 2:
            qa.fail(f"Table wrapper at {w}px has vertical scroll overflow: +{ov['max_wrap_v_overflow']}px")

    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(120)

    # Test filterable table if #unified-steam-table + #steamTableFilter exist
    filter_stats: dict[str, Any] | None = None
    wrap = page.locator("#unified-steam-table")
    filter_input = page.locator("#steamTableFilter")
    if wrap.count() > 0 and filter_input.count() > 0:
        wrap.first.scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        probe = page.evaluate(
            """() => {
                const w = document.getElementById('unified-steam-table');
                const rows = Array.from(w.querySelectorAll('tbody tr:not(.steam-page-divider)'));
                const firstCell = rows[0]?.querySelector('td')?.textContent?.trim() || '';
                return { totalRows: rows.length, sampleQuery: firstCell };
            }"""
        )
        if probe["totalRows"] > 1 and probe["sampleQuery"]:
            filter_input.first.fill(probe["sampleQuery"])
            page.wait_for_timeout(120)
            after_filter = page.evaluate(
                """() => {
                    const w = document.getElementById('unified-steam-table');
                    const rows = Array.from(w.querySelectorAll('tbody tr:not(.steam-page-divider)'));
                    const dividers = Array.from(w.querySelectorAll('tbody tr.steam-page-divider'));
                    return {
                        visibleData: rows.filter(r => !r.hidden && getComputedStyle(r).display !== 'none').length,
                        visibleDividers: dividers.filter(r => !r.hidden && getComputedStyle(r).display !== 'none').length,
                    };
                }"""
            )
            if after_filter["visibleData"] < 1 or after_filter["visibleData"] >= probe["totalRows"]:
                qa.fail(f"#steamTableFilter query {probe['sampleQuery']!r} unexpected count: {after_filter}")
            if after_filter["visibleDividers"] != 0:
                qa.fail(f"Expected 0 visible .steam-page-divider rows during filter, got {after_filter['visibleDividers']}")
            filter_input.first.fill("")
            page.wait_for_timeout(120)
            restored = page.evaluate(
                """() => Array.from(document.querySelectorAll('#unified-steam-table tbody tr:not(.steam-page-divider)'))
                    .filter(r => !r.hidden && getComputedStyle(r).display !== 'none').length"""
            )
            if restored != probe["totalRows"]:
                qa.fail(f"Clearing #steamTableFilter did not restore {probe['totalRows']} rows (got {restored})")
            filter_stats = {"total_rows": probe["totalRows"], "query": probe["sampleQuery"], "after_filter": after_filter, "restored_rows": restored}

    qa.checks["tables_test"] = {
        "table_count": table_info["tableCount"],
        "wrap_count": table_info["wrapCount"],
        "viewport_overflows": viewport_checks,
        "filter_test": filter_stats,
    }


def test_optional_model_answers(page: Page, qa: QAResult) -> None:
    toggle = _first_existing(page, ["details.model-answer > summary", ".model-answer-toggle"])
    if not toggle:
        return
    toggle.scroll_into_view_if_needed()
    page.wait_for_timeout(100)
    toggle.click()
    page.wait_for_timeout(120)
    is_open = toggle.evaluate(
        """el => {
            const det = el.closest('details');
            if (det) return !!det.open;
            return el.getAttribute('aria-expanded') === 'true';
        }"""
    )
    toggle.click()
    page.wait_for_timeout(80)
    qa.checks["model_answer_toggle"] = {"expanded_on_click": is_open}
    if not is_open:
        qa.fail("Model Answer toggle did not reveal answer content on click")


def switch_theme(page: Page, theme: str) -> tuple[bool, str]:
    btn = _first_visible(
        page,
        [
            f"#themePills button[data-theme='{theme}']",
            f".theme-pill-btn[data-theme='{theme}']",
            f"button[data-theme='{theme}']",
        ],
    )
    if btn:
        btn.click()
        page.wait_for_timeout(180)
    else:
        page.evaluate("(t) => { document.documentElement.setAttribute('data-theme', t); }", theme)
        page.wait_for_timeout(150)

    applied = page.evaluate("() => document.documentElement.getAttribute('data-theme') || ''")
    return (btn is not None and applied.lower() == theme.lower()), applied


def scroll_to_showcase_page(page: Page) -> None:
    page.evaluate(
        """async () => {
            const candidates = Array.from(document.querySelectorAll('.katex-display, figure.book-figure, figure, h2, h1'));
            for (const el of candidates) {
                const section = el.closest('[data-pdf-page], section, article');
                const hasKatex = section ? section.querySelector('.katex') : document.querySelector('.katex');
                const hasFig = section ? section.querySelector('figure img') : null;
                if (hasKatex && hasFig) {
                    const y = Math.max(0, el.getBoundingClientRect().top + window.scrollY - 140);
                    window.scrollTo({ top: y, behavior: 'instant' });
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                    return;
                }
            }
            const firstAnchor = document.querySelector('.katex-display, .katex, figure img, .book-paper p');
            if (firstAnchor) {
                const y = Math.max(0, firstAnchor.getBoundingClientRect().top + window.scrollY - 160);
                window.scrollTo({ top: y, behavior: 'instant' });
            } else {
                window.scrollTo({ top: 400, behavior: 'instant' });
            }
            await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        }"""
    )
    page.wait_for_timeout(300)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Portable Playwright Browser QA & Screenshot Capture for Offline HTML Books."
    )
    parser.add_argument(
        "--html",
        default=None,
        help="Path to compiled HTML (auto-discovers single *.html in cwd if omitted)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_SHOT_DIR,
        help="Directory to save QA screenshots (default: scratch/qa_shots)",
    )
    parser.add_argument(
        "--themes",
        default=",".join(DEFAULT_THEMES),
        help="Comma-separated themes to test and screenshot (default: sepia,sage,charcoal,alabaster)",
    )
    parser.add_argument(
        "--check-tables",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Check table overflow across viewports and filter bar if present (default: enabled)",
    )
    parser.add_argument(
        "--check-lightbox",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Check figure lightbox zoom, focus-trap, and focus restoration (default: enabled)",
    )
    parser.add_argument(
        "--check-search",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Check Search combobox ARIA, '/' shortcut, and result deduplication (default: enabled)",
    )
    parser.add_argument(
        "--check-toc",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Check TOC navigation, collapse focus handoff, and mobile resize sync (default: enabled)",
    )
    parser.add_argument(
        "--search-query",
        default=None,
        help="Optional search query for --check-search (default: auto-picked from book text)",
    )
    parser.add_argument("--json-report", default=None, help="Optional path for JSON QA report")
    args = parser.parse_args(argv)

    html_path = Path(args.html).resolve() if args.html else _discover_html(Path.cwd())
    if not html_path or not html_path.is_file():
        print(
            f"ERROR: Compiled HTML file not found ({args.html or 'auto-discovery in cwd'}). Pass --html <path>.",
            file=sys.stderr,
        )
        return 1

    themes = [t.strip() for t in args.themes.split(",") if t.strip()]
    if not themes:
        themes = list(DEFAULT_THEMES)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    qa = QAResult()
    console_errors: list[str] = []
    page_errors: list[str] = []
    network_external: list[str] = []
    mobile_network_external: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page = context.new_page()

        def on_console(msg) -> None:
            if msg.type == "error":
                console_errors.append(msg.text)

        def on_pageerror(err) -> None:
            page_errors.append(str(err))

        def on_desktop_request(req) -> None:
            if req.url.startswith(("http://", "https://")):
                network_external.append(req.url)

        def on_mobile_request(req) -> None:
            if req.url.startswith(("http://", "https://")):
                mobile_network_external.append(req.url)

        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        page.on("request", on_desktop_request)

        page.goto(html_path.as_uri(), wait_until="load", timeout=60000)
        page.wait_for_timeout(400)

        run_dom_and_katex_audit(page, qa)

        if args.check_toc:
            test_toc_navigation(page, qa)
            test_toc_resize_and_focus(page, qa)
        if args.check_search:
            test_search_shortcut(page, qa, explicit_query=args.search_query)
        test_font_size_controls(page, qa)
        if args.check_lightbox:
            test_lightbox_zoom(page, qa)
        if args.check_tables:
            test_tables_and_filters(page, qa)
        test_optional_model_answers(page, qa)

        # Capture Desktop (1440x900) screenshots across requested themes
        page.evaluate(
            "document.querySelectorAll('.toast, .reader-toast, #toast').forEach(t => { t.style.display = 'none'; });"
        )
        scroll_to_showcase_page(page)
        theme_results: dict[str, str] = {}
        for theme in themes:
            btn_ok, applied = switch_theme(page, theme)
            theme_results[theme] = applied
            if not btn_ok:
                qa.fail(f"Theme switcher button for '{theme}' missing or failed (applied='{applied}')")
            shot_path = out_dir / f"qa_desktop_{theme}.png"
            page.screenshot(path=str(shot_path), full_page=False)
            qa.screenshots.append((str(shot_path), f"Desktop 1440x900 {theme} theme showcase"))

        primary_theme = themes[0]
        switch_theme(page, primary_theme)
        page.evaluate(
            """async () => {
                document.querySelectorAll('.toast, .reader-toast').forEach(t => { t.style.display = 'none'; });
                window.scrollTo({ top: 0, behavior: 'instant' });
                await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
            }"""
        )
        page.wait_for_timeout(250)
        cover_shot = out_dir / f"qa_desktop_cover_{primary_theme}.png"
        page.screenshot(path=str(cover_shot), full_page=False)
        qa.screenshots.append((str(cover_shot), f"Desktop 1440x900 {primary_theme} top/cover view"))
        qa.checks["themes"] = theme_results

        # Mobile (375x812) offline request check, overflow check, and screenshot
        mob_ctx = browser.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2)
        mob_page = mob_ctx.new_page()
        mob_page.on("console", on_console)
        mob_page.on("pageerror", on_pageerror)
        mob_page.on("request", on_mobile_request)
        mob_page.goto(html_path.as_uri(), wait_until="load", timeout=60000)
        mob_page.wait_for_timeout(300)
        switch_theme(mob_page, primary_theme)
        scroll_to_showcase_page(mob_page)
        mob_overflow = mob_page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        qa.checks["mobile_overflow_px"] = mob_overflow
        if mob_overflow > 2:
            qa.fail(f"Mobile (375px) horizontal overflow detected: +{mob_overflow}px")
        mob_shot = out_dir / f"qa_mobile_{primary_theme}.png"
        mob_page.screenshot(path=str(mob_shot), full_page=False)
        qa.screenshots.append((str(mob_shot), f"Mobile 375x812 {primary_theme} responsive layout"))

        mob_ctx.close()
        context.close()
        browser.close()

    all_external = network_external + mobile_network_external
    if console_errors:
        qa.fail(f"Browser console errors ({len(console_errors)}): {console_errors[:8]}")
    if page_errors:
        qa.fail(f"Browser uncaught page errors ({len(page_errors)}): {page_errors[:8]}")
    if all_external:
        qa.fail(f"External network requests fired ({len(all_external)}): {all_external[:8]}")

    qa.checks["console_errors"] = len(console_errors)
    qa.checks["page_errors"] = len(page_errors)
    qa.checks["desktop_external_requests"] = len(network_external)
    qa.checks["mobile_external_requests"] = len(mobile_network_external)

    report = {
        "status": "PASS" if qa.ok else "FAIL",
        "html": str(html_path),
        "checks": qa.checks,
        "screenshots": [{"path": p, "description": d} for p, d in qa.screenshots],
        "warnings": qa.warnings,
        "failures": qa.failures,
    }
    if args.json_report:
        out_json = Path(args.json_report)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=" * 72)
    print(f"PLAYWRIGHT BROWSER QA: {report['status']}")
    print("=" * 72)
    print(json.dumps(qa.checks, indent=2))
    print("\nSCREENSHOTS:")
    for p, d in qa.screenshots:
        print(f"  Screenshot: {p} | {d}")
    if qa.warnings:
        print("\nWARNINGS:")
        for w in qa.warnings:
            print(f"  [WARN] {w}")
    if qa.failures:
        print("\nFAILURES:")
        for f in qa.failures:
            print(f"  [FAIL] {f}")
    print("=" * 72)
    return 0 if qa.ok else 1


if __name__ == "__main__":
    sys.exit(main())
