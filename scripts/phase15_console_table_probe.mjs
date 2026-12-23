#!/usr/bin/env node
/**
 * Phase 15 console routing-table probe.
 *
 * Serves the shipped static bundle, opens it in headless Chrome, answers the
 * five admin endpoints from in-page fixtures, and asserts the table the
 * browser actually built. Node built-ins only.
 *
 *   node scripts/phase15_console_table_probe.mjs --scenario default
 *   node scripts/phase15_console_table_probe.mjs --scenario empty
 *   node scripts/phase15_console_table_probe.mjs --scenario filter
 *   node scripts/phase15_console_table_probe.mjs --scenario targets
 *   node scripts/phase15_console_table_probe.mjs --scenario greyscale
 *
 * `targets` is the A-A11 inventory: it measures every interactive target in
 * the shipped page, across all five views, instead of checking a selector
 * list. See ENUM_VIEW for why the measurement is elementFromPoint-based.
 *
 * Exit 0 = every check passed, 1 = a check failed, 2 = could not run.
 */
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFileSync, existsSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, extname, resolve } from 'node:path';

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const i = argv.indexOf('--' + name);
  return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : dflt;
};

const SCENARIO = arg('scenario', 'default');
const ROOT = resolve(arg('root', join(import.meta.dirname, '..')));
const WEB = join(ROOT, 'web', 'dashboard');
const CHROME = process.env.PHASE15_CHROME ||
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map(); this.handlers = new Map();
    ws.addEventListener('message', (ev) => {
      let msg; try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.id !== undefined) {
        const p = this.pending.get(msg.id);
        if (p) { this.pending.delete(msg.id); msg.error ? p.reject(new Error(JSON.stringify(msg.error))) : p.resolve(msg.result); }
      } else {
        for (const h of this.handlers.get(msg.method) || []) h(msg.params);
      }
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      setTimeout(() => { if (this.pending.delete(id)) reject(new Error('timeout ' + method)); }, 30000);
    });
  }
  on(method, fn) {
    if (!this.handlers.has(method)) this.handlers.set(method, []);
    this.handlers.get(method).push(fn);
  }
  once(method, ms = 30000) {
    return new Promise((resolve, reject) => {
      const t = setTimeout(() => reject(new Error('timeout event ' + method)), ms);
      this.on(method, (p) => { clearTimeout(t); resolve(p); });
    });
  }
}

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8' };

function serve() {
  return new Promise((resolve) => {
    const server = createServer((req, res) => {
      const path = req.url.split('?')[0];
      const file = path === '/' || path === '' ? 'index.html' : path.replace(/^\//, '');
      const full = join(WEB, file);
      if (!full.startsWith(WEB) || !existsSync(full)) { res.writeHead(404); res.end('not found'); return; }
      res.writeHead(200, { 'Content-Type': MIME[extname(full)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
      res.end(readFileSync(full));
    });
    server.listen(0, '127.0.0.1', () => resolve(server));
  });
}

function fixtures() {
  const soon = new Date(Date.now() + 120000).toISOString();
  // A daily ledger that paints both hatches: one day inside the window carries
  // failed AND unfinished, so A-A4's "hatch on unfinished" clause is exercised
  // by the render instead of being asserted from the stylesheet.
  const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-` +
    `${String(d.getDate()).padStart(2, '0')}`;
  const daily = (() => {
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const days = [];
    for (let i = 6; i >= 0; i--) {
      const d = new Date(today); d.setDate(d.getDate() - i);
      const mixed = i === 3;
      // One in-ledger day the gateway never measured: `requests` is null, not
      // zero. A zero here would claim the gateway sampled that day and saw
      // nothing, which is a different and false statement.
      const unmeasured = SCENARIO === 'nullcount' && i === 2;
      days.push({
        day: isoDay(d),
        requests: unmeasured ? null : (mixed ? 12 : 8),
        succeeded: unmeasured ? null : (mixed ? 7 : 8),
        failed: unmeasured ? null : (mixed ? 3 : 0),
        unfinished: unmeasured ? null : (mixed ? 2 : 0),
        total_tokens: unmeasured ? null : 1000 + i,
        requests_with_token_usage: 8,
      });
    }
    return { days, first_recorded_at: new Date(today.getTime() - 6 * 86400000).toISOString() };
  })();
  const base = {
    '/admin/health': {
      'alpha/up': { healthy: true, observed: true, ok: 10, fail: 0, rel: 0 },
      'beta/down': { healthy: false, observed: true, ok: 2, fail: 5, rel: 1 },
      'gamma/held': { healthy: false, observed: true, cooldown_until: soon, ok: 4, fail: 2, rel: 0 },
      'delta/cold': { healthy: null, observed: false },
    },
    '/admin/latency': {
      'alpha/up': { average_ms: 123.44, last_ms: 200.1 },
      'beta/down': { average_ms: 50 },
    },
    '/admin/metrics': { requests_total: 21, requests_successful: 16, requests_failed: 5, requests_rate_limited: 1 },
    '/admin/errors': { rate_limit: { count: 1 } },
    '/admin/usage': { 'alpha/up': { prompt: 10, completion: 20, total: 30 } },
    '/admin/usage/daily': daily,
    '/admin/requests/recent': [],
  };
  if (SCENARIO === 'empty') {
    return {
      '/admin/health': {}, '/admin/latency': {}, '/admin/metrics': {},
      '/admin/errors': {}, '/admin/usage': {}, '/admin/requests/recent': [],
    };
  }
  return base;
}

const FILTER_TERM = SCENARIO === 'filter' ? 'beta' : '';

async function waitPort(profile, ms = 25000) {
  const file = join(profile, 'DevToolsActivePort');
  const start = Date.now();
  while (Date.now() - start < ms) {
    if (existsSync(file)) {
      const p = parseInt(readFileSync(file, 'utf8').split('\n')[0], 10);
      if (p > 0) return p;
    }
    await sleep(120);
  }
  throw new Error('DevToolsActivePort never appeared');
}

/** Runs inside the page and returns the rendered table as data. */
const EXTRACT = `(() => {
  const out = { rows: [], headers: [], empty: null, count: 0 };
  const stage = document.getElementById('stage');
  if (!stage) return out;
  const panels = stage.querySelectorAll('section.panel');
  let panel = null;
  for (const p of panels) {
    const t = p.querySelector('.panel-title');
    if (t && /^Deployments$/i.test(t.textContent.trim())) { panel = p; break; }
  }
  if (!panel) return out;
  const table = panel.querySelector('table.data');
  if (!table) {
    const e = panel.querySelector('.empty');
    out.empty = e ? e.textContent.replace(/\\s+/g, ' ').trim() : null;
    return out;
  }
  out.headers = Array.from(table.querySelectorAll('thead th')).map(th => th.textContent.trim());
  const body = table.querySelector('tbody');
  out.count = body ? body.querySelectorAll('tr').length : 0;
  for (const tr of (body ? body.querySelectorAll('tr') : [])) {
    const tds = tr.querySelectorAll('td');
    const state = tds[1] && tds[1].querySelector('.badge');
    out.rows.push({
      route: tds[0] ? tds[0].textContent.trim() : null,
      state: state ? state.textContent.replace(/\\s+/g, ' ').trim() : null,
      stateClass: state ? state.className : null,
      cells: Array.from(tds).map(td => td.textContent.trim()),
    });
  }
  return out;
})()`;

/**
 * Runs inside the page and returns every interactive target of the CURRENT
 * view with the hit area actually measured.
 *
 * Why elementFromPoint and not getBoundingClientRect(): a control may carry
 * its 44px through a pseudo-element (`.copy::after`, dashboard.css:1131-1150)
 * that has no box of its own. getBoundingClientRect() cannot see that, so a
 * rect-only check fails controls that are fine. Conversely a rect can be
 * large while a sibling overlays it, which a rect-only check cannot see
 * either. elementFromPoint answers the question the spec actually asks —
 * "if I put a finger here, do I hit this control?" — because a point over a
 * pseudo-element resolves to its originating element.
 */
const ENUM_VIEW = `(() => {
  const SEL = 'a[href], button, input:not([type="hidden"]), select, textarea, ' +
              '[role="button"], [role="tab"], [role="link"], ' +
              '[tabindex]:not([tabindex="-1"])';
  const FLOOR = 44, MAXR = 34;
  const describe = (el) => {
    let d = el.tagName.toLowerCase();
    if (el.id) d += '#' + el.id;
    const cls = (el.getAttribute('class') || '').trim().split(/\\s+/).filter(Boolean);
    if (cls.length) d += '.' + cls.slice(0, 3).join('.');
    return d;
  };
  // Disabled and not-rendered targets are not targets. Everything excluded
  // here is reported in \`skipped\` so the inventory can be audited rather
  // than silently shrinking.
  const skipReason = (el) => {
    if (el.disabled === true) return 'disabled';
    if ((el.getAttribute('aria-disabled') || '') === 'true') return 'aria-disabled';
    if (el.closest('[aria-hidden="true"]')) return 'aria-hidden ancestor';
    if (el.closest('[inert]')) return 'inert ancestor';
    const cs = getComputedStyle(el);
    if (cs.display === 'none') return 'display:none';
    if (cs.visibility === 'hidden' || cs.visibility === 'collapse') return 'visibility:' + cs.visibility;
    if (el.getClientRects().length === 0) return 'no-client-rects';
    const r0 = el.getBoundingClientRect();
    if (r0.width === 0 || r0.height === 0) return 'zero-size';
    return null;
  };
  // A point belongs to the control if it lands on the control, on something
  // inside it, or on a <label> that controls it (clicking that label activates
  // the input). A bare ancestor is NOT accepted: otherwise a small chip inside
  // a large panel would pass on the panel's area.
  const owns = (el, box, hit) => {
    if (!hit) return false;
    if (hit === el || el.contains(hit)) return true;
    // The whole of the resolved target box counts, including its own children:
    // the centre of .theme-opt lands on the <span> text, and clicking that
    // span still toggles the radio because the span is inside the label.
    if (box !== el && (hit === box || box.contains(hit))) return true;
    if (hit.contains(el)) return hit.tagName === 'LABEL' && hit.control === el;
    return false;
  };
  // The geometry the floor applies to. Not always the interactive element:
  //  - a radio inside a <label> is a 13px dot; the target is the label
  //    (.rail-search, .theme-opt and .map-filter label all carry the 44px),
  //    so measure the label.
  //  - a map node is a <g> whose bbox also spans the route label drawn far
  //    outside the node; the target is the transparent .node-hit rect that
  //    sizeTopoHits() keeps at 44 CSS px. Measuring the group bbox would
  //    report a 136x64 area that is mostly empty space.
  const boxEl = (el) => {
    if (el.tagName === 'INPUT' && el.labels && el.labels[0]) return el.labels[0];
    if (el.querySelector) {
      const hit = el.querySelector('.node-hit');
      if (hit) return hit;
    }
    return el;
  };
  // Effective target = the element's own box UNIONED with the region that
  // actually resolves to it at runtime, scanned with elementFromPoint.
  //
  // Centre-axis reach alone undercounts: a ::after that carries the 44px is
  // centred on the box, so measuring outward from the centre stops at the box
  // edge on one side and reports the padding as absent. Scanning the region
  // around the box and unioning it with the box reports what a finger can
  // actually reach, which is the quantity A-A11 is about — a small drawn
  // control with a padded hit area is conforming, not a defect.
  // Step 1 and PAD 24: a 44px padded band around a ~23px chip reaches only
  // ~10px past each edge, so 24 is ample, and a 2px grid quantised a true 44px
  // band down to 43 — an artefact that would have looked like a real 1px
  // defect. Sample every pixel.
  const PAD = 24, STEP = 1;
  const region = (el, box, rect) => {
    const x0 = Math.max(0, Math.floor(rect.left - PAD));
    const x1 = Math.min(innerWidth - 1, Math.ceil(rect.right + PAD));
    const y0 = Math.max(0, Math.floor(rect.top - PAD));
    const y1 = Math.min(innerHeight - 1, Math.ceil(rect.bottom + PAD));
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, n = 0;
    for (let y = y0; y <= y1; y += STEP) {
      for (let x = x0; x <= x1; x += STEP) {
        if (!owns(el, box, document.elementFromPoint(x, y))) continue;
        n++;
        if (x < minX) { minX = x; }
        if (x > maxX) { maxX = x; }
        if (y < minY) { minY = y; }
        if (y > maxY) { maxY = y; }
      }
    }
    return n ? { minX, maxX, minY, maxY } : null;
  };
  const out = [], skipped = [];
  for (const el of document.querySelectorAll(SEL)) {
    const why = skipReason(el);
    if (why) { skipped.push({ desc: describe(el), why: why }); continue; }
    const box = boxEl(el);
    box.scrollIntoView({ block: 'center', inline: 'center' });
    const r = box.getBoundingClientRect();
    const g = region(el, box, r);
    // Union of the box and the resolvable region. With no region the box alone
    // is the honest answer, never a zero.
    const left = g ? Math.min(r.left, g.minX) : r.left;
    const right = g ? Math.max(r.right, g.maxX + 1) : r.right;
    const top = g ? Math.min(r.top, g.minY) : r.top;
    const bottom = g ? Math.max(r.bottom, g.maxY + 1) : r.bottom;
    const w = right - left, h = bottom - top;
    out.push({
      desc: describe(el),
      box: box === el ? null : describe(box),
      role: el.getAttribute('role') || null,
      name: (el.getAttribute('aria-label') || el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 50),
      rect: [Math.round(r.width), Math.round(r.height)],
      hitArea: [Math.round(w), Math.round(h)],
      padOnly: g ? [Math.round(g.maxX - g.minX + 1), Math.round(g.maxY - g.minY + 1)] : null,
      ok: w >= FLOOR && h >= FLOOR,
    });
  }
  return {
    targets: out,
    skipped: skipped,
    hit: FLOOR,
    activeNav: (document.querySelector('.nav-item.is-active') || {}).textContent || null,
  };
})()`;

const TARGET_VIEWS = ['overview', 'routing', 'latency', 'errors', 'tokens'];

/** A-A11: every interactive target in the shipped page, measured, all views. */
async function runTargets(cdp) {
  const checks = [];
  const check = (id, ok, detail) => checks.push({ id, ok: !!ok, detail });
  const perView = {};
  let total = 0;
  const undersized = [];
  const skippedAll = [];

  for (const view of TARGET_VIEWS) {
    await cdp.send('Runtime.evaluate', {
      expression: `location.hash = ${JSON.stringify(view)}`,
    });
    await sleep(600);
    const r = await cdp.send('Runtime.evaluate', { expression: ENUM_VIEW, returnByValue: true });
    const d = r.result.value;
    perView[view] = d;
    total += d.targets.length;
    skippedAll.push(...d.skipped.map((s) => ({ view, ...s })));
    for (const t of d.targets) if (!t.ok) undersized.push({ view, ...t });
  }

  // Prove the measurement still catches a genuinely small control. Without
  // this, "70 targets pass" is indistinguishable from "the measurement stopped
  // measuring" — which is the failure the review was written about.
  let selfTest = null;
  try {
    await cdp.send('Runtime.evaluate', {
      expression: `(() => {
        const b = document.createElement('button');
        b.id = '__a11_selftest__';
        b.textContent = 'x';
        b.style.cssText = 'position:fixed;left:24px;top:24px;width:24px;height:24px;'
          + 'padding:0;border:0;min-width:0;min-height:0;z-index:2147483647;';
        document.body.appendChild(b);
        return true;
      })()`,
    });
    const probe = await cdp.send('Runtime.evaluate', { expression: ENUM_VIEW, returnByValue: true });
    selfTest = (probe.result.value.targets || []).find((t) => t.desc.indexOf('__a11_selftest__') >= 0) || null;
  } finally {
    await cdp.send('Runtime.evaluate', {
      expression: `(() => { const e = document.getElementById('__a11_selftest__'); if (e) e.remove(); return true; })()`,
    });
  }

  check('enumerated-targets', total > 0, 'targets measured: ' + total);
  check('all-views-rendered', TARGET_VIEWS.every((v) => perView[v].targets.length > 0),
    TARGET_VIEWS.map((v) => `${v}:${perView[v].targets.length}(${perView[v].activeNav})`).join(' '));
  check('every-target-44', undersized.length === 0,
    undersized.length
      ? undersized.map((t) => `${t.view}/${t.desc}[rect ${t.rect.join('x')} hit ${t.hitArea.join('x')}]`).join(' | ')
      : `all ${total} targets have a measured hit area of at least ${perView[TARGET_VIEWS[0]].hit}x${perView[TARGET_VIEWS[0]].hit}`);
  check('measurement-catches-a-24px-control',
    !!selfTest && !selfTest.ok,
    selfTest
      ? `injected 24x24 control measured ${selfTest.hitArea.join('x')} (must be under the floor)`
      : 'the injected control was not enumerated — the walk is broken');

  // Compact: the inventory is ~166 targets; pretty-printing pushed stdout past the pipe buffer under pytest.
  console.log(JSON.stringify({ scenario: 'targets', total, perView, skipped: skippedAll, checks }));
  const failed = checks.filter((c) => !c.ok);
  if (failed.length) { console.error('FAILED: ' + failed.map((c) => c.id).join(', ')); return 1; }
  console.error(`PASS: ${checks.length}/${checks.length} checks (targets) across ${total} targets`);
  return 0;
}

/**
 * A-A4 / A-A13: render the map in full greyscale and record what survives.
 *
 * The requirement is worded as a test on a *screenshot*, so this captures one
 * rather than reading the stylesheet. The fixture set already carries one route
 * in each of the four states (up/down/held/unknown), which is the precondition
 * STAGE-5-A-A4-GREYSCALE-AUDIT-2026-12-03.md §5 says was missing: a capture
 * showing only `up` cannot demonstrate that four shapes are distinguishable.
 */
async function runGreyscale(cdp, outPath) {
  const checks = [];
  const check = (id, ok, detail) => checks.push({ id, ok: !!ok, detail });

  await cdp.send('Runtime.evaluate', { expression: `location.hash = "overview"` });
  await sleep(900);
  // Desaturate at the document root. captureScreenshot records the composited
  // result, so the filter is in the evidence rather than in the claim.
  await cdp.send('Runtime.evaluate', {
    expression: `(() => {
      document.documentElement.style.filter = 'grayscale(1)';
      const m = document.querySelector('.topo-svg');
      if (m) m.scrollIntoView({ block: 'center', inline: 'center' });
      return true;
    })()`,
  });
  await sleep(500);

  const probe = await cdp.send('Runtime.evaluate', {
    expression: `(() => {
      const out = { marks: {}, shapes: [], stale: null, hatch: [], legend: null, filters: null };
      for (const st of ['up','down','held','unknown']) {
        const n = document.querySelectorAll('.node.' + st);
        out.marks[st] = n.length;
      }
      // The glyph geometry, not the class: which primitives each mark drew.
      for (const g of document.querySelectorAll('.node')) {
        const cls = (g.getAttribute('class') || '').split(/\\s+/).filter(Boolean);
        const state = cls.find((c) => ['up','down','held','unknown'].includes(c)) || null;
        const kinds = Array.from(g.querySelectorAll('circle, rect, path, text'))
          .map((e) => e.tagName.toLowerCase())
          .filter((t) => t !== 'text');
        out.shapes.push({ state, kinds });
      }
      out.stale = !!Array.from(document.querySelectorAll('.stale-badge'))
        .find((e) => /STALE/.test(e.textContent));
      out.hatch = Array.from(document.querySelectorAll('pattern')).map((p) => p.id);
      const note = document.querySelector('.map-filter-unknown, .map-filter-note');
      out.filters = note ? note.textContent.replace(/\\s+/g, ' ').trim().slice(0, 120) : null;
      return out;
    })()`,
    returnByValue: true,
  });
  const d = probe.result.value;

  const shot = await cdp.send('Page.captureScreenshot', { format: 'png' });
  writeFileSync(outPath, Buffer.from(shot.data, 'base64'));

  // Second capture: the ledger strip. A-A4's hatch clause lives on the daily
  // usage chart, which is not on the Tokens view (that view holds the by-model
  // table only) — it is on Overview, below the map.
  await cdp.send('Runtime.evaluate', {
    expression: `(() => {
      const c = document.querySelector('.usage-chart');
      if (c) c.scrollIntoView({ block: 'center', inline: 'center' });
      return true;
    })()`,
  });
  await sleep(1100);
  const ledger = await cdp.send('Runtime.evaluate', {
    expression: `(() => {
      const out = { patterns: [], unfinishedFill: 0, failedFill: 0, echo: null, cols: 0 };
      for (const p of document.querySelectorAll('pattern')) {
        out.patterns.push({ id: p.id, transform: p.getAttribute('patternTransform') });
      }
      out.cols = document.querySelectorAll('.usage-col').length;
      for (const r of document.querySelectorAll('.usage-col rect')) {
        const f = r.getAttribute('fill') || '';
        if (f.includes('usage-hatch')) out.unfinishedFill++;
        if (f.includes('usage-fail-hatch')) out.failedFill++;
      }
      const e = document.querySelector('#usage-focus-echo');
      out.echo = e ? e.textContent.slice(0, 140) : null;
      return out;
    })()`,
    returnByValue: true,
  });
  const ld = ledger.result.value;
  const ledgerPath = outPath.replace(/\.png$/, '-ledger.png');
  const shot2 = await cdp.send('Page.captureScreenshot', { format: 'png' });
  writeFileSync(ledgerPath, Buffer.from(shot2.data, 'base64'));

  check('four-states-rendered',
    ['up', 'down', 'held', 'unknown'].every((s) => d.marks[s] > 0),
    'node counts: ' + JSON.stringify(d.marks));
  check('stale-is-text', d.stale, 'a .stale-badge containing STALE is in the DOM');
  check('four-distinct-glyph-geometries',
    new Set(d.shapes.filter((s) => s.state).map((s) => s.state + ':' + s.kinds.join(','))).size >= 4,
    'state->primitives: ' + JSON.stringify(d.shapes.filter((s) => s.state)));
  check('greyscale-capture-written', existsSync(outPath), outPath);
  check('unfinished-is-hatched',
    ld.patterns.some((p) => p.id === 'usage-hatch' && /rotate\(45\)/.test(p.transform || '')) &&
    ld.unfinishedFill > 0,
    'usage-hatch rotate(45), unfinished segments painted with it: ' + ld.unfinishedFill);
  check('failed-vs-unfinished-separable',
    ld.failedFill > 0 && ld.patterns.some((p) => p.id === 'usage-fail-hatch'),
    'failed segments on their own texture: ' + ld.failedFill);
  check('ledger-capture-written', existsSync(ledgerPath), ledgerPath);

  console.log(JSON.stringify({
    scenario: 'greyscale', image: outPath, ledgerImage: ledgerPath,
    marks: d.marks, shapes: d.shapes, staleText: d.stale,
    hatchPatterns: d.hatch, filterNote: d.filters,
    ledger: ld, checks,
  }, null, 2));
  const failed = checks.filter((c) => !c.ok);
  if (failed.length) { console.error('FAILED: ' + failed.map((c) => c.id).join(', ')); return 1; }
  console.error(`PASS: ${checks.length}/${checks.length} checks (greyscale) -> ${outPath}`);
  return 0;
}

async function runNullCount(cdp) {
  // The daily chart lives on the overview view, below the map.
  await cdp.send('Runtime.evaluate', { expression: `location.hash = "overview"` });
  await sleep(900);
  // The chart is below the fold and paints after its fetch resolves, so bring
  // it into view and let it settle before reading the rendered columns.
  await cdp.send('Runtime.evaluate', {
    expression: `(() => {
      const c = document.querySelector('.usage-chart');
      if (c) { c.scrollIntoView({ block: 'center', inline: 'center' }); }
      return !!c;
    })()`,
  });
  await sleep(1500);
  // A null count must reach the screen as "not measured", never as a zero
  // column. Observed from the rendered DOM: the column's accessible name, the
  // shape it painted, and the chart's text alternative.
  const res = await cdp.send('Runtime.evaluate', {
    returnByValue: true,
    expression: `(() => {
      const out = { cols: 0, nullCols: [], measuredCols: [], desc: null };
      for (const g of document.querySelectorAll('.usage-col')) {
        out.cols += 1;
        const label = g.getAttribute('aria-label') || '';
        const rects = Array.from(g.querySelectorAll('rect'));
        const rec = {
          day: g.getAttribute('data-day'),
          label,
          dashed: rects.some((r) => (r.getAttribute('stroke-dasharray') || '') !== ''),
          solid: rects.some((r) => (r.getAttribute('fill') || '') === 'var(--chart-succeeded)'),
          track: rects.some((r) => (r.getAttribute('fill') || '') === 'var(--chart-track)'),
        };
        if (/not measured/.test(label)) { out.nullCols.push(rec); }
        else if (/requests/.test(label)) { out.measuredCols.push(rec); }
      }
      const desc = document.querySelector('.usage-chart desc');
      out.desc = desc ? desc.textContent : null;
      return out;
    })()`,
  });
  const d = res.result.value;
  const checks = [];
  const check = (id, ok, detail) => checks.push({ id, ok: !!ok, detail });

  check('null-day-present', d.nullCols.length === 1,
    'null cols: ' + JSON.stringify(d.nullCols.map((c) => c.day)));
  const nc = d.nullCols[0] || {};
  check('null-day-says-not-measured', /: not measured$/.test(nc.label || ''),
    'label: ' + JSON.stringify(nc.label));
  check('null-day-draws-gap', nc.dashed === true, 'dashed: ' + nc.dashed);
  check('null-day-is-not-a-zero-column', nc.solid !== true && nc.track !== true,
    'solid=' + nc.solid + ' track=' + nc.track);
  check('measured-days-still-draw',
    d.measuredCols.some((c) => c.solid),
    'solid measured cols: ' + d.measuredCols.filter((c) => c.solid).length);
  check('desc-says-not-measured', /not measured/.test(d.desc || ''),
    'desc slice: ' + String(d.desc).slice(0, 160));

  console.log(JSON.stringify({ scenario: 'nullcount', ...d, checks }, null, 2));
  const failed = checks.filter((c) => !c.ok);
  if (failed.length) { console.error('FAILED: ' + failed.map((c) => c.id).join(', ')); return 1; }
  console.error(`PASS: ${checks.length}/${checks.length} checks (nullcount)`);
  return 0;
}

async function main() {
  if (!existsSync(CHROME)) { console.error('SKIP: chrome not found at ' + CHROME); return 2; }
  const server = await serve();
  const port = server.address().port;
  const profile = mkdtempSync(join(tmpdir(), 'p15probe-'));
  const chrome = spawn(CHROME, [
    '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions',
    '--disable-background-networking', '--hide-scrollbars', '--window-size=1440,1000',
    'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });

  try {
    const dport = await waitPort(profile);
    let target = null;
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline && !target) {
      const list = await (await fetch(`http://127.0.0.1:${dport}/json/list`)).json();
      target = list.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
      if (!target) await sleep(150);
    }
    if (!target) throw new Error('no page target');

    const ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((res, rej) => {
      ws.addEventListener('open', res, { once: true });
      ws.addEventListener('error', () => rej(new Error('ws error')), { once: true });
    });
    const cdp = new CDP(ws);
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');

    const FIX = JSON.stringify(fixtures());
    const stub = `(() => {
      const FIX = ${FIX};
      const NOW = new Date().toISOString();
      window.fetch = async (url) => {
        const path = new URL(String(url), location.href).pathname;
        const body = FIX[path] === undefined ? {} : FIX[path];
        return new Response(JSON.stringify(body), {
          status: 200,
          headers: { 'Content-Type': 'application/json', 'X-Snapshot-At': NOW, 'X-Snapshot-Max-Age': '120' },
        });
      };
    })();`;
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: stub });

    const loaded = cdp.once('Page.loadEventFired');
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/#routing` });
    await loaded;

    let ready = false;
    const rDeadline = Date.now() + 15000;
    while (Date.now() < rDeadline) {
      const r = await cdp.send('Runtime.evaluate', {
        expression: `(() => { const s=document.getElementById('stage'); return s ? s.querySelectorAll('table.data tbody tr, .empty').length : 0; })()`,
        returnByValue: true,
      });
      if ((r.result && r.result.value) > 0) { ready = true; break; }
      await sleep(150);
    }
    if (!ready) throw new Error('the table never rendered');

    if (FILTER_TERM) {
      await cdp.send('Runtime.evaluate', {
        expression: `(() => {
          const input = document.getElementById('rail-search');
          if (!input) return 'no-input';
          input.value = ${JSON.stringify(FILTER_TERM)};
          input.dispatchEvent(new Event('input', { bubbles: true }));
          return 'typed';
        })()`,
        returnByValue: true,
      });
      await sleep(400);
    }

    if (SCENARIO === 'targets') {
      return await runTargets(cdp);
    }

    if (SCENARIO === 'greyscale') {
      const outPath = arg('out', join(ROOT, 'artifacts', 'dashboard-expansion',
        'phase15-a11-a4-greyscale-2026-12-04.png'));
      return await runGreyscale(cdp, outPath);
    }

    if (SCENARIO === 'nullcount') {
      return await runNullCount(cdp);
    }

    const res = await cdp.send('Runtime.evaluate', { expression: EXTRACT, returnByValue: true });
    const data = res.result.value;

    // ---- assertions -------------------------------------------------------
    const checks = [];
    const check = (id, ok, detail) => checks.push({ id, ok: !!ok, detail });
    const emDash = '—';
    const rows = data.rows;
    const byRoute = Object.fromEntries(rows.map(r => [r.route, r]));

    if (SCENARIO === 'empty') {
      check('empty-state', data.empty && /No deployments reporting/.test(data.empty),
        'empty text: ' + JSON.stringify(data.empty));
      check('empty-no-table', rows.length === 0, 'rows: ' + rows.length);
    } else if (SCENARIO === 'filter') {
      check('filter-narrows', rows.length === 1 && rows[0].route === 'beta/down',
        'rows: ' + rows.map(r => r.route).join(','));
    } else {
      check('column-order', JSON.stringify(data.headers) === JSON.stringify(
        ['Route', 'State', 'OK', 'Fail', 'Rel', 'Avg', 'Last', 'Hold']),
        'headers: ' + JSON.stringify(data.headers));
      check('one-row-per-deployment', rows.length === 4, 'rows: ' + rows.length);
      check('state-up', byRoute['alpha/up'] && byRoute['alpha/up'].state === 'up',
        'alpha state: ' + (byRoute['alpha/up'] || {}).state);
      check('state-down', byRoute['beta/down'] && byRoute['beta/down'].state === 'down',
        'beta state: ' + (byRoute['beta/down'] || {}).state);
      check('cooldown-beats-unavailable',
        byRoute['gamma/held'] && byRoute['gamma/held'].state === 'held',
        'gamma state: ' + (byRoute['gamma/held'] || {}).state);
      check('unobserved-is-unknown',
        byRoute['delta/cold'] && byRoute['delta/cold'].state === 'unknown',
        'delta state: ' + (byRoute['delta/cold'] || {}).state);
      check('latency-joined',
        byRoute['alpha/up'] && byRoute['alpha/up'].cells[5] === '123.4',
        'alpha avg: ' + (byRoute['alpha/up'] || {}).cells?.[5]);
      check('latency-joined-second',
        byRoute['beta/down'] && byRoute['beta/down'].cells[5] === '50',
        'beta avg: ' + (byRoute['beta/down'] || {}).cells?.[5]);
      check('unknown-is-em-dash-not-zero',
        byRoute['delta/cold'] && [2, 3, 4, 5, 6, 7].every(i => byRoute['delta/cold'].cells[i] === emDash),
        'delta cells: ' + JSON.stringify((byRoute['delta/cold'] || {}).cells));
      check('severity-order',
        rows.map(r => r.route).join(',') === 'beta/down,gamma/held,delta/cold,alpha/up',
        'order: ' + rows.map(r => r.route).join(','));
      const hold = byRoute['gamma/held'] ? parseInt(byRoute['gamma/held'].cells[7], 10) : NaN;
      check('hold-seconds', hold > 100 && hold <= 120, 'hold: ' + hold);
      check('up-counters', byRoute['alpha/up'] && byRoute['alpha/up'].cells[2] === '10'
        && byRoute['alpha/up'].cells[3] === '0' && byRoute['alpha/up'].cells[4] === '0',
        'alpha cells: ' + JSON.stringify((byRoute['alpha/up'] || {}).cells));
    }

    const failed = checks.filter(c => !c.ok);
    console.log(JSON.stringify({ scenario: SCENARIO, rows, checks }, null, 2));
    if (failed.length) { console.error('FAILED: ' + failed.map(c => c.id).join(', ')); return 1; }
    console.error(`PASS: ${checks.length}/${checks.length} checks (${SCENARIO})`);
    return 0;
  } finally {
    chrome.kill('SIGTERM');
    server.close();
  }
}

// Pipes on POSIX are async: process.exit() drops buffered stdout. Wait for the flush first.
const flushOut = () => new Promise((res) => {
  if (process.stdout.writableLength === 0) { res(); return; }
  process.stdout.write('', () => res());
});
main().then(async (c) => { await flushOut(); process.exit(c); })
  .catch((e) => { console.error('ERROR: ' + e.message); process.exit(2); });
