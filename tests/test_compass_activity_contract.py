"""C-WP-03 Overview and Activity contract (Node VM; doc 09 §10 paths only, no fake zeros)."""

# ruff: noqa: E501 — embedded Node harness lines mirror web/compass JS.

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "web" / "compass" / "compass.js"

PURE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync("web/compass/index.html", "utf8");
const open = '<script id="compass-route-registry" type="application/json">';
const start = html.indexOf(open);
const end = html.indexOf("</script>", start);
const registry = html.slice(start + open.length, end);

function makeElement(tag) {
  const el = {
    tagName: String(tag).toUpperCase(), id: "", className: "", hidden: false,
    textContent: "", value: "", disabled: false, attrs: {}, children: [], listeners: {}, style: {},
  };
  el.setAttribute = function (k, v) { if (k === "id") el.id = String(v); if (k === "class") el.className = String(v); el.attrs[k] = String(v); };
  el.getAttribute = function (k) { if (k === "id") return el.id || null; if (k === "class") return el.className || null; return Object.prototype.hasOwnProperty.call(el.attrs, k) ? el.attrs[k] : null; };
  el.removeAttribute = function (k) { delete el.attrs[k]; if (k === "disabled") el.disabled = false; };
  el.appendChild = function (c) { el.children.push(c); return c; };
  el.append = function (...cs) { cs.forEach((c) => el.appendChild(c)); };
  el.removeChild = function (c) { const i = el.children.indexOf(c); if (i >= 0) el.children.splice(i, 1); return c; };
  Object.defineProperty(el, "firstChild", { get() { return el.children.length ? el.children[0] : null; } });
  el.addEventListener = function (t, fn) { (el.listeners[t] = el.listeners[t] || []).push(fn); };
  el.focus = function () {};
  el.querySelector = function () { return null; };
  el.querySelectorAll = function () { return []; };
  return el;
}

function loadApp(registryText) {
  const elements = {};
  const documentMock = {
    title: "", addEventListener() {},
    createElement(tag) { return makeElement(tag); },
    getElementById(id) { return elements[id] || (elements[id] = makeElement("div")); },
    querySelector() { return null; }, querySelectorAll() { return []; },
    body: makeElement("body"), documentElement: makeElement("html"),
  };
  documentMock.getElementById("compass-route-registry").textContent = registryText;
  const windowMock = {
    location: { hash: "#/overview", pathname: "/portal/", origin: "http://127.0.0.1:1" },
    addEventListener() {}, history: { replaceState() {}, pushState() {} },
  };
  const sandbox = {
    window: windowMock, document: documentMock, console,
    setTimeout, clearTimeout, Promise, URLSearchParams, Intl, Date, JSON, Math, Object, Array, String, Number, Boolean, RegExp, Error,
    isNaN, isFinite, parseInt, encodeURIComponent,
    fetch: async () => ({ ok: false, status: 401, headers: { get() { return ""; } }, text: async () => JSON.stringify({ detail: { type: "unauthenticated" } }) }),
  };
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync("web/compass/compass.js", "utf8"), sandbox);
  return { C: sandbox.window.Compass, elements };
}

const app = loadApp(registry);
const C = app.C;
function paramsObj(p) { const o = {}; p.forEach((v, k) => { o[k] = v; }); return o; }

const out = {};
out.keys = C.registry.queryKeys;
out.normUnknown = paramsObj(C.normalizeActivityFilters("tab=trends&bogus=1&model=alpha&from=2026-12-22T00:00:00Z&to=2026-12-22T06:00:00Z&tz=Europe/London").params);
out.normBadDate = paramsObj(C.normalizeActivityFilters("from=1&to=2026-12-22T00:00:00Z&model=alpha").params);
out.normOneSided = paramsObj(C.normalizeActivityFilters("from=2026-12-22T00:00:00Z&model=alpha").params);
out.normInverted = (() => { const r = C.normalizeActivityFilters("from=2026-12-22T06:00:00Z&to=2026-12-22T00:00:00Z"); return { keys: Object.keys(paramsObj(r.params)), clamped: r.clamped }; })();
out.normTooLong = (() => { const r = C.normalizeActivityFilters("from=2024-01-01T00:00:00Z&to=2026-12-22T00:00:00Z"); return { keys: Object.keys(paramsObj(r.params)), clamped: r.clamped }; })();
out.normLimitHigh = paramsObj(C.normalizeActivityFilters("limit=9999").params);
out.normLimitLow = paramsObj(C.normalizeActivityFilters("limit=0").params);
out.normLimitBad = paramsObj(C.normalizeActivityFilters("limit=abc").params);
out.normMetricBad = paramsObj(C.normalizeActivityFilters("metric=profit&bucket=minute").params);
out.normMetricOk = paramsObj(C.normalizeActivityFilters("metric=tokens&bucket=week").params);
out.normGroupDropped = paramsObj(C.normalizeActivityFilters("group=model&subgroup=key&rollup=day").params);
out.normTraceBad = paramsObj(C.normalizeActivityFilters("trace=../../etc/passwd").params);
out.normTraceOk = paramsObj(C.normalizeActivityFilters("trace=req_01-ABC").params);
out.normWorkspace = paramsObj(C.normalizeActivityFilters("workspace=w1").params);
out.normTokenDropped = paramsObj(C.normalizeActivityFilters("token=secret").params);

out.hashRoundTrip = C.activityHash("explore", new URLSearchParams("model=alpha&metric=tokens&group=key"));
out.hashClear = C.activityHash("trends", new URLSearchParams());
out.hashTraceKept = C.activityHash("explore", new URLSearchParams("model=alpha&trace=req_1"));
out.overviewHash = C.overviewHash(new URLSearchParams("from=2026-12-22T00:00:00Z&to=2026-12-22T01:00:00Z&model=alpha"));

const fixed = new URLSearchParams("from=2026-12-22T00:00:00Z&to=2026-12-22T06:00:00Z&tz=UTC&model=alpha&workspace=w1");
out.overviewQuery = C.buildActivityQuery(fixed, "overview", 1).toString();
out.trendsQuery = C.buildActivityQuery(fixed, "trends", 1).toString();
out.exploreQuery = C.buildActivityQuery(new URLSearchParams("from=2026-12-22T00:00:00Z&to=2026-12-22T06:00:00Z&tz=UTC&metric=spend&group=model"), "explore", 1).toString();
out.defaultQuery = C.buildActivityQuery(new URLSearchParams(), "overview", Date.parse("2026-12-22T12:00:00Z")).toString();
out.overviewPath = C.activityPath("overview", fixed, 1);
out.trendsPath = C.activityPath("trends", fixed, 1);
out.explorePath = C.activityPath("explore", fixed, 1);
out.exportPath = C.exportPath(fixed, "trends", 1);
out.exportPathOverview = C.exportPath(fixed, "overview", 1);

out.source = ["provider_reported", "estimated", "local", "unknown", "estimated_config", "actual_config_price", "PROVIDER_REPORTED", "", null, "made_up"].map((v) => C.sourceLabel(v));
out.format = [0, 12, null, undefined, "", "0", "abc", NaN].map((v) => C.formatMetricValue(v));
out.range24 = C.defaultRange(Date.parse("2026-12-22T12:00:00Z"));
out.presetDefault = C.currentRangePreset(new URLSearchParams());
out.preset24 = C.currentRangePreset(new URLSearchParams("from=2026-12-21T12:00:00Z&to=2026-12-22T12:00:00Z"));
out.preset7 = C.currentRangePreset(new URLSearchParams("from=2026-12-15T12:00:00Z&to=2026-12-22T12:00:00Z"));
out.presetCustom = C.currentRangePreset(new URLSearchParams("from=2026-12-20T12:00:00Z&to=2026-12-22T12:00:00Z"));
out.exportOrg = ["org_owner", "org_admin", "org_viewer"].map((r) => C.exportAllowedForRoles([r]));
out.exportWorkspace = ["workspace_admin", "workspace_member", "workspace_viewer"].map((r) => C.exportAllowedForRoles([r]));
out.exportMixed = [C.exportAllowedForRoles(["workspace_admin", "org_viewer"]), C.exportAllowedForRoles([])];
out.rowsOverview = C.extractActivityRows("overview", { metrics: [{ metric: "requests", value: 0, source: "estimated" }] });
out.rowsOverviewTotals = C.extractActivityRows("overview", { totals: { requests: { value: 3, source: "estimated" }, spend: null } });
out.rowsEmpty = C.extractActivityRows("explore", { items: [] });
out.rowsBody = C.extractActivityRows("trends", []);
console.log(JSON.stringify(out));
"""

VM_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync("web/compass/index.html", "utf8");
const open = '<script id="compass-route-registry" type="application/json">';
const start = html.indexOf(open);
const end = html.indexOf("</script>", start);
const REGISTRY = html.slice(start + open.length, end);
const CODE = fs.readFileSync("web/compass/compass.js", "utf8");

function makeElement(tag) {
  const el = {
    tagName: String(tag).toUpperCase(), id: "", className: "", hidden: false,
    textContent: "", value: "", disabled: false, attrs: {}, children: [], listeners: {}, style: {},
  };
  el.setAttribute = function (k, v) { if (k === "id") el.id = String(v); if (k === "class") el.className = String(v); el.attrs[k] = String(v); };
  el.getAttribute = function (k) { if (k === "id") return el.id || null; if (k === "class") return el.className || null; return Object.prototype.hasOwnProperty.call(el.attrs, k) ? el.attrs[k] : null; };
  el.removeAttribute = function (k) { delete el.attrs[k]; if (k === "disabled") el.disabled = false; };
  el.appendChild = function (c) { el.children.push(c); return c; };
  el.append = function (...cs) { cs.forEach((c) => el.appendChild(c)); };
  el.removeChild = function (c) { const i = el.children.indexOf(c); if (i >= 0) el.children.splice(i, 1); return c; };
  Object.defineProperty(el, "firstChild", { get() { return el.children.length ? el.children[0] : null; } });
  el.addEventListener = function (t, fn) { (el.listeners[t] = el.listeners[t] || []).push(fn); };
  el.focus = function () { el.focused = true; };
  el.querySelector = function () { return null; };
  el.querySelectorAll = function () { return []; };
  return el;
}

function loadApp(opts) {
  const elements = {};
  const documentMock = {
    title: "", addEventListener() {},
    createElement(tag) { return makeElement(tag); },
    getElementById(id) { return elements[id] || (elements[id] = makeElement("div")); },
    querySelector() { return null; }, querySelectorAll() { return []; },
    body: makeElement("body"), documentElement: makeElement("html"),
  };
  documentMock.getElementById("compass-route-registry").textContent = REGISTRY;
  const calls = [];
  const assigned = [];
  const responses = (opts.responses || []).slice();
  const windowMock = {
    location: {
      hash: opts.hash || "#/overview", pathname: "/portal/", origin: "http://127.0.0.1:1",
      assign(u) { assigned.push(String(u)); },
    },
    addEventListener() {}, history: { replaceState() {}, pushState() {} },
  };
  const sandbox = {
    window: windowMock, document: documentMock, console,
    setTimeout, clearTimeout, Promise, URLSearchParams, Intl, Date, JSON, Math, Object, Array, String, Number, Boolean, RegExp, Error,
    isNaN, isFinite, parseInt, encodeURIComponent,
    fetch: async function (url, init) {
      const u = String(url);
      calls.push({ url: u, method: (init && init.method) || "GET" });
      if (u === "/admin/auth/me") {
        return { ok: false, status: 401, headers: { get() { return ""; } }, text: async () => JSON.stringify({ detail: { type: "unauthenticated" } }) };
      }
      const next = responses.length ? responses.shift() : { status: 404, body: { detail: { type: "not_found" } } };
      return {
        ok: next.status >= 200 && next.status < 300, status: next.status,
        headers: { get() { return "req-cwp03"; } },
        text: async () => JSON.stringify(next.body === undefined ? null : next.body),
      };
    },
  };
  vm.createContext(sandbox);
  vm.runInContext(CODE, sandbox);
  return { C: sandbox.window.Compass, elements, calls, assigned, windowMock };
}

const settle = async () => { await new Promise((r) => setTimeout(r, 10)); await new Promise((r) => setTimeout(r, 10)); };

function collect(root) {
  const out = { states: [], metricValues: [], exportButtons: [], tabs: [], tablist: null, table: false, text: "", traceText: null };
  function walk(node) {
    if (!node) return;
    const cls = String(node.className || "").split(/\s+/).filter(Boolean);
    if (cls.indexOf("metric-value") >= 0) out.metricValues.push(node.textContent);
    if (cls.indexOf("activity-view") >= 0) out.states.push(node.attrs["data-state"]);
    if (cls.indexOf("activity-table") >= 0) out.table = true;
    if (node.attrs && node.attrs["role"] === "tablist") out.tablist = node.attrs["aria-label"];
    if (node.attrs && node.attrs["role"] === "tab") out.tabs.push({ id: node.id, text: node.textContent, selected: node.attrs["aria-selected"], controls: node.attrs["aria-controls"], tabindex: node.attrs["tabindex"] });
    if (node.id && /^export-/.test(node.id) && node.tagName === "BUTTON") out.exportButtons.push({ id: node.id, disabled: Boolean(node.disabled), describedby: node.attrs["aria-describedby"] });
    if (node.id && /^export-hint-/.test(node.id)) out.exportHint = node.textContent;
    if (node.textContent) out.text += " " + node.textContent;
    (node.children || []).forEach(walk);
    if (node.id === "activity-trace") {
      if (out.traceText === null) out.traceText = "";
      (function tw(n) { if (n.textContent) out.traceText += " " + n.textContent; (n.children || []).forEach(tw); })(node);
    }
  }
  walk(root);
  if (out.traceText === null) out.traceText = "";
  return out;
}

async function scenario(opts) {
  const app = loadApp(opts);
  await settle();
  const C = app.C;
  C.state.status = "signed_in";
  C.state.me = { email: opts.email || "owner@example.com" };
  C.state.organisation = { id: "o1", name: "Acme" };
  C.state.roles = opts.roles || [{ role: "org_owner", scope_type: "org" }];
  C.state.scope = opts.scope || "org:o1";
  C.state.scopes = [{ id: "org:o1", type: "org", label: "Organisation: Acme" }];
  C.state.scopeLoaded = true;
  app.calls.length = 0;
  app.windowMock.location.hash = opts.hash || "#/overview";
  C.render({ focus: false });
  await settle();
  const view = app.elements["route-view"];
  return {
    snap: collect(view),
    calls: app.calls.filter((c) => c.url.indexOf("/admin/activity") === 0),
    assigned: app.assigned,
    state: { status: C.state.status, activity: C.state.activityStatus, message: C.state.activityMessage },
  };
}

(async () => {
  const out = {};
  const orgOwner = [{ role: "org_owner", scope_type: "org" }];
  const wsAdmin = [{ role: "workspace_admin", scope_type: "workspace", scope_id: "w1" }];

  out.s404 = await scenario({ hash: "#/overview", roles: orgOwner, responses: [{ status: 404, body: { detail: { type: "not_found" } } }] });
  out.s403 = await scenario({ hash: "#/activity?tab=trends", roles: orgOwner, responses: [{ status: 403, body: { detail: { error: { type: "forbidden" } } } }] });
  out.s422 = await scenario({ hash: "#/activity?tab=explore", roles: orgOwner, responses: [{ status: 422, body: { detail: { type: "validation_error" } } }] });
  out.s429 = await scenario({ hash: "#/overview", roles: orgOwner, responses: [{ status: 429, body: { detail: { type: "rate_limited" } } }] });
  out.s500 = await scenario({ hash: "#/overview", roles: orgOwner, responses: [{ status: 500, body: { detail: { type: "internal" } } }] });
  out.sEmpty = await scenario({ hash: "#/activity?tab=explore&model=alpha", roles: orgOwner, responses: [{ status: 200, body: { items: [], source: "estimated", truncated: false } }] });
  out.sReadyOverview = await scenario({
    hash: "#/overview",
    roles: orgOwner,
    responses: [{ status: 200, body: { metrics: [{ metric: "requests", label: "Requests", value: 0, source: "estimated" }, { metric: "spend", label: "Spend", value: null }], source: "estimated", truncated: true } }],
  });
  out.sReadyTrends = await scenario({
    hash: "#/activity?tab=trends&model=alpha",
    roles: orgOwner,
    responses: [{ status: 200, body: { items: [{ bucket: "2026-12-22T00:00:00Z", value: 12, source: "estimated" }], source: "estimated" } }],
  });
  out.sUnavailableTrends = await scenario({ hash: "#/activity?tab=trends", roles: orgOwner, responses: [{ status: 404, body: { detail: { type: "not_found" } } }] });
  out.sWorkspaceRole = await scenario({
    hash: "#/activity?tab=explore",
    roles: wsAdmin,
    scope: "workspace:w1",
    responses: [{ status: 200, body: { items: [{ group: "m1", value: 5, source: "estimated", trace_ref: "req-1" }] } }],
  });
  out.sTrace = await scenario({
    hash: "#/activity?tab=explore&trace=req-1",
    roles: orgOwner,
    responses: [{ status: 200, body: { items: [{ group: "m1", value: 5, source: "estimated", trace_ref: "req-1", prompt: "SECRET-PROMPT", completion: "SECRET-COMPLETION" }] } }],
  });
  out.sTraceMissing = await scenario({
    hash: "#/activity?tab=explore&trace=req-404",
    roles: orgOwner,
    responses: [{ status: 200, body: { items: [{ group: "m1", value: 5, trace_ref: "req-1" }] } }],
  });
  out.sTraceUnavailable = await scenario({ hash: "#/activity?tab=explore&trace=req-1", roles: orgOwner, responses: [{ status: 404, body: { detail: { type: "not_found" } } }] });
  out.sSignedOut401 = await scenario({ hash: "#/activity?tab=overview", roles: orgOwner, responses: [{ status: 401, body: { detail: { type: "unauthenticated" } } }] });
  out.sFlagOff403 = await scenario({ hash: "#/overview", roles: orgOwner, responses: [{ status: 403, body: { detail: { error: { type: "cloud_account_disabled" } } } }] });
  console.log(JSON.stringify(out));
})();
"""


def _run(script: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    proc = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_activity_url_state_and_normalization() -> None:
    out = _run(PURE_SCRIPT)
    assert out["keys"][-1] == "tab"
    assert {"bucket", "subgroup", "limit", "workspace", "trace"} <= set(out["keys"])
    assert "token" not in out["keys"]
    assert out["normUnknown"] == {
        "from": "2026-12-22T00:00:00Z",
        "to": "2026-12-22T06:00:00Z",
        "tz": "Europe/London",
        "model": "alpha",
    }
    assert out["normBadDate"] == {"to": "2026-12-22T00:00:00Z", "model": "alpha"}
    assert out["normOneSided"] == {"from": "2026-12-22T00:00:00Z", "model": "alpha"}
    assert out["normInverted"]["clamped"] is True and out["normInverted"]["keys"] == []
    assert out["normTooLong"]["clamped"] is True and out["normTooLong"]["keys"] == []
    assert out["normLimitHigh"] == {"limit": "200"}
    assert out["normLimitLow"] == {"limit": "1"}
    assert out["normLimitBad"] == {}
    assert out["normMetricBad"] == {}
    assert out["normMetricOk"] == {"metric": "tokens", "bucket": "week"}
    assert out["normGroupDropped"] == {}
    assert out["normTraceBad"] == {}
    assert out["normTraceOk"] == {"trace": "req_01-ABC"}
    assert out["normWorkspace"] == {"workspace": "w1"}
    assert out["normTokenDropped"] == {}
    assert out["hashRoundTrip"] == "#/activity?model=alpha&group=key&metric=tokens&tab=explore"
    assert out["hashClear"] == "#/activity?tab=trends"
    assert out["hashTraceKept"] == "#/activity?model=alpha&trace=req_1&tab=explore"
    assert out["overviewHash"] == "#/overview?from=2026-12-22T00%3A00%3A00Z&to=2026-12-22T01%3A00%3A00Z"
    assert out["presetDefault"] == "24" and out["preset24"] == "24" and out["preset7"] == "7" and out["presetCustom"] == "custom"
    assert out["range24"] == {"from": "2026-12-21T12:00:00Z", "to": "2026-12-22T12:00:00Z"}


def test_activity_request_builders_use_only_doc09_contract() -> None:
    out = _run(PURE_SCRIPT)
    assert out["overviewQuery"] == "from=2026-12-22T00%3A00%3A00Z&to=2026-12-22T06%3A00%3A00Z&tz=UTC&model=alpha&workspace=w1"
    assert out["trendsQuery"] == "from=2026-12-22T00%3A00%3A00Z&to=2026-12-22T06%3A00%3A00Z&tz=UTC&model=alpha&workspace=w1&metric=requests&bucket=day"
    assert out["exploreQuery"] == "from=2026-12-22T00%3A00%3A00Z&to=2026-12-22T06%3A00%3A00Z&tz=UTC&metric=spend&group=model&limit=50"
    assert out["defaultQuery"].startswith("from=2026-12-21T12%3A00%3A00Z&to=2026-12-22T12%3A00%3A00Z&tz=")
    for key in ("overviewPath", "trendsPath", "explorePath", "exportPath", "exportPathOverview"):
        assert out[key].startswith("/admin/activity/"), out[key]
    assert out["overviewPath"].startswith("/admin/activity/overview?")
    assert out["trendsPath"].startswith("/admin/activity/trends?")
    assert out["explorePath"].startswith("/admin/activity/explore?")
    assert out["exportPath"].startswith("/admin/activity/export?") and "metric=requests" in out["exportPath"]
    assert out["exportPathOverview"].startswith("/admin/activity/export?") and "metric=" not in out["exportPathOverview"]
    for key in ("overviewPath", "trendsPath", "explorePath", "exportPath"):
        assert "http" not in out[key] and "//" not in out[key]
        assert "token" not in out[key].lower()


def test_source_labels_and_no_fake_zero() -> None:
    out = _run(PURE_SCRIPT)
    assert out["source"] == [
        "provider-reported",
        "estimated",
        "local",
        "unknown",
        "estimated_config",
        "actual_config_price",
        "provider-reported",
        "Source not reported",
        "Source not reported",
        "Source not reported",
    ]
    assert out["format"] == ["0", "12", "Unknown", "Unknown", "Unknown", "0", "abc", "Unknown"]
    assert out["exportOrg"] == [True, True, True]
    assert out["exportWorkspace"] == [False, False, False]
    assert out["exportMixed"] == [True, False]
    assert out["rowsOverview"] == [{"metric": "requests", "value": 0, "source": "estimated"}]
    totals = out["rowsOverviewTotals"]
    assert totals[0]["metric"] == "requests" and totals[0]["value"] == 3 and totals[0]["source"] == "estimated"
    assert totals[1] == {"metric": "spend", "label": "spend", "value": None}
    assert out["rowsEmpty"] == [] and out["rowsBody"] == []


def test_activity_state_machine_and_render() -> None:
    out = _run(VM_SCRIPT)

    s = out["s404"]
    assert s["snap"]["states"] == ["unavailable"]
    assert "Activity analytics are not available yet." in s["snap"]["text"]
    assert s["snap"]["metricValues"] == []
    assert s["snap"]["exportButtons"][0]["disabled"] is True
    assert s["snap"]["exportHint"] == "Available when analytics are enabled"
    assert s["calls"][0]["url"].startswith("/admin/activity/overview?")
    assert s["calls"][0]["method"] == "GET"

    s = out["s403"]
    assert s["snap"]["states"] == ["forbidden"]
    assert "You do not have permission to view this data. Ask an org owner or admin." in s["snap"]["text"]
    assert s["calls"][0]["url"].startswith("/admin/activity/trends?")
    assert "metric=requests" in s["calls"][0]["url"] and "bucket=day" in s["calls"][0]["url"]

    assert out["s422"]["snap"]["states"] == ["error"] and "Check the filters and try again." in out["s422"]["snap"]["text"]
    assert out["s429"]["snap"]["states"] == ["error"] and "Too many requests. Try again later." in out["s429"]["snap"]["text"]
    assert out["s500"]["snap"]["states"] == ["error"] and "Something went wrong. Retry." in out["s500"]["snap"]["text"]
    assert "Request ID: req-cwp03" in out["s500"]["snap"]["text"]

    s = out["sEmpty"]
    assert s["snap"]["states"] == ["empty"]
    assert "No requests in this range." in s["snap"]["text"]
    assert s["snap"]["metricValues"] == []
    assert s["snap"]["exportButtons"][0]["disabled"] is False
    assert "model=alpha" in s["calls"][0]["url"]

    s = out["sReadyOverview"]
    assert s["snap"]["states"] == ["ready"]
    assert s["snap"]["metricValues"] == ["0", "Unknown"]
    assert "estimated" in s["snap"]["text"] and "Source not reported" in s["snap"]["text"]
    assert "Partial data \u2014 results truncated." in s["snap"]["text"]
    assert s["snap"]["exportButtons"][0]["disabled"] is False
    assert s["snap"]["exportButtons"][0]["id"] == "export-overview"

    s = out["sReadyTrends"]
    assert s["snap"]["states"] == ["ready"]
    assert s["snap"]["tablist"] == "Activity views"
    assert [t["text"] for t in s["snap"]["tabs"]] == ["Overview", "Trends", "Explore"]
    assert [t["selected"] for t in s["snap"]["tabs"]] == ["false", "true", "false"]
    assert [t["tabindex"] for t in s["snap"]["tabs"]] == ["-1", "0", "-1"]
    assert s["snap"]["tabs"][1]["controls"] == "activity-panel-trends"
    assert s["snap"]["table"] is True
    assert "model=alpha" in s["calls"][0]["url"]

    s = out["sUnavailableTrends"]
    assert s["snap"]["exportButtons"][0]["disabled"] is True
    assert s["snap"]["exportHint"] == "Available when analytics are enabled"

    s = out["sWorkspaceRole"]
    assert s["snap"]["states"] == ["ready"]
    assert s["snap"]["exportButtons"][0]["disabled"] is True
    assert s["snap"]["exportHint"] == "Requires Org Owner, Org Admin or Org Viewer"
    assert "workspace=w1" in s["calls"][0]["url"]
    assert "member=" not in s["calls"][0]["url"]

    s = out["sTrace"]
    assert s["snap"]["states"] == ["ready"]
    assert "Trace detail" in s["snap"]["traceText"] and "Back to results" in s["snap"]["traceText"]
    assert "req-1" in s["snap"]["traceText"]
    assert "SECRET-PROMPT" not in s["snap"]["text"] and "SECRET-COMPLETION" not in s["snap"]["text"]
    assert "More trace detail is not available yet." in s["snap"]["traceText"]
    assert s["calls"][0]["url"].startswith("/admin/activity/explore?") and "trace=" not in s["calls"][0]["url"]

    s = out["sTraceMissing"]
    assert "Trace not found." in s["snap"]["traceText"]
    s = out["sTraceUnavailable"]
    assert "Trace not found." not in s["snap"]["traceText"]
    assert "Activity analytics are not available yet." in s["snap"]["traceText"]

    assert out["sSignedOut401"]["state"]["status"] == "signed_out"
    assert out["sSignedOut401"]["snap"]["states"] == []
    assert out["sFlagOff403"]["state"]["status"] == "disabled"


def test_activity_contract_no_secret_or_operator_route() -> None:
    js = JS.read_text(encoding="utf-8")
    assert "token=" not in js
    assert "Authorization" not in js
    assert "/admin/usage" not in js and "/admin/requests" not in js
    assert "innerHTML" not in js
    assert "window.location.assign(url)" in js
    assert "localStorage" not in js and "sessionStorage" not in js and "document.cookie" not in js
