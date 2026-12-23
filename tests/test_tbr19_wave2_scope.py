"""TBR-19 Wave 2 (WP-04 request drawer + WP-03 Models view) — client behaviour.

Node-executed probes over the pure dashboard functions, plus static checks on
the markup they build: outcome derivation (all five rules including the seeded
rows), the request CSV bytes, the #requests hash grammar, the drawer's
candidate rulings and privacy line, the Models view contract, and the seeded
trace fixture. No new storage key, no write, no fetch beyond the polled read.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = ROOT / "web" / "dashboard"


def read(name: str) -> str:
    return (DASHBOARD_DIR / name).read_text(encoding="utf-8")


def _strip_function(js: str, name: str) -> str:
    marker = "function " + name + "("
    start = js.find(marker)
    if start == -1:
        return ""
    brace = js.find("{", start)
    if brace == -1:
        return ""
    depth = 0
    for i in range(brace, len(js)):
        if js[i] == "{":
            depth += 1
        elif js[i] == "}":
            depth -= 1
            if depth == 0:
                return js[start : i + 1]
    return ""


# A very small DOM: enough for el(), clear(), appendChild(), attributes and
# the textContent a drawer or a panel builds. Nothing here talks to a network.
DOM_STUB = r"""
const __out = [];
class __Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attrs = {};
    this.className = "";
    this._text = "";
    this.listeners = {};
    this.parent = null;
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) {
    return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null;
  }
  appendChild(c) {
    if (c && c.__frag) { for (const x of c.children) this.appendChild(x); return c; }
    c.parent = this;
    this.children.push(c);
    return c;
  }
  removeChild(c) {
    const i = this.children.indexOf(c);
    if (i !== -1) this.children.splice(i, 1);
    c.parent = null;
    return c;
  }
  get firstChild() { return this.children[0] || null; }
  get childNodes() { return this.children; }
  get textContent() {
    if (this.children.length) return this.children.map((c) => c.textContent).join("");
    return this._text;
  }
  set textContent(v) { this.children = []; this._text = String(v); }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  set id(v) { this.attrs.id = v; }
  get id() { return this.attrs.id || ""; }
  get value() { return this.attrs.value || ""; }
  set value(v) { this.attrs.value = String(v); }
  querySelectorAll(sel) { return __walk(this).filter((n) => __matches(n, sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  contains(n) {
    let p = n;
    while (p) { if (p === this) return true; p = p.parent; }
    return false;
  }
  focus() { globalThis.document.activeElement = this; }
  getClientRects() { return [1]; }
  click() { __out.push({ download: this.download }); }
}
function __walk(n) {
  const out = [];
  const go = (x) => { for (const c of x.children) { out.push(c); go(c); } };
  go(n);
  return out;
}
function __matches(n, sel) {
  sel = sel.trim();
  if (sel.startsWith("#")) return n.id === sel.slice(1);
  const m = sel.match(/^([a-z]*)(?:\.([a-z-]+))?(?:\[([a-z-]+)="([^"]*)"\])?$/i);
  if (!m) return false;
  if (m[1] && n.tagName !== m[1].toUpperCase()) return false;
  if (m[2] && !n.className.split(/\s+/).includes(m[2])) return false;
  if (m[3] && n.getAttribute(m[3]) !== m[4]) return false;
  return true;
}
globalThis.document = {
  activeElement: null,
  listeners: {},
  createElement: (t) => new __Node(t),
  createDocumentFragment: () => ({
    __frag: true, children: [], appendChild(c) { this.children.push(c); return c; },
  }),
  getElementById: (id) => globalThis.__byId[id] || null,
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
  dispatchEvent() {},
  body: { appendChild() {}, removeChild() {} },
};
globalThis.Blob = class Blob { constructor(parts) { this.parts = parts; } };
globalThis.URL = {
  createObjectURL: (b) => { globalThis.__last = b.parts.join(""); return "blob:x"; },
  revokeObjectURL: () => {},
};
globalThis.toast = (m) => { __out.push({ toast: m }); };
globalThis.window = { setTimeout: () => {}, location: { hash: "" } };
globalThis.__out = __out;
"""

PURE = (
    "isObj",
    "num",
    "pick",
    "fmt",
    "el",
    "clear",
    "twoDigit",
    "localDayString",
    "csvCell",
    "downloadCSV",
    "traceOutcome",
    "traceOutcomeSymbol",
    "exportRequestsCSV",
    "parseTraceQuery",
    "candidateRuling",
    "drawerDl",
    "drawerRow",
    "drawerSection",
    "buildDrawer",
    "stateOf",
    "toneClass",
    "stateWord",
)


def _run_js(
    tmp_path: Path, function_names: tuple[str, ...], driver: str, state_extra: str = ""
) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = read("dashboard.js")
    parts = [
        DOM_STUB,
        'var DASH = "\u2014";\n'
        'var state = { traceOlder: [], traceOlderDone: true, drawerShownId: "" }; '
        + state_extra
        + "\n",
        'globalThis.__byId = { "drawer-root": new __Node("div") };\n',
        'var drawerRootEl = globalThis.__byId["drawer-root"];\n',
    ]
    for name in function_names:
        body = _strip_function(js, name)
        assert body, f"{name}() is missing from dashboard.js"
        if name == "buildDrawer":
            body = body.replace("document.getElementById(", "getElementById(")
        parts.append(body)
    parts.append('function getElementById(id) { return globalThis.__byId[id] || null; }\n')
    parts.append("function when(iso) { return String(iso || '').slice(11, 19); }\n")
    parts.append("function tracesLoadMore() {}\n")
    parts.append("function closeTraceDrawer() {}\n")
    parts.append(driver)
    script = tmp_path / "probe.js"
    script.write_text("\n".join(parts), encoding="utf-8")
    proc = subprocess.run([node, str(script)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


SEEDED = """
const rows = {
  failed: { level: "error", status: 502, failure_category: "timeout",
    deployment: "sabiroute-openai", attempts: 1 },
  fallback: { level: "info", status: 200, deployment: "sabiroute-gemini", attempts: 2,
    capability_excluded: { "sabiroute-local": ["tool_use"] }, unhealthy: ["sabiroute-madeup"] },
  served: { level: "info", status: 200, deployment: "sabiroute-groq", attempts: 1 },
  excluded: { level: "info", deployment: null,
    capability_excluded: { a: ["vision"], b: ["tool_use"] } },
  unknown: { level: "info", deployment: null },
};
"""


def test_trace_outcome_covers_all_five_rules(tmp_path):
    driver = SEEDED + r"""
const out = {};
for (const k of Object.keys(rows)) out[k] = traceOutcome(rows[k]);
out.bare = traceOutcome({});
out.warn = traceOutcome({ level: "warn", status: 429 });
out.noAtt = traceOutcome({ level: "info", deployment: "x" });
console.log(JSON.stringify(out));
"""
    r = _run_js(tmp_path, ("isObj", "traceOutcome"), driver)
    assert r["failed"] == {"word": "Failed", "detail": "timeout"}
    assert r["fallback"] == {"word": "Fallback ×1", "detail": "—"}
    assert r["served"] == {"word": "Served", "detail": "—"}
    assert r["excluded"] == {"word": "Capability-excluded", "detail": "2 excluded"}
    assert r["unknown"] == {"word": "—", "detail": "unknown"}
    assert r["bare"] == {"word": "—", "detail": "unknown"}
    assert r["warn"] == {"word": "Failed", "detail": "HTTP 429"}
    assert r["noAtt"] == {"word": "—", "detail": "unknown"}


def test_export_requests_csv_bytes_null_blank_and_escaping(tmp_path):
    driver = SEEDED + r"""
const list = [
  { ts: "2026-12-22T10:00:00Z", request_id: "trc-failed-001", level: "error", status: 502,
    failure_category: "timeout", deployment: "sabiroute-openai", attempts: 1,
    latency_ms: 2245, total_tokens: null, actual_cost_usd: null,
    prompt_tokens: null, completion_tokens: null },
  { ts: "2026-12-22T10:00:01Z", request_id: "id,with\"comma", level: "info",
    deployment: "sabiroute-gemini",
    attempts: 2, latency_ms: 810, total_tokens: 110, actual_cost_usd: "0.0012", prompt_tokens: 80,
    completion_tokens: 30, capability_excluded: { x: ["tool_use"] } },
];
exportRequestsCSV(list);
console.log(JSON.stringify({ csv: globalThis.__last, out: __out }));
"""
    r = _run_js(tmp_path, PURE, driver)
    lines = r["csv"].split("\n")
    assert lines[0] == (
        "ts,request_id,level,outcome,deployment,attempts,latency_ms,total_tokens,"
        "actual_cost_usd,prompt_tokens,completion_tokens"
    )
    assert lines[1] == (
        "2026-12-22T10:00:00Z,trc-failed-001,error,Failed,sabiroute-openai,1,2245,,,,"
    )
    assert lines[2] == (
        '2026-12-22T10:00:01Z,"id,with""comma",info,Fallback ×1,sabiroute-gemini,'
        "2,810,110,0.0012,80,30"
    )
    dl = [o for o in r["out"] if "download" in o]
    assert dl and dl[0]["download"].startswith("sabiroute-requests-")
    assert dl[0]["download"].endswith(".csv")


def test_parse_trace_query_filters_and_ignores_unknown(tmp_path):
    driver = r"""
const a = parseTraceQuery("level=error&q=timeout&since=1h&pause=x&before=2026");
const b = parseTraceQuery("level=bogus&since=forever");
const c = parseTraceQuery("q=trc-fallback-002&since=2026-12-22T10:00:00Z");
console.log(JSON.stringify({ a, b, c }));
"""
    r = _run_js(tmp_path, ("parseTraceQuery",), driver)
    assert r["a"] == {"level": "error", "since": "1h", "q": "timeout"}
    assert r["b"] == {"level": "all", "since": "", "q": ""}
    assert r["c"] == {"level": "all", "since": "2026-12-22T10:00:00Z", "q": "trc-fallback-002"}


def test_candidate_rulings_winner_excluded_unhealthy_not_chosen(tmp_path):
    driver = SEEDED + r"""
const fb = Object.assign({
  candidates: ["sabiroute-openai", "sabiroute-gemini", "sabiroute-local",
    "sabiroute-madeup", "other"],
}, rows.fallback);
const both = Object.assign({ candidates: ["sabiroute-local"] },
  { level: "info", deployment: "sabiroute-gemini", attempts: 1,
    capability_excluded: { "sabiroute-local": ["tool_use"] }, unhealthy: ["sabiroute-local"] });
const failed = Object.assign({ candidates: ["sabiroute-openai", "sabiroute-gemini"] }, rows.failed);
const out = {
  fb: fb.candidates.map((c) => candidateRuling(fb, c)),
  both: candidateRuling(both, "sabiroute-local"),
  failed: failed.candidates.map((c) => candidateRuling(failed, c)),
};
console.log(JSON.stringify(out));
"""
    r = _run_js(tmp_path, ("isObj", "candidateRuling"), driver)
    assert r["fb"] == [
        "not reached / not chosen",
        "Served",
        "capability excluded (tool_use)",
        "unhealthy / held",
        "not reached / not chosen",
    ]
    # capability-excluded wins over unhealthy when both apply
    assert r["both"] == "capability excluded (tool_use)"
    assert r["failed"] == ["Failed", "not reached / not chosen"]


def test_drawer_renders_sections_rulings_privacy_and_missing_window(tmp_path):
    driver = SEEDED + r"""
const row = Object.assign({
  request_id: "trc-fallback-002", ts: "2026-12-22T10:00:01Z", protocol: "chat.completions",
  surface: "chat.completions", policy: "coding", selection_reason: "measured", latency_ms: 810,
  prompt_tokens: 80, completion_tokens: 30, total_tokens: 110, actual_cost_usd: "0.0012",
  candidates: ["sabiroute-openai", "sabiroute-gemini", "sabiroute-local"],
  unhealthy: ["sabiroute-madeup"],
}, rows.fallback);
buildDrawer("trc-fallback-002", row);
const root = globalThis.__byId["drawer-root"];
const d = root.children[0];
const text = d.textContent;
buildDrawer("does-not-exist", null);
const miss = root.children[0].textContent;
console.log(JSON.stringify({
  role: d.getAttribute("role"),
  modal: d.getAttribute("aria-modal"),
  labelledby: d.getAttribute("aria-labelledby"),
  text,
  miss,
}));
"""
    # "Not in the current window." is only the fallback while older pages can
    # still be asked for; once traceOlderDone the Load more control is hidden.
    r = _run_js(tmp_path, PURE, driver, state_extra="state.traceOlderDone = false;")
    assert r["role"] == "dialog"
    assert r["modal"] is None  # non-modal
    assert r["labelledby"] == "drawer-title"
    t = r["text"]
    for needle in (
        "Request trc-fallback-002",
        "Fallback ×1",
        "Outcome", "Decision", "Timing", "Usage and cost", "Privacy",
        "capability excluded (tool_use)",
        "unhealthy / held",
        "not reached / not chosen",
        "Per-attempt timing is not recorded by the server.",
        "This is a routing trace, not a transcript. No prompt or completion is stored.",
    ):
        assert needle in t, needle
    assert "Not in the current window." in r["miss"]
    assert "Load more" in r["miss"]


def test_drawer_null_cost_shows_price_unknown(tmp_path):
    driver = SEEDED + r"""
const row = Object.assign({
  request_id: "trc-failed-001", ts: "2026-12-22T10:00:00Z", protocol: "chat.completions",
  policy: "coding", selection_reason: "measured", latency_ms: 2245,
  prompt_tokens: null, completion_tokens: null, total_tokens: null, actual_cost_usd: null,
  candidates: ["sabiroute-openai", "sabiroute-gemini"],
}, rows.failed);
buildDrawer("trc-failed-001", row);
const text = globalThis.__byId["drawer-root"].children[0].textContent;
console.log(JSON.stringify({ text }));
"""
    r = _run_js(tmp_path, PURE, driver)
    assert "price unknown" in r["text"]
    assert "Failed" in r["text"]
    assert "timeout" in r["text"]


def test_wave2_markup_contract_static():
    js = read("dashboard.js")
    html = read("index.html")
    css = read("dashboard.css")
    # Endpoint + retention + view entry + render branch
    assert re.search(r'models:\s*"/admin/models"', js)
    ret = re.search(r"var RETAINED = \{(.*?)\};", js, re.DOTALL)
    assert ret and re.search(r"models:\s*1", ret.group(1))
    assert (
        '{ id: "models", group: "Routes", title: "Models", '
        'sub: "Logical models and deployments", icon: "hub" }'
    ) in js
    assert 'else if (state.view === "models") { renderModels(); }' in js
    # Drawer root is a static sibling outside .shell / #stage
    assert '<div id="drawer-root"></div>' in html
    assert '</div>\n<div id="drawer-root">' in html
    # No aria-modal, no inert, no new storage key in the Wave 2 block
    w2_start = js.find("TBR-19 WP-04: outcome, request drawer, request CSV")
    w2_end = js.find('downloadCSV("sabiroute-requests-"', w2_start)
    assert w2_end != -1
    assert w2_start != -1 and w2_end > w2_start
    block = js[w2_start:w2_end]
    assert 'setAttribute("aria-modal"' not in block
    assert "localStorage." not in block
    assert "sessionStorage." not in block
    assert "fetch(" not in block
    assert "getJSON(" not in block
    # The privacy sentence appears verbatim
    privacy = "This is a routing trace, not a transcript. No prompt or completion is stored."
    assert js.count(privacy) >= 1
    # Models view: tablist, tab, tabpanel, select, data-deployment link
    m_start = js.find("TBR-19 WP-03: Models view")
    m_end = js.find("/* ---------- FS-014", m_start)
    mblock = js[m_start:m_end]
    assert 'setAttribute("role", "tablist")' in mblock
    assert 'setAttribute("aria-label", "Logical models")' in mblock
    assert 'setAttribute("role", "tab")' in mblock
    assert 'setAttribute("role", "tabpanel")' in mblock
    assert 'aria-label", "Logical model"' in mblock
    assert 'a.href = "#routes?tab=deployments"' in mblock
    assert 'setAttribute("data-deployment"' in mblock
    assert "Price unknown" in mblock
    assert "Loading logical models…" in mblock
    assert "localStorage." not in mblock and "fetch(" not in mblock and "getJSON(" not in mblock
    # CSS: narrow breakpoint swaps tabs for the select; drawer width cap
    assert "width: min(480px, 100vw)" in css
    assert ".models-tabs { display: none; }" in css
    assert ".models-select { display: block; }" in css


def test_seed_traces_records_three_fixture_ids_and_folds_row_two():
    src = (ROOT / "scripts" / "phase15_browser_verify.py").read_text(encoding="utf-8")
    ns: dict = {"__file__": str(ROOT / "scripts" / "phase15_browser_verify.py")}
    # Load only the fixture function symbols without executing main().
    mod_src = src.split("def main() -> int:")[0]
    exec(compile(mod_src, "phase15_browser_verify.py", "exec"), ns)  # noqa: S102
    ns["seed_traces"]()
    from sabiroute.monitoring.request_log import REQUEST_LOG

    snap = REQUEST_LOG.snapshot()
    ids = [r["request_id"] for r in snap]
    assert ids == ["trc-served-003", "trc-fallback-002", "trc-failed-001"]
    by_id = {r["request_id"]: r for r in snap}
    fb = by_id["trc-fallback-002"]
    assert fb["candidates"] == ["sabiroute-openai", "sabiroute-gemini", "sabiroute-local"]
    assert fb["capability_excluded"] == {"sabiroute-local": ["tool_use"]}
    assert fb["unhealthy"] == ["sabiroute-madeup"]
    assert fb["policy"] == "coding"
    assert fb["selection_reason"] == "measured"
    assert fb["attempts"] == 2
    assert fb["actual_cost_usd"] == "0.0012"
    failed = by_id["trc-failed-001"]
    assert failed["level"] == "error" and failed["actual_cost_usd"] is None
    assert failed["failure_category"] == "timeout"
    assert by_id["trc-served-003"]["level"] == "info"
