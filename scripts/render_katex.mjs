#!/usr/bin/env node
/**
 * Offline KaTeX Pre-Renderer & Font-Embedding CSS Builder (Portable Skill Edition)
 *
 * Resolves the local KaTeX distribution in order:
 *   1. Explicit `--katex-dir <path>` CLI flag (or `{ katexDir }` JS option)
 *   2. `KATEX_DIR` environment variable
 *   3. Local `./assets/katex` directory relative to current working directory
 *
 * Module exports:
 *   - resolveKatexDir(explicitDir)
 *   - buildOfflineKatexCss({ katexDir })
 *   - renderLatex(latex, displayMode, options)
 *   - renderMathInText(input, options)
 *   - renderMathInHtml(html, options)
 *
 * CLI usage:
 *   node render_katex.mjs --css [--katex-dir path] [--out file.css]
 *   node render_katex.mjs --expr "h_f + h_{fg} = h_g" [--display] [--katex-dir path]
 *   node render_katex.mjs --render-text [--html] [--in file] [--out file] [--katex-dir path]
 *   node render_katex.mjs --batch-json [--katex-dir path]   (JSON via stdin)
 *   node render_katex.mjs --test [--katex-dir path]         (runs self-verification suite)
 */

import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const require = createRequire(import.meta.url);
const katexCache = new Map();

/**
 * Resolves the KaTeX distribution directory from explicit arg, KATEX_DIR env var,
 * ./assets/katex, or ./node_modules/katex/dist (automatically descending into /dist).
 */
export function resolveKatexDir(explicitDir) {
  const pickDir = (candidate) => {
    const resolved = path.resolve(candidate);
    if (
      !fs.existsSync(path.join(resolved, 'katex.min.js')) &&
      !fs.existsSync(path.join(resolved, 'katex.js')) &&
      fs.existsSync(path.join(resolved, 'dist', 'katex.min.js'))
    ) {
      return path.join(resolved, 'dist');
    }
    return resolved;
  };
  if (typeof explicitDir === 'string' && explicitDir.trim()) {
    return pickDir(explicitDir.trim());
  }
  if (typeof process.env.KATEX_DIR === 'string' && process.env.KATEX_DIR.trim()) {
    return pickDir(process.env.KATEX_DIR.trim());
  }
  const assetsKatex = path.resolve(process.cwd(), 'assets', 'katex');
  if (fs.existsSync(assetsKatex)) {
    return pickDir(assetsKatex);
  }
  const nmKatex = path.resolve(process.cwd(), 'node_modules', 'katex', 'dist');
  if (fs.existsSync(nmKatex)) {
    return nmKatex;
  }
  return assetsKatex;
}

function loadKatex(explicitDir) {
  const katexDir = resolveKatexDir(explicitDir);
  if (katexCache.has(katexDir)) {
    return katexCache.get(katexDir);
  }

  const minJsPath = path.join(katexDir, 'katex.min.js');
  const fallbackJsPath = path.join(katexDir, 'katex.js');
  const entryPath = fs.existsSync(minJsPath)
    ? minJsPath
    : fs.existsSync(fallbackJsPath)
      ? fallbackJsPath
      : null;

  if (!entryPath) {
    throw new Error(
      `KaTeX runtime not found in "${katexDir}" (checked katex.min.js / katex.js). ` +
      'Pass --katex-dir <path>, set KATEX_DIR, or place KaTeX in ./assets/katex.'
    );
  }

  const katexMod = require(entryPath);
  katexCache.set(katexDir, katexMod);
  return katexMod;
}

/**
 * Reads <katexDir>/katex.min.css and embeds every available fonts/*.woff2
 * as an inline base64 data URI. Any @font-face rule whose font file is not
 * present locally is stripped so offline file:// rendering emits 0 404 errors.
 */
export function buildOfflineKatexCss({ katexDir } = {}) {
  const resolvedDir = resolveKatexDir(katexDir);
  const cssPath = path.join(resolvedDir, 'katex.min.css');
  const fontsDir = path.join(resolvedDir, 'fonts');

  if (!fs.existsSync(cssPath)) {
    throw new Error(`KaTeX CSS not found at: ${cssPath}`);
  }
  if (!fs.existsSync(fontsDir)) {
    throw new Error(`KaTeX fonts directory not found at: ${fontsDir}`);
  }

  const rawCss = fs.readFileSync(cssPath, 'utf8');
  const woff2Files = fs.readdirSync(fontsDir).filter((f) => f.toLowerCase().endsWith('.woff2'));
  if (woff2Files.length === 0) {
    throw new Error(`No .woff2 font files found in: ${fontsDir}`);
  }

  const fontDataMap = new Map();
  for (const file of woff2Files) {
    const b64 = fs.readFileSync(path.join(fontsDir, file)).toString('base64');
    fontDataMap.set(file, `data:font/woff2;base64,${b64}`);
  }

  const embeddedFiles = new Set();
  const processedCss = rawCss.replace(/@font-face\{[^}]*\}/g, (block) => {
    const woff2Match = block.match(/url\((?:["'])?fonts\/([^)"']+\.woff2)(?:["'])?\)/i);
    if (!woff2Match) {
      return '';
    }
    const fontName = woff2Match[1];
    const dataUri = fontDataMap.get(fontName);
    if (!dataUri) {
      // Strip rules referencing font weights/families not bundled locally
      return '';
    }
    embeddedFiles.add(fontName);
    return block.replace(
      /src:[^;}]+/,
      `src:url("${dataUri}") format("woff2")`
    );
  });

  if (/url\(\s*["']?fonts\//i.test(processedCss)) {
    throw new Error('Unembedded relative font URL remained in processed KaTeX CSS');
  }
  for (const file of woff2Files) {
    if (!embeddedFiles.has(file)) {
      throw new Error(`Bundled font file was not matched in katex.min.css: ${file}`);
    }
  }

  return processedCss;
}

function decodeHtmlEntities(str) {
  return str
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&')
    .replace(/&nbsp;/g, ' ')
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&#039;/g, "'");
}

function isEscapedAt(str, idx) {
  let backslashes = 0;
  let k = idx - 1;
  while (k >= 0 && str[k] === '\\') {
    backslashes += 1;
    k -= 1;
  }
  return backslashes % 2 === 1;
}

/**
 * Renders a raw LaTeX string to KaTeX HTML.
 * Strictly enforces throwOnError: true and strict: "warn".
 */
export function renderLatex(latex, displayMode = false, options = {}) {
  const source = typeof latex === 'string' ? latex.trim() : '';
  if (!source) {
    throw new Error('Cannot render empty LaTeX expression');
  }
  const katex = loadKatex(options.katexDir);
  try {
    return katex.renderToString(source, {
      displayMode: Boolean(displayMode),
      throwOnError: true,
      strict: 'warn',
      output: 'htmlAndMathml',
      ...options.katexOptions,
    });
  } catch (err) {
    const preview = source.length > 100 ? `${source.slice(0, 100)}...` : source;
    const error = new Error(`KaTeX render failed for "${preview}": ${err.message}`);
    error.cause = err;
    throw error;
  }
}

function renderTextSegment(segment, options = {}) {
  if (!segment || !segment.includes('$')) {
    return segment;
  }

  const { decodeEntities = false } = options;
  let out = '';
  let i = 0;
  const n = segment.length;

  while (i < n) {
    // Handle escaped dollar sign \$ outside math
    if (segment[i] === '\\' && i + 1 < n && segment[i + 1] === '$') {
      out += '$';
      i += 2;
      continue;
    }

    // Display math: $$...$$
    if (segment[i] === '$' && i + 1 < n && segment[i + 1] === '$' && !isEscapedAt(segment, i)) {
      let closeIdx = -1;
      for (let j = i + 2; j < n - 1; j += 1) {
        if (segment[j] === '$' && segment[j + 1] === '$' && !isEscapedAt(segment, j)) {
          closeIdx = j;
          break;
        }
      }
      if (closeIdx === -1) {
        const snippet = segment.slice(i, Math.min(n, i + 80));
        throw new Error(`Unclosed display math delimiter "$$" near: ${JSON.stringify(snippet)}`);
      }
      let expr = segment.slice(i + 2, closeIdx);
      if (decodeEntities) expr = decodeHtmlEntities(expr);
      out += renderLatex(expr, true, options);
      i = closeIdx + 2;
      continue;
    }

    // Inline math: $...$
    if (segment[i] === '$' && !isEscapedAt(segment, i)) {
      const nextChar = i + 1 < n ? segment[i + 1] : '';
      // Pandoc/MathJax currency guard: opening $ cannot be followed by whitespace or end
      if (!nextChar || /\s/.test(nextChar)) {
        out += '$';
        i += 1;
        continue;
      }

      let closeIdx = -1;
      for (let j = i + 1; j < n; j += 1) {
        if (segment[j] === '$' && !isEscapedAt(segment, j)) {
          // Do not match $$ inside inline math
          if (j + 1 < n && segment[j + 1] === '$') {
            continue;
          }
          const prevChar = segment[j - 1];
          const afterChar = j + 1 < n ? segment[j + 1] : '';
          // Closing $ cannot be preceded by whitespace or followed immediately by a digit
          if (!/\s/.test(prevChar) && !/[0-9]/.test(afterChar)) {
            const candidate = segment.slice(i + 1, j);
            if (!/\r?\n\s*\r?\n/.test(candidate)) {
              closeIdx = j;
              break;
            }
          }
        }
      }

      if (closeIdx === -1) {
        const tail = segment.slice(i + 1, Math.min(n, i + 80));
        if (/^\s*\\|\\(?:frac|times|circ|text|sqrt|Delta|eta|sum|cdot)\b/.test(tail)) {
          throw new Error(`Unclosed inline LaTeX expression near: ${JSON.stringify('$' + tail)}`);
        }
        // Treat lone currency $ as literal text
        out += '$';
        i += 1;
        continue;
      }

      let expr = segment.slice(i + 1, closeIdx);
      if (decodeEntities) expr = decodeHtmlEntities(expr);
      out += renderLatex(expr, false, options);
      i = closeIdx + 1;
      continue;
    }

    out += segment[i];
    i += 1;
  }

  return out;
}

const SKIP_BLOCK_RE = /<(script|style|pre|code|textarea)\b[^>]*>[\s\S]*?<\/\1>/gi;
const HTML_TAG_OR_COMMENT_RE = /<!--[\s\S]*?-->|<\/?[a-zA-Z][a-zA-Z0-9:-]*(?:\s+[a-zA-Z_:][a-zA-Z0-9_.:-]*(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?)*\s*\/?>/g;

/**
 * Converts text or HTML containing $...$ and $$...$$ into pre-rendered KaTeX HTML.
 * Protects HTML tags, comments, <script>, <style>, <pre>, <code>, and <textarea>.
 */
export function renderMathInText(input, options = {}) {
  if (typeof input !== 'string') {
    throw new TypeError('Input to renderMathInText must be a string');
  }
  if (!input.includes('$')) {
    return input;
  }

  const isHtml = options.isHtml !== undefined ? Boolean(options.isHtml) : /<\/?[a-zA-Z]/.test(input);
  if (!isHtml) {
    return renderTextSegment(input, { ...options, decodeEntities: false });
  }

  const segOpts = { ...options, decodeEntities: true };
  let result = '';
  let lastBlockEnd = 0;
  SKIP_BLOCK_RE.lastIndex = 0;

  const processHtmlChunk = (chunk) => {
    let chunkOut = '';
    let lastTagEnd = 0;
    HTML_TAG_OR_COMMENT_RE.lastIndex = 0;
    let tagMatch;
    while ((tagMatch = HTML_TAG_OR_COMMENT_RE.exec(chunk)) !== null) {
      if (tagMatch.index > lastTagEnd) {
        chunkOut += renderTextSegment(chunk.slice(lastTagEnd, tagMatch.index), segOpts);
      }
      chunkOut += tagMatch[0];
      lastTagEnd = HTML_TAG_OR_COMMENT_RE.lastIndex;
    }
    if (lastTagEnd < chunk.length) {
      chunkOut += renderTextSegment(chunk.slice(lastTagEnd), segOpts);
    }
    return chunkOut;
  };

  let skipMatch;
  while ((skipMatch = SKIP_BLOCK_RE.exec(input)) !== null) {
    if (skipMatch.index > lastBlockEnd) {
      result += processHtmlChunk(input.slice(lastBlockEnd, skipMatch.index));
    }
    result += skipMatch[0];
    lastBlockEnd = SKIP_BLOCK_RE.lastIndex;
  }
  if (lastBlockEnd < input.length) {
    result += processHtmlChunk(input.slice(lastBlockEnd));
  }

  return result;
}

export function renderMathInHtml(html, options = {}) {
  return renderMathInText(html, { ...options, isHtml: true });
}

function readStdin() {
  return fs.readFileSync(0, 'utf8');
}

function runSelfTest(katexDir) {
  const resolvedDir = resolveKatexDir(katexDir);
  const katex = loadKatex(resolvedDir);
  const css = buildOfflineKatexCss({ katexDir: resolvedDir });
  assert.ok(css.includes('data:font/woff2;base64,'), 'Offline CSS must contain embedded base64 woff2 fonts');
  assert.ok(!/url\(\s*["']?fonts\//i.test(css), 'Offline CSS must have zero relative fonts/ URLs');
  assert.ok(css.includes('KaTeX_Main'), 'Offline CSS must retain KaTeX_Main @font-face');

  const inlineSample = renderMathInText('$h_f + h_{fg} = h_g$', { katexDir: resolvedDir });
  assert.ok(inlineSample.includes('class="katex"'), 'Inline sample must render .katex span');
  assert.ok(inlineSample.includes('msupsub'), 'Subscripts must produce .msupsub spans');
  assert.ok(!inlineSample.includes('katex-error'), 'Inline sample must have zero errors');

  const displaySample = renderMathInText('$$\\text{Wet steam volume} = V_g \\times q$$', { katexDir: resolvedDir });
  assert.ok(displaySample.includes('class="katex-display"'), 'Display sample must render .katex-display');
  assert.ok(displaySample.includes('Wet steam volume'), 'Display sample must preserve \\text content');

  const tempSample = renderMathInText('Boiling occurs at $100^\\circ\\text{C}$ at $0\\text{ bar g}$.', { katexDir: resolvedDir });
  assert.ok(!tempSample.includes('$'), 'Rendered temperature sample must have no leftover $ delimiters');
  assert.ok(tempSample.includes('msupsub'), 'Superscript degree symbol must produce .msupsub');

  const htmlSample = renderMathInHtml(
    '<p data-note="$ignore$">If $T &gt; 100^\\circ\\text{C}$, steam costs \\$50 to \\$100.</p><code>$raw_code$</code>',
    { katexDir: resolvedDir }
  );
  assert.ok(htmlSample.includes('data-note="$ignore$"'), 'HTML attributes must not be altered');
  assert.ok(htmlSample.includes('<code>$raw_code$</code>'), '<code> blocks must not be altered');
  assert.ok(htmlSample.includes('$50 to $100'), 'Escaped/currency dollar amounts must stay intact');

  assert.throws(
    () => renderMathInText('$\\frac{1}{$', { katexDir: resolvedDir }),
    /KaTeX render failed/,
    'Malformed LaTeX must throw immediately'
  );
  assert.throws(
    () => renderMathInText('$$h_f + h_{fg}', { katexDir: resolvedDir }),
    /Unclosed display math/,
    'Unclosed display math must throw immediately'
  );
  assert.throws(
    () => renderMathInText('$\\unknownmacro{x}$', { katexDir: resolvedDir }),
    /KaTeX render failed/,
    'Unknown LaTeX macro must throw immediately'
  );

  return {
    katexDir: resolvedDir,
    katexVersion: katex.version,
    cssBytes: Buffer.byteLength(css, 'utf8'),
    embeddedWoff2Count: (css.match(/data:font\/woff2;base64,/g) || []).length,
    samplesPassed: 6,
    errorGuardsPassed: 3,
  };
}

function parseArgs(argv) {
  const args = { _: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === '--css') args.css = true;
    else if (token === '--display') args.display = true;
    else if (token === '--html') args.html = true;
    else if (token === '--render-text') args.renderText = true;
    else if (token === '--batch-json') args.batchJson = true;
    else if (token === '--test' || token === '--self-test') args.test = true;
    else if (token === '--katex-dir' && i + 1 < argv.length) args.katexDir = argv[++i];
    else if (token.startsWith('--katex-dir=')) args.katexDir = token.slice('--katex-dir='.length);
    else if (token === '--expr' && i + 1 < argv.length) args.expr = argv[++i];
    else if (token.startsWith('--expr=')) args.expr = token.slice('--expr='.length);
    else if (token === '--in' && i + 1 < argv.length) args.inFile = argv[++i];
    else if (token.startsWith('--in=')) args.inFile = token.slice('--in='.length);
    else if (token === '--out' && i + 1 < argv.length) args.outFile = argv[++i];
    else if (token.startsWith('--out=')) args.outFile = token.slice('--out='.length);
    else if (token === '--help' || token === '-h') args.help = true;
    else args._.push(token);
  }
  return args;
}

function main() {
  const args = parseArgs(process.argv.slice(2));

  if (args.help) {
    process.stdout.write(
      'Usage:\n' +
      '  node render_katex.mjs --css [--katex-dir path] [--out path.css]\n' +
      '  node render_katex.mjs --expr "<latex>" [--display] [--katex-dir path]\n' +
      '  node render_katex.mjs --render-text [--html] [--in path] [--out path] [--katex-dir path]\n' +
      '  node render_katex.mjs --batch-json [--katex-dir path]   (JSON via stdin)\n' +
      '  node render_katex.mjs --test [--katex-dir path]\n\n' +
      'KaTeX directory resolution order:\n' +
      '  1. --katex-dir <path>\n' +
      '  2. KATEX_DIR environment variable\n' +
      '  3. ./assets/katex (relative to current working directory)\n'
    );
    return;
  }

  if (args.test) {
    const report = runSelfTest(args.katexDir);
    process.stdout.write(JSON.stringify({ ok: true, ...report }, null, 2) + '\n');
    return;
  }

  if (args.css) {
    const css = buildOfflineKatexCss({ katexDir: args.katexDir });
    if (args.outFile) {
      fs.writeFileSync(args.outFile, css, 'utf8');
    } else {
      process.stdout.write(css);
    }
    return;
  }

  if (args.expr !== undefined) {
    const html = renderLatex(args.expr, Boolean(args.display), { katexDir: args.katexDir });
    process.stdout.write(html);
    return;
  }

  if (args.batchJson) {
    const payload = JSON.parse(readStdin());
    const katexDir = args.katexDir || (payload && typeof payload === 'object' ? payload.katexDir : undefined);
    const renderItem = (item) => {
      if (typeof item === 'string') {
        return renderMathInText(item, { katexDir });
      }
      if (item && typeof item === 'object') {
        if (item.latex !== undefined) {
          return renderLatex(item.latex, Boolean(item.display), { katexDir });
        }
        if (item.text !== undefined) {
          return renderMathInText(item.text, { isHtml: item.isHtml, katexDir });
        }
      }
      throw new Error(`Invalid batch item: ${JSON.stringify(item)}`);
    };

    if (Array.isArray(payload)) {
      process.stdout.write(JSON.stringify(payload.map(renderItem)));
      return;
    }

    if (payload && typeof payload === 'object') {
      const result = {};
      if (payload.css) {
        result.css = buildOfflineKatexCss({ katexDir });
      }
      if (Array.isArray(payload.items)) {
        result.items = payload.items.map((item) => ({
          id: item.id ?? null,
          html: renderItem(item),
        }));
      }
      process.stdout.write(JSON.stringify(result));
      return;
    }

    throw new Error('Batch JSON payload must be an array or { css, items } object');
  }

  if (args.renderText || args.inFile) {
    const raw = args.inFile ? fs.readFileSync(args.inFile, 'utf8') : readStdin();
    const out = renderMathInText(raw, {
      isHtml: args.html ? true : undefined,
      katexDir: args.katexDir,
    });
    if (args.outFile) {
      fs.writeFileSync(args.outFile, out, 'utf8');
    } else {
      process.stdout.write(out);
    }
    return;
  }

  process.stderr.write('Specify --css, --expr, --render-text, --batch-json, or --test (use --help for details).\n');
  process.exitCode = 1;
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename)) {
  try {
    main();
  } catch (err) {
    process.stderr.write(`[render_katex ERROR] ${err.message}\n`);
    process.exit(1);
  }
}
