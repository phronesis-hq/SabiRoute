"""TBR-19 Wave 3 (WP-02 navigation regroup + Routes workspace, WP-10 visual
consistency) — client behaviour and contract.

Node-executed probes over the pure dashboard functions the wave adds or
changes: the `#routes?tab=` query grammar, the six legacy aliases resolved in
place (never through history.replaceState), the `dataTable()` builder, and a
contrast function over the four `--text-3` pairs of the spec. Static checks
pin the markup contract and the cross-file harness contract.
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
HARNESS = ROOT / "scripts" / "phase15_a11y_tree_verify.mjs"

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

def _var_block(js: str, name: str, closer: str) -> str:
    """The source of `var NAME = ...<closer>;` with balanced brackets."""
    start = js.find("var " + name + " = ")
    assert start != -1, f"{name} is missing"
    eq = js.find("=", start)
    rest = js[eq + 1 :]
    opener = "[" if rest.lstrip().startswith("[") else "{"
    end = js.find(opener, eq)
    depth = 0
    for i in range(end, len(js)):
        if js[i] == opener:
            depth += 1
        elif js[i] == closer:
            depth -= 1
            if depth == 0:
                return js[start : i + 1] + ";"
    raise AssertionError(f"{name} is not closed")

DOM_STUB = r"""
const __out = [];
class __Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.nodeType = 1;
    this.children = [];
    this.attrs = {};
    this.className = "";
    this._text = "";
    this.listeners = {};
    this.parent = null;
  }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "class") this.className = String(v); }
  getAttribute(k) {
    return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null;
  }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  removeChild(c) {
    const i = this.children.indexOf(c);
    if (i !== -1) this.children.splice(i, 1);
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
  querySelectorAll(sel) { return __walk(this).filter((n) => __matches(n, sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  focus() { globalThis.document.activeElement = this; }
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
  createElement: (t) => new __Node(t),
  getElementById: () => null,
  addEventListener() {},
  dispatchEvent() {},
  body: { appendChild() {}, removeChild() {} },
};
globalThis.__out = __out;
globalThis.__historyCalls = [];
globalThis.history = {
  replaceState() { globalThis.__historyCalls.push("replaceState"); },
  pushState() { globalThis.__historyCalls.push("pushState"); },
  back() { globalThis.__historyCalls.push("back"); },
  forward() { globalThis.__historyCalls.push("forward"); },
};
globalThis.window = { setTimeout: () => {}, location: { hash: "" } };
"""

def _run_node(tmp_path: Path, parts: list[str], driver: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    script = tmp_path / "probe.js"
    script.write_text("\n".join(parts) + "\n" + driver, encoding="utf-8")
    proc = subprocess.run([node, str(script)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])

def _router_parts() -> list[str]:
    js = read("dashboard.js")
    parts = [DOM_STUB]
    specs = (("VIEWS", "]"), ("GROUPS", "]"), ("ROUTES_TABS", "]"), ("ROUTE_ALIASES", "}"))
    for name, closer in specs:
        parts.append(_var_block(js, name, closer))
    parts.append('var DASH = "\u2014";')
    parts.append(
        'var state = { view: "", routesTab: "", traceOpenId: "", traceLevel: "all", '
        'traceSince: "", traceQuery: "", traceOlder: [], traceOlderDone: false, '
        'traceHashReload: false, data: { console: { seat_dashboard_enabled: false } } };'
    )
    parts.append('var ENDPOINTS = {};')
    parts.append("function tracePath() { return '/x'; }")
    for name in (
        "gatedViewOff",
        "seatDashboardEnabled",
        "applyTraceQuery",
        "parseHashQuery",
        "validRoutesTab",
        "routeFromHash",
    ):
        body = _strip_function(js, name)
        assert body, f"{name}() is missing from dashboard.js"
        parts.append(body)
    parts.append(_strip_function(js, "parseTraceQuery"))
    return parts

# ---------------------------------------------------------------- WP-02: hash

def test_wave3_parse_hash_query_grammar(tmp_path: Path) -> None:
    driver = r"""
const cases = ["tab=radar", "tab=radar&x=1", "tab=", "tab=%20radar", "x=1",
  "tab=deployments&tab=chains", "", "tab=radar+1", "focus=abc", "tab=radar&focus=abc"];
const out = {};
for (const c of cases) out[c] = parseHashQuery(c);
console.log(JSON.stringify(out));
"""
    res = _run_node(tmp_path, _router_parts(), driver)
    assert res["tab=radar"] == {"tab": "radar"}
    assert res["tab=radar&x=1"] == {"tab": "radar"}
    assert res["tab="] == {"tab": ""}
    assert res["tab=%20radar"] == {"tab": " radar"}
    assert res["x=1"] == {"tab": ""}
    assert res["tab=deployments&tab=chains"] == {"tab": "chains"}
    assert res[""] == {"tab": ""}
    assert res["tab=radar+1"] == {"tab": "radar 1"}
    # `focus=<deployment>` is deferred by the owner: the key is ignored.
    assert res["focus=abc"] == {"tab": ""}
    assert res["tab=radar&focus=abc"] == {"tab": "radar"}

def test_wave3_valid_routes_tab_falls_back_to_deployments(tmp_path: Path) -> None:
    driver = r"""
const out = {};
for (const id of ["deployments", "radar", "providers", "cooldowns", "chains",
  "capabilities", " radar", "bogus", "", null, undefined, "routing", "tools"]) {
  out[String(id)] = validRoutesTab(id);
}
console.log(JSON.stringify(out));
"""
    res = _run_node(tmp_path, _router_parts(), driver)
    for ok in ("deployments", "radar", "providers", "cooldowns", "chains", "capabilities"):
        assert res[ok] == ok
    for bad in (" radar", "bogus", "", "null", "undefined", "routing", "tools"):
        assert res[bad] == "deployments", bad

def test_wave3_route_from_hash_aliases_resolve_in_place(tmp_path: Path) -> None:
    driver = r"""
function at(hash, seatsOn) {
  state.data = { console: { seat_dashboard_enabled: !!seatsOn } };
  state.view = ""; state.routesTab = ""; state.traceLevel = "all";
  globalThis.__historyCalls.length = 0;
  window.location.hash = "#" + hash;
  const before = window.location.hash;
  routeFromHash();
  return {
    view: state.view, tab: state.routesTab, level: state.traceLevel,
    hashBefore: before, hashAfter: window.location.hash,
    history: globalThis.__historyCalls.slice(),
  };
}
const out = {};
for (const h of ["routing", "radar", "providers", "cooldowns", "chains", "tools",
  "routes", "routes?tab=deployments", "routes?tab=radar", "routes?tab=radar&x=1",
  "routes?tab=", "routes?tab=bogus", "routes?tab=%20radar",
  "routes?tab=deployments&tab=chains", "routes?tab=capabilities&focus=abc",
  "requests?level=error", "traces", "traces/trc-served-003", "models",
  "overview", "bogus"]) out[h] = at(h, false);
out["seats-off"] = at("seats", false);
out["seats-on"] = at("seats", true);
out["plugins-off"] = at("plugins", false);
out["plugins-on"] = at("plugins", true);
console.log(JSON.stringify(out));
"""
    res = _run_node(tmp_path, _router_parts(), driver)
    aliases = {
        "routing": "deployments",
        "radar": "radar",
        "providers": "providers",
        "cooldowns": "cooldowns",
        "chains": "chains",
        "tools": "capabilities",
    }
    for hash_, tab in aliases.items():
        r = res[hash_]
        assert r["view"] == "routes" and r["tab"] == tab, (hash_, r)
        # Resolved in place: the hash is never rewritten and history is untouched.
        assert r["hashAfter"] == "#" + hash_
        assert r["history"] == []
    assert res["routes"]["view"] == "routes" and res["routes"]["tab"] == "deployments"
    assert res["routes?tab=deployments"]["tab"] == "deployments"
    assert res["routes?tab=radar"]["view"] == "routes"
    assert res["routes?tab=radar"]["tab"] == "radar"
    assert res["routes?tab=radar&x=1"]["tab"] == "radar"
    assert res["routes?tab="]["tab"] == "deployments"
    assert res["routes?tab=bogus"]["tab"] == "deployments"
    assert res["routes?tab=%20radar"]["tab"] == "deployments"
    assert res["routes?tab=deployments&tab=chains"]["tab"] == "chains"
    assert res["routes?tab=capabilities&focus=abc"]["tab"] == "capabilities"
    for h, r in res.items():
        # synthetic keys (seats-off, ...) are not hashes; every case must still
        # have left history and the hash alone
        assert r["history"] == [], f"{h} touched history: {r['history']}"
        if "-off" not in h and "-on" not in h:
            assert r["hashAfter"] == "#" + h
    # The Traffic view and the trace drawer hashes are untouched by the regroup.
    assert res["requests?level=error"]["view"] == "traces"
    assert res["requests?level=error"]["level"] == "error"
    assert res["traces"]["view"] == "traces"
    assert res["traces/trc-served-003"]["view"] == "traces"
    assert res["models"]["view"] == "models"
    assert res["overview"]["view"] == "overview"
    assert res["bogus"]["view"] == "overview"
    # Gated views stay gated.
    assert res["seats-off"]["view"] == "overview"
    assert res["seats-on"]["view"] == "seats"
    assert res["plugins-off"]["view"] == "overview"
    assert res["plugins-on"]["view"] == "plugins"

# ---------------------------------------------------------------- WP-10: dataTable

def _datatable_parts() -> list[str]:
    js = read("dashboard.js")
    parts = [DOM_STUB, 'var DASH = "\u2014";']
    for name in ("el", "dataTable"):
        body = _strip_function(js, name)
        assert body, f"{name}() is missing from dashboard.js"
        parts.append(body)
    return parts

def test_wave3_data_table_builds_equivalent_rows_and_never_zeroes_null(tmp_path: Path) -> None:
    driver = r"""
const cols = [
  { key: "name", label: "Name" },
  { key: "n", label: "N", num: true },
  { key: "pct", label: "Pct", num: true,
    cell: (r) => r.pct === null || r.pct === undefined ? null : r.pct + "%" },
  { key: "node", label: "Node", cell: (r) => {
    const d = document.createElement("td");
    d.className = "custom";
    d.textContent = r.name;
    return d;
  } },
];
const rows = [
  { name: "alpha", n: 3, pct: 12 },
  { name: "beta", n: null, pct: null },
  { name: "gamma", n: 0, pct: undefined },
];
const seenOnRow = [];
const wrap = dataTable(cols, rows, {
  rowKey: (r) => r.name,
  rowAttrs: (r) => ({ "data-name": r.name, "tabindex": "0", "skip": r.n === null ? null : "x" }),
  onRow: (r, tr) => seenOnRow.push([r.name, tr.tagName, tr.getAttribute("data-name")]),
});
const table = wrap.firstChild;
const thead = table.children[0];
const tbody = table.children[1];
const rowsOut = tbody.children.map((tr) => ({
  attrs: tr.attrs,
  cells: tr.children.map((td) => ({ tag: td.tagName, cls: td.className, text: td.textContent })),
}));
const empty = dataTable(cols, [], { empty: "Nothing here yet." });
const mkNode = () => {
  const d = document.createElement("div");
  d.className = "empty";
  d.textContent = "node empty";
  return d;
};
const emptyNode = dataTable(cols, [], { empty: mkNode() });
const emptyBare = dataTable(cols, []);
console.log(JSON.stringify({
  wrapCls: wrap.className, wrapTag: wrap.tagName,
  tableTag: table.tagName, tableCls: table.className,
  heads: thead.children[0].children.map((th) => ({ cls: th.className, text: th.textContent })),
  rows: rowsOut, seenOnRow,
  empty: {
    tag: empty.firstChild.tagName,
    cls: empty.firstChild.className,
    text: empty.firstChild.textContent,
  },
  emptyNode: {
    tag: emptyNode.firstChild.tagName,
    cls: emptyNode.firstChild.className,
    text: emptyNode.firstChild.textContent,
  },
  emptyBare: { children: emptyBare.children.length },
}));
"""
    res = _run_node(tmp_path, _datatable_parts(), driver)
    assert res["wrapTag"] == "DIV" and res["wrapCls"] == "table-wrap"
    assert res["tableTag"] == "TABLE" and res["tableCls"] == "data"
    assert res["heads"] == [
        {"cls": "", "text": "Name"},
        {"cls": "num", "text": "N"},
        {"cls": "num", "text": "Pct"},
        {"cls": "", "text": "Node"},
    ]
    assert len(res["rows"]) == 3
    first, second, third = res["rows"]
    assert [c["text"] for c in first["cells"]] == ["alpha", "3", "12%", "alpha"]
    assert first["cells"][1]["cls"] == "num" and first["cells"][2]["cls"] == "num"
    assert first["cells"][3]["cls"] == "custom"
    # null and undefined render the em dash, never 0.
    assert [c["text"] for c in second["cells"]] == ["beta", "\u2014", "\u2014", "beta"]
    assert third["cells"][1]["text"] == "0", "a real zero must still print as 0"
    assert third["cells"][2]["text"] == "\u2014"
    # rowKey / rowAttrs / onRow
    assert first["attrs"]["data-key"] == "alpha"
    assert first["attrs"]["tabindex"] == "0"
    assert first["attrs"]["skip"] == "x"
    assert "skip" not in second["attrs"], "a null attribute value is skipped, not stringified"
    assert res["seenOnRow"] == [
        ["alpha", "TR", "alpha"], ["beta", "TR", "beta"], ["gamma", "TR", "gamma"],
    ]
    assert res["empty"] == {"tag": "DIV", "cls": "empty", "text": "Nothing here yet."}
    assert res["emptyNode"] == {"tag": "DIV", "cls": "empty", "text": "node empty"}
    assert res["emptyBare"]["children"] == 0

def test_wave3_data_table_is_text_only_and_pure(tmp_path: Path) -> None:
    js = read("dashboard.js")
    body = _strip_function(js, "dataTable")
    assert body
    for marker in ('.innerHTML', ".outerHTML", "insertAdjacentHTML", "document.write"):
        assert marker not in body, marker
    for marker in ("fetch(", "getJSON(", "localStorage", "sessionStorage", "XMLHttpRequest"):
        assert marker not in body, marker
    driver = r"""
const cols = [{ key: "v", label: "V" }];
const payload = '<img src=x onerror="alert(1)">';
const wrap = dataTable(cols, [{ v: payload }]);
const td = wrap.firstChild.children[1].children[0].children[0];
console.log(JSON.stringify({ text: td.textContent, children: td.children.length }));
"""
    res = _run_node(tmp_path, _datatable_parts(), driver)
    assert res["text"] == '<img src=x onerror="alert(1)">'
    assert res["children"] == 0

def test_wave3_data_table_adopted_by_pricing_costs_traces_keys() -> None:
    js = read("dashboard.js")
    assert "function dataTable(" in js
    for name in ("buildPricingPanel", "buildCostsPanel", "buildTracesPanel", "buildKeysPanel"):
        body = _strip_function(js, name)
        assert body, f"{name} is missing"
        assert "dataTable(" in body, f"{name} does not use the shared dataTable()"
        assert 'el("table", "data"' not in body, f"{name} still builds its own table"
        assert 'el("tbody")' not in body, f"{name} still builds its own tbody"
    traces = _strip_function(js, "buildTracesPanel")
    assert '"data-request-id"' in traces and '"tabindex": "0"' in traces
    assert 'traceEl.setAttribute("tabindex", "-1")' in traces
    assert '"class": "trace-row"' in traces

# ---------------------------------------------------------------- WP-10: contrast

def _hex(lit: str) -> tuple[float, float, float]:
    h = lit.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]

def _lum(rgb: tuple[float, float, float]) -> float:
    def chan(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def _contrast(fg: str, bg: str) -> float:
    a, b = _lum(_hex(fg)), _lum(_hex(bg))
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)

def _token_block(css: str, selector: str) -> str:
    start = css.index(selector)
    brace = css.index("{", start)
    depth = 0
    for i in range(brace, len(css)):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                return css[brace:i]
    raise AssertionError(selector)

def _tok(block: str, name: str) -> str:
    m = re.search(r"--" + re.escape(name) + r"\s*:\s*(#[0-9A-Fa-f]{6})\s*;", block)
    assert m, f"--{name} not found as a hex literal"
    return m.group(1)

def test_wave3_text3_tokens_and_contrast() -> None:
    css = read("dashboard.css")
    dark = _token_block(css, ":root {")
    light = _token_block(css, ':root[data-theme="light"] {')
    assert _tok(dark, "text-3") == "#8E8E86"
    assert _tok(light, "text-3") == "#66665F"
    for surface in ("panel", "panel-2", "panel-3", "canvas-2", "canvas"):
        dk = _contrast(_tok(dark, "text-3"), _tok(dark, surface))
        lt = _contrast(_tok(light, "text-3"), _tok(light, surface))
        assert dk >= 5.0, f"dark --text-3 on --{surface} is {dk:.2f}:1, below 5.0"
        assert lt >= 4.5, f"light --text-3 on --{surface} is {lt:.2f}:1, below 4.5"
        # the lift is a strict improvement over the pre-Wave-3 literals
        assert dk > _contrast("#82827A", _tok(dark, surface))
        assert lt > _contrast("#6E6E66", _tok(light, surface))

# ---------------------------------------------------------------- static contract

def test_wave3_registry_seven_groups_seventeen_destinations() -> None:
    js = read("dashboard.js")
    groups = _var_block(js, "GROUPS", "]")
    labels = re.findall(r'label:\s*"([^"]+)"', groups)
    assert labels == [
        "Overview", "Traffic", "Routes", "Usage", "Access", "Configuration", "Developer",
    ]
    views_src = _var_block(js, "VIEWS", "]")
    rows = re.findall(
        r'\{\s*id:\s*"([^"]+)",\s*group:\s*"([^"]+)",\s*title:\s*"([^"]+)",\s*sub:\s*"[^"]*",\s*icon:\s*"([^"]+)"\s*\}',
        views_src,
    )
    assert len(rows) == 17, [r[0] for r in rows]
    ids = [r[0] for r in rows]
    assert len(set(ids)) == 17
    assert set(ids) == {
        "overview", "traces", "errors", "latency", "routes", "models", "tokens",
        "spend", "keys", "endpoints", "flags", "playground", "seats", "plugins",
        "protocol", "webhooks", "compare",
    }
    for folded in ("routing", "radar", "providers", "cooldowns", "chains", "tools"):
        assert folded not in ids, f"{folded} is still a top-level destination"
    by_group: dict[str, list[str]] = {}
    for vid, group, _title, _icon in rows:
        assert group in labels, f"{vid} is in unknown group {group!r}"
        by_group.setdefault(group, []).append(vid)
    assert by_group["Overview"] == ["overview"]
    assert by_group["Traffic"] == ["traces", "errors", "latency"]
    assert by_group["Routes"] == ["routes", "models"]
    assert by_group["Usage"] == ["tokens", "spend"]
    assert by_group["Access"] == ["keys", "endpoints"]
    assert by_group["Configuration"] == ["flags", "playground", "seats", "plugins"]
    assert by_group["Developer"] == ["protocol", "webhooks", "compare"]
    by_id = {r[0]: r for r in rows}
    assert by_id["traces"][2] == "Requests"
    assert by_id["routes"][2] == "Routes"
    assert by_id["playground"][1] == "Configuration", "playground stays visible in the rail"
    assert by_id["seats"][1] == "Configuration" and by_id["plugins"][1] == "Configuration"

def test_wave3_routes_tabs_and_alias_table() -> None:
    js = read("dashboard.js")
    tabs_src = _var_block(js, "ROUTES_TABS", "]")
    tabs = re.findall(r'\{\s*id:\s*"([^"]+)",\s*label:\s*"([^"]+)"\s*\}', tabs_src)
    assert tabs == [
        ("deployments", "Deployments"),
        ("radar", "Radar"),
        ("providers", "By provider"),
        ("cooldowns", "Cooldowns"),
        ("chains", "Chains"),
        ("capabilities", "Capabilities"),
    ]
    alias_src = _var_block(js, "ROUTE_ALIASES", "}")
    pairs = dict(re.findall(r'(\w+):\s*"([^"]+)"', alias_src))
    assert pairs == {
        "routing": "deployments",
        "radar": "radar",
        "providers": "providers",
        "cooldowns": "cooldowns",
        "chains": "chains",
        "tools": "capabilities",
    }
    ws = _strip_function(js, "renderRoutesWorkspace")
    assert ws, "renderRoutesWorkspace() is missing"
    assert '"Routes sections"' in ws and '"aria-label"' in ws
    assert '"tablist"' in ws and '"horizontal"' in ws
    assert '"tabpanel"' in ws and '"aria-labelledby"' in ws
    assert '"routes-panel"' in ws and '"routes-tab-" + t.id' in ws
    assert "ArrowRight" in ws and "ArrowLeft" in ws and '"Home"' in ws and '"End"' in ws
    assert '"aria-selected"' in ws and '"tabindex"' in ws
    assert '"#routes?tab=" + next' in ws
    # horizontal strip only: no <select> fallback, no storage, no fetch, no arrow functions
    for bad in ('"select"', "localStorage", "sessionStorage", "fetch(", "getJSON(", "=>"):
        assert bad not in ws, bad
    stage = _strip_function(js, "renderStage")
    assert 'state.view === "routes"' in stage
    for folded in ("routing", "chains", "cooldowns", "radar", "providers", "tools"):
        assert f'state.view === "{folded}"' not in stage, folded

def test_wave3_rail_groups_collapse_in_memory_only() -> None:
    js = read("dashboard.js")
    rail = _strip_function(js, "renderRail")
    assert rail
    for marker in (
        '"nav-group-toggle"',
        '"nav-group"',
        '"role", "group"',
        '"aria-labelledby", gid',
        '"aria-expanded"',
        '"aria-controls", lid',
        '"nav-group:" + grp.id',
        "state.railCollapsed[grp.id] === true",
        "state.railCollapsed[gidKey] = !state.railCollapsed[gidKey]",
        "gatedViewOff(v.id)",
        "validRoutesTab(state.routesTab)",
    ):
        assert marker in rail, marker
    for bad in ("localStorage", "sessionStorage", "fetch(", "getJSON("):
        assert bad not in rail, bad
    m = re.search(r"railCollapsed:\s*\{([^}]*)\}", js, re.S)
    assert m, "state.railCollapsed default missing"
    assert re.findall(r"(\w+):\s*false", m.group(1)) == [
        "overview", "traffic", "routes", "usage", "access", "configuration", "developer",
    ], "every rail group defaults to expanded"
    assert "true" not in re.sub(r"//[^\n]*", "", m.group(1))

def test_wave3_fold_map_and_count_follow_the_workspace() -> None:
    js = read("dashboard.js")
    fold = _strip_function(js, "renderRoutesTab")
    assert fold
    assert fold.count("(host)") == 6, "all six folded panels render into the tab host"
    count = _strip_function(js, "countFor")
    assert count
    assert 'id === "routes"' in count and '"routing"' not in count

def test_wave3_models_link_retargets_to_canonical_routes_hash() -> None:
    js = read("dashboard.js")
    block = js[js.index("function buildModelsPanel"):]
    nxt = block.find("\n  function ", 10)
    if nxt != -1:
        block = block[:nxt]
    assert 'a.href = "#routes?tab=deployments"' in block
    assert 'setAttribute("data-deployment"' in block
    assert '"#routing"' not in block
    assert "focus=" not in js, "the optional focus=<deployment> highlight is deferred, not built"

def test_wave3_sticky_header_and_row_ring_are_pinned_in_css() -> None:
    css = read("dashboard.css")
    m = re.search(r"table\.data thead th\s*\{([^}]*)\}", css)
    assert m, "sticky header rule missing"
    block = m.group(1)
    assert re.search(r"position:\s*sticky\s*;", block)
    assert re.search(r"top:\s*0\s*;", block)
    assert re.search(r"background:\s*var\(--canvas-2\)\s*;", block)
    ring = re.search(r"table\.data tbody tr:focus-visible\s*\{([^}]*)\}", css)
    assert ring, "focusable data-row ring missing"
    assert "outline: 2px solid var(--focus-ring)" in ring.group(1)
    assert "aria-sort" not in css and "aria-sort" not in read("dashboard.js")
    assert css.count("table.data tbody tr:focus-visible") == 1

def test_wave3_harness_contract() -> None:
    src = HARNESS.read_text(encoding="utf-8")
    # TBR-19 Wave 4 added A22-A24 (single count-pin update, owner-confirmed).
    assert "const EXPECTED_CHECKS = 26;" in src
    assert '"A20"' in src and '"A21"' in src
    assert '"Routes sections"' in src
    assert 'a[href="#routes?tab=deployments"][data-deployment]' in src
    assert 'a[href="#routing"]' not in src
    # five of the six folded views are visited by their legacy hash in A16 and
    # expect nav:routes; the sixth, `#routing`, is asserted by A20.
    for v in ("chains", "cooldowns", "radar", "tools", "providers"):
        assert re.search(r'\{ view: "' + v + r'", current: "routes", titles:', src), v
    assert len(re.findall(r'current: "routes"', src)) == 5
    assert 'alias.routing = await aliasLands("#routing", "deployments", "Deployments")' in src
