"""C-WP-05 customer Budgets contract (Node VM simulation; accepted S3 routes only).

Fact for the gate: the module under test is ``web/compass/compass.js`` (the
customer Compass shell) plus ``web/compass/index.html`` (route registry). The
behaviour under test is the C-WP-05 Budgets surface: micro-USD formatting with
exact string/integer math, ordering validation, one full-set edit dialog,
remove-by-resending, role-gated controls, server truth rendering, and honest
loading/empty/forbidden/not-found/error states. Owner instruction (accepted):
build and gate C-WP-05 per ``docs/planning/C_WP05_WORKSPACE_BUDGETS_SCOPE_SPEC.md``
(accepted 2026-12-22, Phase 86) using only ``GET`` and
``PUT /admin/workspaces/{ws_id}/budgets``, with no ``PATCH`` settings call, no
refusal-activity call, no backend edit and no branch/commit/merge/rebase/push.

Every check drives the real compass.js against a strict fetch mock that
refuses any path or method outside the two accepted S3 budget routes.
"""

# ruff: noqa: E501 — embedded Node harness lines mirror web/compass JS.

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "web" / "compass" / "compass.js"
HTML = ROOT / "web" / "compass" / "index.html"

VM_SCRIPT = r"""
(async () => {
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync("web/compass/index.html", "utf8");
const open = '<script id="compass-route-registry" type="application/json">';
const start = html.indexOf(open);
const end = html.indexOf("</script>", start);
const registry = html.slice(start + open.length, end);

const calls = [];
const responses = [];
const hold = [];
const BUDGET_PATH = /^\/admin\/workspaces\/[A-Za-z0-9_-]{1,64}\/budgets$/;
const ALLOWED = [
  /^\/admin\/workspaces\/[A-Za-z0-9_-]{1,64}\/budgets$/,
];
function pathAllowed(url) {
  return ALLOWED.some((rx) => rx.test(url));
}

function makeElement(tag) {
  const el = {
    tagName: String(tag).toUpperCase(), id: "", className: "", hidden: false,
    textContent: "", value: "", checked: false, disabled: false, attrs: {}, children: [], listeners: {}, style: {},
  };
  el.setAttribute = function (k, v) {
    if (k === "id") el.id = String(v);
    if (k === "class") el.className = String(v);
    if (k === "disabled") el.disabled = true;
    if (k === "hidden") el.hidden = true;
    el.attrs[k] = String(v);
  };
  el.getAttribute = function (k) {
    if (k === "id") return el.id || null;
    if (k === "class") return el.className || null;
    if (Object.prototype.hasOwnProperty.call(el.attrs, k)) return el.attrs[k];
    if (k === "disabled") return el.disabled ? "" : null;
    return null;
  };
  el.removeAttribute = function (k) { delete el.attrs[k]; if (k === "disabled") el.disabled = false; };
  el.appendChild = function (c) { el.children.push(c); c.parentNode = el; return c; };
  el.append = function (...cs) { cs.forEach((c) => el.appendChild(c)); };
  el.removeChild = function (c) { const i = el.children.indexOf(c); if (i >= 0) el.children.splice(i, 1); return c; };
  Object.defineProperty(el, "firstChild", { get() { return el.children.length ? el.children[0] : null; } });
  el.addEventListener = function (t, fn) { (el.listeners[t] = el.listeners[t] || []).push(fn); };
  el.dispatchEvent = function (ev) {
    const order = ev.type === "submit" ? [el].concat(el.children || []) : [el];
    order.forEach((n) => (n.listeners[ev.type] || []).forEach((fn) => fn(ev)));
  };
  el.focus = function () { global.document.activeElement = el; };
  el.click = function () { if (el.disabled) return; el.dispatchEvent({ type: "click", preventDefault() {} }); };
  el.matches = function (s) {
    s = s.trim();
    if (s === "a[href]") return el.tagName === "A" && Boolean(el.getAttribute("href"));
    if (s === '[tabindex]:not([tabindex="-1"])') return el.getAttribute("tabindex") !== null && el.getAttribute("tabindex") !== "-1";
    if (/^(button|input|select|textarea|a|form|label|option|time|p|div|span|article|section)$/i.test(s)) return el.tagName === s.toUpperCase();
    const m = /^\[([a-z-]+)(?:="([^"]*)")?\]$/.exec(s);
    if (m) return m[2] === undefined ? el.getAttribute(m[1]) !== null : el.getAttribute(m[1]) === m[2];
    const c = /^\.([A-Za-z0-9_-]+)$/.exec(s);
    if (c) return String(el.className || "").split(" ").indexOf(c[1]) !== -1;
    return false;
  };
  el.querySelectorAll = function (sel) {
    const parts = sel.split(",").map((s) => s.trim());
    const out = [];
    (function walk(n) {
      (n.children || []).forEach((c) => {
        if (parts.some((s) => c.matches(s))) out.push(c);
        walk(c);
      });
    })(el);
    return out;
  };
  el.querySelector = function (sel) { return el.querySelectorAll(sel)[0] || null; };
  el.contains = function (node) { let n = node; while (n) { if (n === el) return true; n = n.parentNode; } return false; };
  return el;
}

function walk(node, fn) { fn(node); (node.children || []).forEach((c) => walk(c, fn)); }
function deepFind(root, id) { let found = null; walk(root, (n) => { if (!found && n.id === id) found = n; }); return found; }

const registryEls = {};
function shell(id, kind) {
  const el = makeElement("div");
  el.setAttribute("id", id);
  registryEls[id] = el;
  if (kind === "dialog") {
    el.className = "dialog";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.hidden = true;
  }
  return el;
}
shell("route-view");
shell("page-title");
shell("route-announcer");
shell("main-content");
shell("compass-route-registry");
shell("budget-edit-dialog", "dialog");
shell("budget-remove-dialog", "dialog");
registryEls["compass-route-registry"].textContent = registry;

const documentMock = {
  title: "", activeElement: null, addEventListener() {},
  createElement(tag) { return makeElement(tag); },
  getElementById(id) {
    if (registryEls[id]) return registryEls[id];
    const found = deepFind(registryEls["route-view"], id);
    if (found) return found;
    const el = makeElement("div");
    el.setAttribute("id", id);
    registryEls[id] = el;
    return el;
  },
  querySelector(sel) { return null; },
  querySelectorAll() { return []; },
  body: makeElement("body"), documentElement: makeElement("html"),
};

const windowMock = {
  location: { hash: "#/overview", pathname: "/portal/", origin: "http://127.0.0.1:1" },
  addEventListener() {},
  history: { replaceState(state, title, url) { if (typeof url === "string" && url.charAt(0) === "#") windowMock.location.hash = url; }, pushState() {} },
};
global.window = windowMock;
global.document = documentMock;
global.location = windowMock.location;
global.history = windowMock.history;
global.localStorage = new Proxy({}, { get() { throw new Error("localStorage touched"); } });
global.sessionStorage = new Proxy({}, { get() { throw new Error("sessionStorage touched"); } });

global.fetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  const headers = (opts && opts.headers) || {};
  if (/^\/admin\/auth\/me$/.test(String(url))) {
    // Boot probe only: never resolves, so the scenarios below own state.status.
    await new Promise(() => {});
  }
  calls.push({ n: calls.length + 1, url: String(url), method, csrf: headers["X-Sabi-Tenant-Request"] === "1", body: opts && typeof opts.body === "string" ? opts.body : null });
  if (!pathAllowed(String(url))) throw new Error("forbidden path " + url);
  if (method !== "GET" && headers["X-Sabi-Tenant-Request"] !== "1") throw new Error("missing tenant header " + url);
  if (method !== "GET" && method !== "PUT") throw new Error("forbidden method " + method);
  const next = responses.length ? responses.shift() : { status: 200, body: { budgets: [], include_byok_spend: false } };
  let resolveNext;
  const gate = new Promise((r) => { resolveNext = r; });
  hold.push(() => { resolveNext(next); });
  return {
    ok: next.status >= 200 && next.status < 300,
    status: next.status,
    headers: { get(name) { return /request-id/i.test(name) && next.requestId ? next.requestId : null; } },
    text: async () => { await gate; return JSON.stringify(next.body); },
  };
};

async function flush() {
  const end = Date.now() + 2000;
  let quiet = 0;
  while (Date.now() < end) {
    while (hold.length) hold.pop()();
    await new Promise((r) => setTimeout(r, 2));
    if (!hold.length) { quiet += 1; if (quiet >= 6) return; } else { quiet = 0; }
  }
}

vm.runInThisContext(fs.readFileSync("web/compass/compass.js", "utf8"));
const C = global.window.Compass;

function textOf(node) { let out = ""; walk(node, (n) => { if (n.textContent && !(n.children || []).length) out += n.textContent + " "; }); return out; }
function findByClass(node, cls) { const out = []; walk(node, (n) => { if (String(n.className || "").split(" ").indexOf(cls) !== -1) out.push(n); }); return out; }
function findById(node, id) { return deepFind(node, id); }
function view() { return registryEls["route-view"]; }
function announcer() { return registryEls["route-announcer"].textContent; }
function dialog(id) { return registryEls[id]; }
function resetDom() {
  registryEls["route-view"].children = [];
  registryEls["route-view"].textContent = "";
  registryEls["route-view"].attrs = { id: "route-view" };
  ["budget-edit-dialog", "budget-remove-dialog"].forEach((k) => {
    const el = registryEls[k];
    el.children = []; el.textContent = ""; el.hidden = true;
    el.attrs = { id: k, role: "dialog", "aria-modal": "true" };
    el.id = k;
  });
  documentMock.title = "";
}

async function signedIn(roles, workspaces, scope) {
  calls.length = 0;
  responses.length = 0;
  hold.length = 0;
  resetDom();
  C.state.status = "signed_out";
  C.state.roles = roles;
  C.state.me = { member: { id: "m1", email: "owner@example.com" }, organisation: { id: "o1", name: "Acme" }, roles };
  C.state.workspaces = workspaces || [{ id: "w1", name: "Default", is_default: true }, { id: "w2", name: "Second" }];
  C.state.scope = scope === undefined ? "org:o1" : scope;
  C.state.scopeLoaded = true;
  C.state.budgetsStatus = "idle"; C.state.budgetsKey = null; C.state.budgetsWorkspace = null; C.state.budgetsParams = null;
  C.state.budgetsData = null; C.state.budgetsMessage = null; C.state.budgetsRequestId = null; C.state.budgetsNotice = null;
  C.state.budgetsAnnounce = null; C.state.budgetsKeepAnnounce = false; C.state.budgetsFocusId = null;
  C.state.budgetsSeq += 1;
  C.state.status = "signed_in";
}

const OWNER = [{ scope_type: "org", role: "org_owner", scope_id: "o1" }];
const ADMIN = [{ scope_type: "org", role: "org_admin", scope_id: "o1" }];
const ORG_VIEWER = [{ scope_type: "org", role: "org_viewer", scope_id: "o1" }];
const WS_ADMIN = [{ scope_type: "workspace", role: "workspace_admin", scope_id: "w1" }];
const WS_MEMBER = [{ scope_type: "workspace", role: "workspace_member", scope_id: "w1" }];
const WS_VIEWER = [{ scope_type: "workspace", role: "workspace_viewer", scope_id: "w1" }];

const ROWS = [
  { id: "b1", interval: "lifetime", limit_micro_usd: 100000000, spent_micro_usd: 5000000, period_start: "1970-01-01T00:00:00+00:00", period_end: null, exceeded: false, secret_extra: "leak" },
  { id: "b2", interval: "monthly", limit_micro_usd: 20000000, spent_micro_usd: 20000000, period_start: "2026-12-01T00:00:00+00:00", period_end: "2027-01-01T00:00:00+00:00", exceeded: true },
  { id: "b3", interval: "weekly", limit_micro_usd: 10000000, period_end: "2026-12-28T00:00:00+00:00", exceeded: false },
  { id: "b4", interval: "daily", limit_micro_usd: 5000000, spent_micro_usd: 1500000, period_start: "2026-12-23T00:00:00+00:00", period_end: "2026-12-24T00:00:00+00:00", exceeded: false },
];
const okBody = (rows) => ({ status: 200, body: { budgets: rows, include_byok_spend: false } });

const out = {};

// ---- pure helpers: contract, path, pattern, labels, money math, validation ----
out.contract = C.budgetsContract();
out.path = C.budgetsPath("ws-1");
out.pathEnc = C.budgetsPath("a/b");
out.parse = [C.parseWorkspaceId("abc_1"), C.parseWorkspaceId("../x"), C.parseWorkspaceId("a".repeat(65)), C.parseWorkspaceId(""), C.parseWorkspaceId("ok_id-1")];
out.labels = ["daily", "weekly", "monthly", "lifetime", "yearly"].map((i) => C.intervalLabel(i));
out.format = [0, 1, 1250000, 1500000, 5000000, 1234567890, 100000000, -5, 1.5, null, "5000000", "abc"].map((v) => C.formatMicroUsd(v));
out.toMicro = ["5", "5.000001", "0", "0.000000", "-1", "1.1234567", "abc", "1e3", " 2.5 ", "0.10", "0.20", "0.1", "12345678901234567890", "1.999999"].map((v) => C.usdInputToMicro(v));
out.fromMicro = [0, 1, 1250000, 1500000, 5000000, 100000000, null].map((v) => C.microToUsdInput(v));
const draft = (d) => { const r = C.validateBudgetDraft(d); return { ok: r.ok, code: r.code, error: r.error, set: r.set }; };
out.validate = {
  daily5Monthly4: draft({ daily: "5", monthly: "4" }),
  daily5Monthly5: draft({ daily: "5", monthly: "5" }),
  weekly10Lifetime9: draft({ weekly: "10", lifetime: "9" }),
  monthlyOnly: draft({ monthly: "100" }),
  allFour: draft({ daily: "1", weekly: "2", monthly: "3", lifetime: "4" }),
  equalAcross: draft({ daily: "5.10", weekly: "5.1", lifetime: "5.1" }),
  badAmount: draft({ daily: "abc", monthly: "2" }),
  zero: draft({ daily: "0" }),
  empty: draft({ daily: "", weekly: "  ", monthly: "", lifetime: "" }),
};
out.same = [C.sameBudgetSet([{ interval: "daily", limit_micro_usd: 1 }], [{ interval: "daily", limit_micro_usd: 1 }]), C.sameBudgetSet([{ interval: "daily", limit_micro_usd: 1 }], [{ interval: "daily", limit_micro_usd: 2 }]), C.sameBudgetSet([], [])];

// ---- role x action matrix (live render of Add/Edit/Remove) ----
const ROLE_SETS = { org_owner: OWNER, org_admin: ADMIN, org_viewer: ORG_VIEWER, workspace_admin: WS_ADMIN, workspace_member: WS_MEMBER, workspace_viewer: WS_VIEWER };
out.roles = {};
for (const [name, roles] of Object.entries(ROLE_SETS)) {
  await signedIn(roles);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody([ROWS[3], ROWS[2]]));
  C.render({ focus: false });
  await flush();
  const v = view();
  const add = findById(v, "budgets-add");
  const edit = findById(v, "budget-edit-daily");
  const remove = findById(v, "budget-remove-daily");
  const reason = findById(v, "budgets-edit-reason");
  out.roles[name] = {
    canEdit: C.canEditBudgets(),
    addDisabled: add.disabled, addDescribedBy: add.getAttribute("aria-describedby"),
    editDisabled: edit.disabled, editDescribedBy: edit.getAttribute("aria-describedby"),
    removeDisabled: remove.disabled, removeDescribedBy: remove.getAttribute("aria-describedby"),
    reason: reason ? (reason.textContent || "").trim() : "",
    state: findByClass(v, "budgets-view")[0].getAttribute("data-state"),
  };
}

// ---- rendering: server order, progressbar ARIA, exceeded chip + sentence, reset times, missing field ----
await signedIn(OWNER);
windowMock.location.hash = "#/budgets";
responses.push(okBody(ROWS));
C.render({ focus: false });
await flush();
{
  const v = view();
  const rows = findByClass(v, "budget-row");
  const bars = findByClass(v, "budget-bar");
  const t = textOf(v);
  out.rendered = {
    state: findByClass(v, "budgets-view")[0].getAttribute("data-state"),
    order: rows.map((r) => r.getAttribute("data-interval")),
    headings: rows.map((r) => (r.children.filter((c) => c.tagName === "H2")[0] || {}).textContent),
    bars: bars.map((b) => ({ role: b.getAttribute("role"), label: b.getAttribute("aria-label"), min: b.getAttribute("aria-valuemin"), max: b.getAttribute("aria-valuemax"), now: b.getAttribute("aria-valuenow"), text: b.getAttribute("aria-valuetext") })),
    percents: findByClass(v, "budget-percent").map((p) => (p.textContent || "").trim()),
    fills: findByClass(v, "budget-bar-fill").map((f) => f.style.width),
    exceededChips: findByClass(v, "budget-exceeded").map((c) => textOf(c).trim()),
    exceededSymbolHidden: findByClass(v, "budget-exceeded-symbol").map((s) => s.getAttribute("aria-hidden")),
    exceededNotes: findByClass(v, "budget-exceeded-note").map((n) => (n.textContent || "").trim()),
    resetTexts: findByClass(v, "budget-reset").map((r) => textOf(r).trim()),
    times: findByClass(v, "budget-reset").map((r) => { const tm = r.querySelector("time"); return tm ? { datetime: tm.getAttribute("datetime"), title: tm.getAttribute("title") } : null; }),
    epochShown: t.indexOf("1970") !== -1,
    extraShown: t.indexOf("secret_extra") !== -1 || t.indexOf("leak") !== -1,
    summary: (findById(v, "budgets-summary") || {}).textContent,
    byok: (findById(v, "budgets-byok") || {}).textContent,
    refusalNote: (findByClass(v, "budget-refusal-note")[0] || {}).textContent,
    text: t,
    announcer: announcer(),
  };
  // a single over-limit row: valuenow capped, valuetext keeps actual spend, fill 100%
  await signedIn(OWNER);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody([{ id: "x", interval: "daily", limit_micro_usd: 20000000, spent_micro_usd: 25000000, period_end: "2026-12-24T00:00:00+00:00", exceeded: true }]));
  C.render({ focus: false });
  await flush();
  const overBar = findByClass(view(), "budget-bar")[0];
  out.over = {
    max: overBar.getAttribute("aria-valuemax"), now: overBar.getAttribute("aria-valuenow"),
    text: overBar.getAttribute("aria-valuetext"),
    percent: (findByClass(view(), "budget-percent")[0] || {}).textContent,
    fill: (findByClass(view(), "budget-bar-fill")[0] || {}).style.width,
    chip: findByClass(view(), "budget-exceeded").map((c) => textOf(c).trim())[0],
  };
}

// ---- state machine ----
async function stateScenario(roles, idBody, requestId) {
  await signedIn(roles || OWNER);
  windowMock.location.hash = "#/budgets";
  const r = Object.assign({}, idBody);
  if (requestId) r.requestId = requestId;
  responses.push(r);
  C.render({ focus: false });
  await flush();
  const v = view();
  const s = findByClass(v, "budgets-view")[0] || findByClass(v, "state-forbidden")[0] || v;
  return {
    state: s.getAttribute("data-state"),
    text: textOf(v),
    calls: calls.map((c) => c.method + " " + c.url),
    status: C.state.status,
    hash: windowMock.location.hash,
    docFlag: documentMock.documentElement.getAttribute("data-cloud-account"),
    link: findByClass(v, "button").map((a) => ({ tag: a.tagName, href: a.getAttribute("href"), text: (a.textContent || "").trim() })),
  };
}
out.sEmpty = await stateScenario(OWNER, okBody([]));
out.sForbidden = await stateScenario(OWNER, { status: 403, body: { detail: { error: { type: "forbidden", message: "no" } } } });
out.sDisabled = await stateScenario(OWNER, { status: 403, body: { detail: { error: { type: "cloud_account_disabled", message: "off" } } } });
out.sNotFound = await stateScenario(OWNER, { status: 404, body: { detail: { error: { type: "not_found", message: "not found" } } } });
out.s422 = await stateScenario(OWNER, { status: 422, body: { detail: { error: { type: "validation_error", message: "Workspace is archived." } } } });
out.s429 = await stateScenario(OWNER, { status: 429, body: { detail: { error: { type: "rate_limited", message: "slow" } } } });
out.s500 = await stateScenario(OWNER, { status: 500, body: { detail: { error: { type: "internal", message: "boom" } } } }, "req-7");
// loading state is rendered before the response resolves
await signedIn(OWNER);
windowMock.location.hash = "#/budgets";
responses.push(okBody([]));
C.render({ focus: false });
{
  const v = view();
  const loading = findByClass(v, "budgets-status")[0];
  out.sLoading = { state: findByClass(v, "budgets-view")[0].getAttribute("data-state"), busy: loading ? loading.getAttribute("aria-busy") : null, role: loading ? loading.getAttribute("role") : null, text: loading ? textOf(loading) : "", announcer: announcer() };
  await flush();
}
// 401 while reading: signed out prompt and sign-in hash
await signedIn(OWNER);
windowMock.location.hash = "#/budgets";
responses.push({ status: 401, body: { detail: { error: { type: "unauthenticated", message: "expired" } } } });
C.render({ focus: false });
await flush();
out.s401 = { status: C.state.status, hash: windowMock.location.hash, calls: calls.map((c) => c.method + " " + c.url) };

// ---- workspace selection: scope, is_default, first, explicit query, selector change ----
async function pickedWorkspace(workspaces, scope, hash) {
  await signedIn(OWNER, workspaces, scope);
  windowMock.location.hash = hash || "#/budgets";
  responses.push(okBody([]));
  C.render({ focus: false });
  await flush();
  return { ws: C.state.budgetsWorkspace, calls: calls.map((c) => c.method + " " + c.url), hash: windowMock.location.hash, selectValue: (findById(view(), "budgets-workspace") || {}).value };
}
out.wsDefault = await pickedWorkspace([{ id: "w1", name: "First" }, { id: "w2", name: "Second", is_default: true }, { id: "w3", name: "Third" }], "org:o1");
out.wsScope = await pickedWorkspace([{ id: "w1", name: "First" }, { id: "w2", name: "Second", is_default: true }, { id: "w3", name: "Third" }], "workspace:w3");
out.wsFirst = await pickedWorkspace([{ id: "w1", name: "First" }, { id: "w2", name: "Second" }], null);
out.wsExplicit = await pickedWorkspace([{ id: "w1", name: "First", is_default: true }, { id: "w2", name: "Second" }], "org:o1", "#/budgets?workspace=w2");
out.wsExplicitUnknown = await pickedWorkspace([{ id: "w1", name: "First", is_default: true }], "org:o1", "#/budgets?workspace=missing_ws_cwp05");
// selector change updates the hash (the hashchange handler re-renders in the browser)
await signedIn(OWNER);
windowMock.location.hash = "#/budgets";
responses.push(okBody([]));
C.render({ focus: false });
await flush();
{
  const v = view();
  const sel = findById(v, "budgets-workspace");
  const labels = sel.children.map((o) => ({ value: o.getAttribute("value"), text: (o.textContent || "").trim() }));
  sel.value = "w2";
  sel.dispatchEvent({ type: "change" });
  out.selectChange = { labels, value: sel.value, hash: windowMock.location.hash, focusControl: C.state.focusControlId };
  responses.push(okBody([]));
  C.render({ focus: false });
  await flush();
  out.selectChangeCalls = calls.map((c) => c.method + " " + c.url);
}

// ---- empty state action + add dialog flow: invalid -> empty -> valid save -> re-read ----
await signedIn(OWNER);
windowMock.location.hash = "#/budgets";
responses.push(okBody([]));
C.render({ focus: false });
await flush();
{
  const v = view();
  out.emptyView = {
    state: findByClass(v, "budgets-view")[0].getAttribute("data-state"),
    text: textOf(v),
    rows: findByClass(v, "budget-row").length,
    addDisabled: findById(v, "budgets-add").disabled,
    addName: (findById(v, "budgets-add") || {}).textContent,
    refusalNote: findByClass(v, "budget-refusal-note").length,
    byok: (findById(v, "budgets-byok") || {}).textContent,
    metrics: findByClass(v, "metric-value").length,
  };
  // open the add dialog
  findById(v, "budgets-add").click();
  const d = dialog("budget-edit-dialog");
  out.addOpen = {
    hidden: d.hidden,
    labelledby: d.getAttribute("aria-labelledby"),
    describedby: d.getAttribute("aria-describedby"),
    title: (findById(d, "budget-edit-title") || {}).textContent,
    focusId: documentMock.activeElement && documentMock.activeElement.id,
    values: ["budget-daily", "budget-weekly", "budget-monthly", "budget-lifetime"].map((id) => findById(d, id).value),
    saveDisabled: findById(d, "budget-save").disabled,
    described: findById(d, "budget-daily").getAttribute("aria-describedby"),
    hintExists: Boolean(findById(d, "budget-edit-hint")),
    errorRole: findById(d, "budget-edit-error").getAttribute("role"),
  };
  const input = (id, val) => { const el = findById(d, id); el.value = val; el.dispatchEvent({ type: "input" }); };
  input("budget-daily", "5");
  input("budget-monthly", "4");
  out.addOrderInvalid = { error: findById(d, "budget-edit-error").textContent, saveDisabled: findById(d, "budget-save").disabled, puts: calls.filter((c) => c.method === "PUT").length };
  input("budget-daily", "abc");
  out.addBadAmount = { error: findById(d, "budget-edit-error").textContent, saveDisabled: findById(d, "budget-save").disabled };
  input("budget-daily", "");
  input("budget-monthly", "");
  out.addAllEmpty = { error: findById(d, "budget-edit-error").textContent, saveDisabled: findById(d, "budget-save").disabled };
  input("budget-daily", "5");
  input("budget-weekly", "10");
  input("budget-monthly", "20");
  out.addValidDraft = { error: findById(d, "budget-edit-error").textContent, saveDisabled: findById(d, "budget-save").disabled };
  const putBefore = calls.length;
  responses.push({ status: 200, body: { budgets: [], include_byok_spend: false } });
  responses.push(okBody([
    { id: "m1", interval: "monthly", limit_micro_usd: 20000000, spent_micro_usd: 0, period_start: "2026-12-01T00:00:00+00:00", period_end: "2027-01-01T00:00:00+00:00", exceeded: false },
    { id: "w1", interval: "weekly", limit_micro_usd: 10000000, spent_micro_usd: 0, period_start: "2026-12-21T00:00:00+00:00", period_end: "2026-12-28T00:00:00+00:00", exceeded: false },
    { id: "d1", interval: "daily", limit_micro_usd: 5000000, spent_micro_usd: 0, period_start: "2026-12-23T00:00:00+00:00", period_end: "2026-12-24T00:00:00+00:00", exceeded: false },
  ]));
  findById(d, "budget-edit-form").dispatchEvent({ type: "submit", preventDefault() {} });
  await flush();
  out.saved = {
    hidden: d.hidden,
    calls: calls.slice(putBefore).map((c) => c.method + " " + c.url),
    put: calls.filter((c) => c.method === "PUT").map((c) => ({ url: c.url, body: c.body, csrf: c.csrf })),
    notice: C.state.budgetsNotice,
    announcer: announcer(),
    state: findByClass(view(), "budgets-view")[0].getAttribute("data-state"),
    order: findByClass(view(), "budget-row").map((r) => r.getAttribute("data-interval")),
  };
}

// ---- unchanged save disabled; edit prefilled; remove by resending the remaining set; remove last sends [] ----
{
  await signedIn(OWNER);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody(ROWS.slice(2)));
  C.render({ focus: false });
  await flush();
  const v = view();
  findById(v, "budget-edit-daily").click();
  const d = dialog("budget-edit-dialog");
  out.editOpen = {
    title: (findById(d, "budget-edit-title") || {}).textContent,
    values: ["budget-daily", "budget-weekly", "budget-monthly", "budget-lifetime"].map((id) => findById(d, id).value),
    saveDisabled: findById(d, "budget-save").disabled,
  };
  const daily = findById(d, "budget-daily");
  daily.value = "8";
  daily.dispatchEvent({ type: "input" });
  out.editChanged = { saveDisabled: findById(d, "budget-save").disabled };
  daily.value = "5";
  daily.dispatchEvent({ type: "input" });
  out.editBackToOriginal = { saveDisabled: findById(d, "budget-save").disabled };
  findById(d, "budget-edit-cancel").click();
  out.editCancel = { hidden: d.hidden, focusId: documentMock.activeElement && documentMock.activeElement.id };
  // remove daily
  findById(v, "budget-remove-daily").click();
  const r = dialog("budget-remove-dialog");
  out.removeOpen = {
    hidden: r.hidden,
    labelledby: r.getAttribute("aria-labelledby"),
    describedby: r.getAttribute("aria-describedby"),
    title: (findById(r, "budget-remove-title") || {}).textContent,
    desc: (findById(r, "budget-remove-desc") || {}).textContent,
    confirmText: (findById(r, "budget-remove-confirm") || {}).textContent,
    confirmClass: findById(r, "budget-remove-confirm").className,
    cancelText: (findById(r, "budget-remove-cancel") || {}).textContent,
    focusId: documentMock.activeElement && documentMock.activeElement.id,
  };
  const putBefore = calls.length;
  responses.push({ status: 200, body: { budgets: [], include_byok_spend: false } });
  responses.push(okBody([ROWS[2]]));
  findById(r, "budget-remove-confirm").click();
  await flush();
  out.removedOne = {
    hidden: r.hidden,
    calls: calls.slice(putBefore).map((c) => c.method + " " + c.url),
    put: calls.filter((c) => c.method === "PUT").map((c) => c.body),
    state: findByClass(view(), "budgets-view")[0].getAttribute("data-state"),
    order: findByClass(view(), "budget-row").map((x) => x.getAttribute("data-interval")),
    notice: C.state.budgetsNotice,
    announcer: announcer(),
    summary: (findById(view(), "budgets-summary") || {}).textContent,
  };
  // remove the last remaining interval -> PUT {"budgets":[]}
  const v2 = view();
  findById(v2, "budget-remove-weekly").click();
  const r2 = dialog("budget-remove-dialog");
  const putsBeforeLast = calls.filter((c) => c.method === "PUT").length;
  responses.push({ status: 200, body: { budgets: [], include_byok_spend: false } });
  responses.push(okBody([]));
  findById(r2, "budget-remove-confirm").click();
  await flush();
  const lastPuts = calls.filter((c) => c.method === "PUT").slice(putsBeforeLast);
  out.removedLast = {
    put: lastPuts.map((c) => c.body),
    state: findByClass(view(), "budgets-view")[0].getAttribute("data-state"),
    rows: findByClass(view(), "budget-row").length,
    text: textOf(view()),
    announcer: announcer(),
  };
}

// ---- save/remove 422, 403, 500 and 404 outcomes ----
{
  await signedIn(OWNER);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody([]));
  C.render({ focus: false });
  await flush();
  findById(view(), "budgets-add").click();
  const d = dialog("budget-edit-dialog");
  const day = findById(d, "budget-daily");
  day.value = "5";
  day.dispatchEvent({ type: "input" });
  const before = calls.length;
  responses.push({ status: 422, body: { detail: { error: { type: "validation_error", message: "Workspace is archived." } } } });
  findById(d, "budget-edit-form").dispatchEvent({ type: "submit", preventDefault() {} });
  await flush();
  out.save422 = {
    dialogHidden: d.hidden,
    error: findById(d, "budget-edit-error").textContent,
    errorRole: findById(d, "budget-edit-error").getAttribute("role"),
    focusId: documentMock.activeElement && documentMock.activeElement.id,
    saveDisabled: findById(d, "budget-save").disabled,
    calls: calls.slice(before).map((c) => c.method + " " + c.url),
  };
  responses.push({ status: 422, body: { detail: { error: { type: "validation_error", message: "budget list invalid" } } } });
  findById(d, "budget-edit-form").dispatchEvent({ type: "submit", preventDefault() {} });
  await flush();
  out.save422NoMessage = { error: findById(d, "budget-edit-error").textContent };
  findById(d, "budget-edit-cancel").click();
  // remove 403 closes the dialog and shows the forbidden state
  await signedIn(OWNER);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody([ROWS[3]]));
  C.render({ focus: false });
  await flush();
  findById(view(), "budget-remove-daily").click();
  const r = dialog("budget-remove-dialog");
  responses.push({ status: 403, body: { detail: { error: { type: "forbidden", message: "no" } } } });
  findById(r, "budget-remove-confirm").click();
  await flush();
  out.remove403 = { hidden: r.hidden, state: findByClass(view(), "budgets-view")[0].getAttribute("data-state"), text: textOf(view()) };
  // remove 500 keeps the dialog open with the request id
  await signedIn(OWNER);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody([ROWS[3]]));
  C.render({ focus: false });
  await flush();
  findById(view(), "budget-remove-daily").click();
  const r2 = dialog("budget-remove-dialog");
  responses.push({ status: 500, body: { detail: { error: { type: "internal", message: "boom" } } }, requestId: "req-9" });
  findById(r2, "budget-remove-confirm").click();
  await flush();
  out.remove500 = { hidden: r2.hidden, error: findById(r2, "budget-remove-error").textContent, confirmDisabled: findById(r2, "budget-remove-confirm").disabled };
  // 404 on write closes and shows the neutral not-found state
  await signedIn(OWNER);
  windowMock.location.hash = "#/budgets";
  responses.push(okBody([]));
  C.render({ focus: false });
  await flush();
  findById(view(), "budgets-add").click();
  const d2 = dialog("budget-edit-dialog");
  const day2 = findById(d2, "budget-daily");
  day2.value = "5";
  day2.dispatchEvent({ type: "input" });
  responses.push({ status: 404, body: { detail: { error: { type: "not_found", message: "gone" } } } });
  findById(d2, "budget-edit-form").dispatchEvent({ type: "submit", preventDefault() {} });
  await flush();
  out.save404 = { hidden: d2.hidden, state: findByClass(view(), "budgets-view")[0].getAttribute("data-state"), text: textOf(view()) };
}

// ---- whole-run request shapes ----
out.allCalls = calls.map((c) => c.method + " " + c.url);
out.putBodies = calls.filter((c) => c.method === "PUT").map((c) => c.body);
out.badCalls = calls.filter((c) => !["GET", "PUT"].includes(c.method) || !BUDGET_PATH.test(c.url) || (c.method === "PUT" && !c.csrf)).map((c) => c.method + " " + c.url);
console.log(JSON.stringify(out, null, 2));
})().catch((err) => { console.error(err && err.stack ? err.stack : String(err)); process.exit(1); });
"""


def _run() -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    proc = subprocess.run([node, "-e", VM_SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr[-3000:]
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def result() -> dict:
    return _run()


def test_budgets_contract_metadata_paths_and_pattern(result: dict) -> None:
    assert result["contract"] == {
        "intervals": ["daily", "weekly", "monthly", "lifetime"],
        "intervalOrder": ["lifetime", "monthly", "weekly", "daily"],
        "workspaceIdPattern": "^[A-Za-z0-9_-]{1,64}$",
        "editRoles": ["org_owner", "org_admin"],
        "microUsdScale": 1000000,
        "contract": "budgets-v1",
    }
    assert result["path"] == "/admin/workspaces/ws-1/budgets"
    assert result["pathEnc"] == "/admin/workspaces/a%2Fb/budgets"
    assert result["parse"] == ["abc_1", None, None, None, "ok_id-1"]
    assert result["labels"] == ["Daily", "Weekly", "Monthly", "Lifetime", "yearly"]


def test_micro_usd_math_is_exact_string_and_integer_only(result: dict) -> None:
    assert result["format"] == [
        "$0.00",
        "$0.000001",
        "$1.25",
        "$1.50",
        "$5.00",
        "$1,234.56789",
        "$100.00",
        "-",
        "-",
        "-",
        "$5.00",
        "-",
    ]
    assert result["toMicro"] == [
        5000000,
        5000001,
        None,
        None,
        None,
        None,
        None,
        None,
        2500000,
        100000,
        200000,
        100000,
        None,
        1999999,
    ]
    assert result["fromMicro"] == ["0", "0.000001", "1.25", "1.5", "5", "100", ""]


def test_ordering_validation_rules(result: dict) -> None:
    v = result["validate"]
    assert v["daily5Monthly4"]["ok"] is False and v["daily5Monthly4"]["code"] == "order"
    assert v["daily5Monthly4"]["error"] == "Monthly limit must be greater than or equal to the daily limit."
    assert v["daily5Monthly5"]["ok"] is True and v["daily5Monthly5"]["set"] == [
        {"interval": "daily", "limit_micro_usd": 5000000},
        {"interval": "monthly", "limit_micro_usd": 5000000},
    ]
    assert v["weekly10Lifetime9"]["ok"] is False
    assert v["weekly10Lifetime9"]["error"] == "Lifetime limit must be greater than or equal to the weekly limit."
    assert v["monthlyOnly"]["ok"] is True and v["monthlyOnly"]["set"] == [{"interval": "monthly", "limit_micro_usd": 100000000}]
    assert v["allFour"]["ok"] is True
    assert [s["interval"] for s in v["allFour"]["set"]] == ["daily", "weekly", "monthly", "lifetime"]
    # equal values across configured intervals are valid; only configured intervals are compared
    assert v["equalAcross"]["ok"] is True
    assert v["badAmount"]["ok"] is False and v["badAmount"]["error"] == "Enter a positive USD amount with up to 6 decimals."
    assert v["zero"]["ok"] is False and v["zero"]["code"] == "amount"
    assert v["empty"]["ok"] is False and v["empty"]["code"] == "empty"
    assert v["empty"]["error"] == "Nothing to save. Use Remove to clear a budget."
    assert result["same"] == [True, False, True]


def test_role_matrix_for_add_edit_remove(result: dict) -> None:
    roles = result["roles"]
    for name in ("org_owner", "org_admin"):
        r = roles[name]
        assert r["canEdit"] is True, name
        assert r["addDisabled"] is False and r["editDisabled"] is False and r["removeDisabled"] is False, name
        assert r["addDescribedBy"] is None and r["editDescribedBy"] is None and r["reason"] == "", name
        assert r["state"] == "ready"
    for name in ("org_viewer", "workspace_admin", "workspace_member", "workspace_viewer"):
        r = roles[name]
        assert r["canEdit"] is False, name
        assert r["addDisabled"] is True and r["editDisabled"] is True and r["removeDisabled"] is True, name
        assert r["addDescribedBy"] == "budgets-edit-reason", name
        assert r["editDescribedBy"] == "budgets-edit-reason" and r["removeDescribedBy"] == "budgets-edit-reason", name
        assert r["reason"] == "Requires Org Owner or Org Admin", name
        # control is rendered disabled, never hidden
        assert r["state"] == "ready"


def test_rendering_server_order_progressbar_exceeded_and_reset(result: dict) -> None:
    r = result["rendered"]
    assert r["state"] == "ready"
    assert r["order"] == ["lifetime", "monthly", "weekly", "daily"]
    assert r["headings"] == ["Lifetime", "Monthly", "Weekly", "Daily"]
    bars = r["bars"]
    assert [b["role"] for b in bars] == ["progressbar"] * 4
    assert [b["label"] for b in bars] == [
        "Lifetime budget usage",
        "Monthly budget usage",
        "Weekly budget usage",
        "Daily budget usage",
    ]
    assert all(b["min"] == "0" for b in bars)
    life, month, week, day = bars
    assert life["max"] == "100000000" and life["now"] == "5000000" and life["text"] == "$5.00 of $100.00"
    assert month["max"] == "20000000" and month["now"] == "20000000" and month["text"] == "$20.00 of $20.00"
    # missing spent_micro_usd renders "-", never a fabricated zero
    assert week["max"] == "10000000" and not week["now"] and week["text"] == "- of $10.00"
    assert day["max"] == "5000000" and day["now"] == "1500000" and day["text"] == "$1.50 of $5.00"
    assert r["percents"] == ["Usage: 5%", "Usage: 100%+", "Usage: -", "Usage: 30%"]
    assert r["fills"] == ["5%", "100%", "0%", "30%"]
    assert r["exceededChips"] == ["! Exceeded"]
    assert r["exceededSymbolHidden"] == ["true"]
    assert r["exceededNotes"] == [
        "Workspace monthly budget exceeded. Requests in this workspace are refused with 403 until the limit is raised or the period resets."
    ]
    assert r["resetTexts"][0] == "No reset"
    assert all(t.startswith("Resets ") for t in r["resetTexts"][1:])
    assert r["times"][0] is None
    assert all(t is not None and t["datetime"] == t["title"] and t["datetime"].endswith("Z") for t in r["times"][1:])
    # the lifetime epoch period_start is never shown; unknown extra fields are ignored
    assert r["epochShown"] is False
    assert r["extraShown"] is False
    assert r["summary"] == "4 budgets configured"
    assert r["byok"] == "Include BYOK spend: Off"
    assert "BYOK credentials are not available in this version; this setting has no effect." in r["text"]
    assert "When a limit is reached, requests in this workspace are refused with HTTP 403 naming the exceeded interval." in r["refusalNote"]
    assert r["announcer"] == "Budgets"
    o = result["over"]
    assert o["max"] == "20000000" and o["now"] == "20000000" and o["text"] == "$25.00 of $20.00"
    assert o["percent"] == "Usage: 100%+" and o["fill"] == "100%"
    assert o["chip"] == "! Exceeded"


def test_state_machine_honest_states(result: dict) -> None:
    e = result["sEmpty"]
    assert e["state"] == "empty"
    assert "No workspace budgets set." in e["text"] and "This workspace has no spend ceiling." in e["text"]
    assert e["calls"] == ["GET /admin/workspaces/w1/budgets"]
    loading = result["sLoading"]
    assert loading["state"] == "loading" and loading["busy"] == "true" and loading["role"] == "status"
    assert "$" not in loading["text"] and "Loading..." in loading["text"]
    assert loading["announcer"] == "Budgets \u2014 loading"
    f = result["sForbidden"]
    assert f["state"] == "forbidden"
    assert "You do not have permission to view budgets. Ask an org owner or org admin." in f["text"]
    d = result["sDisabled"]
    assert d["status"] == "disabled" and d["docFlag"] == "disabled"
    nf = result["sNotFound"]
    assert nf["state"] == "not-found" and "Workspace not found." in nf["text"]
    assert {"tag": "A", "href": "#/budgets", "text": "Back to budgets"} in nf["link"]
    assert "another organisation" not in nf["text"].lower()
    v422 = result["s422"]
    assert v422["state"] == "error" and "Workspace is archived." in v422["text"]
    r429 = result["s429"]
    assert r429["state"] == "error" and "Too many requests. Try again later." in r429["text"]
    s500 = result["s500"]
    assert s500["state"] == "error" and "Something went wrong. Retry." in s500["text"] and "Request ID: req-7" in s500["text"]
    assert "Retry" in s500["text"]
    s401 = result["s401"]
    assert s401["status"] == "signed_out" and s401["hash"] == "#/sign-in"
    assert s401["calls"] == ["GET /admin/workspaces/w1/budgets"]


def test_workspace_selection_and_selector_change(result: dict) -> None:
    assert result["wsDefault"]["ws"] == "w2"
    assert result["wsDefault"]["calls"] == ["GET /admin/workspaces/w2/budgets"]
    assert result["wsDefault"]["hash"] == "#/budgets"
    assert result["wsScope"]["ws"] == "w3"
    assert result["wsScope"]["calls"] == ["GET /admin/workspaces/w3/budgets"]
    assert result["wsFirst"]["ws"] == "w1"
    assert result["wsExplicit"]["ws"] == "w2"
    assert result["wsExplicit"]["calls"] == ["GET /admin/workspaces/w2/budgets"]
    assert result["wsExplicit"]["hash"] == "#/budgets?workspace=w2"
    # a syntactically valid unknown id is still requested; the server's 404 decides
    assert result["wsExplicitUnknown"]["ws"] == "missing_ws_cwp05"
    assert result["wsExplicitUnknown"]["calls"] == ["GET /admin/workspaces/missing_ws_cwp05/budgets"]
    sc = result["selectChange"]
    assert sc["labels"] == [
        {"value": "w1", "text": "Workspace: Default"},
        {"value": "w2", "text": "Workspace: Second"},
    ]
    assert sc["hash"] == "#/budgets?workspace=w2"
    assert sc["focusControl"] == "budgets-workspace"
    assert result["selectChangeCalls"] == ["GET /admin/workspaces/w1/budgets", "GET /admin/workspaces/w2/budgets"]


def test_add_dialog_full_set_flow_and_announcer(result: dict) -> None:
    ev = result["emptyView"]
    assert ev["state"] == "empty" and ev["rows"] == 0
    assert ev["addDisabled"] is False and ev["addName"] == "Add budget"
    assert ev["refusalNote"] == 0 and ev["byok"] == "Include BYOK spend: Off"
    assert ev["metrics"] == 0
    ao = result["addOpen"]
    assert ao["hidden"] is False
    assert ao["labelledby"] == "budget-edit-title" and ao["describedby"] == "budget-edit-desc"
    assert ao["title"] == "Add workspace budget"
    assert ao["focusId"] == "budget-daily"
    assert ao["values"] == ["", "", "", ""]
    assert ao["saveDisabled"] is True
    assert ao["described"] == "budget-edit-hint" and ao["hintExists"] is True
    assert ao["errorRole"] == "alert"
    oi = result["addOrderInvalid"]
    assert oi["error"] == "Monthly limit must be greater than or equal to the daily limit."
    assert oi["saveDisabled"] is True and oi["puts"] == 0
    assert result["addBadAmount"] == {"error": "Enter a positive USD amount with up to 6 decimals.", "saveDisabled": True}
    assert result["addAllEmpty"] == {"error": "Nothing to save. Use Remove to clear a budget.", "saveDisabled": True}
    assert result["addValidDraft"] == {"error": "", "saveDisabled": False}
    saved = result["saved"]
    assert saved["hidden"] is True
    assert saved["calls"] == [
        "PUT /admin/workspaces/w1/budgets",
        "GET /admin/workspaces/w1/budgets",
    ]
    assert saved["put"] == [
        {
            "url": "/admin/workspaces/w1/budgets",
            "body": json.dumps(
                {
                    "budgets": [
                        {"interval": "daily", "limit_micro_usd": 5000000},
                        {"interval": "weekly", "limit_micro_usd": 10000000},
                        {"interval": "monthly", "limit_micro_usd": 20000000},
                    ]
                },
                separators=(",", ":"),
            ),
            "csrf": True,
        }
    ]
    assert saved["notice"] == "Workspace budgets saved."
    assert saved["announcer"] == "Workspace budgets saved."
    assert saved["state"] == "ready"
    assert saved["order"] == ["monthly", "weekly", "daily"]


def test_edit_and_remove_by_resending_full_set(result: dict) -> None:
    eo = result["editOpen"]
    assert eo == {
        "title": "Edit workspace budgets",
        "values": ["5", "10", "", ""],
        "saveDisabled": True,
    }
    assert result["editChanged"] == {"saveDisabled": False}
    assert result["editBackToOriginal"] == {"saveDisabled": True}
    assert result["editCancel"] == {"hidden": True, "focusId": "budget-edit-daily"}
    ro = result["removeOpen"]
    assert ro["hidden"] is False
    assert ro["labelledby"] == "budget-remove-title" and ro["describedby"] == "budget-remove-desc"
    assert ro["title"] == "Remove workspace budget"
    assert ro["desc"] == "Remove the daily workspace budget ($5.00)? Requests will no longer be checked against this limit."
    assert ro["confirmText"] == "Remove budget" and "button-danger" in ro["confirmClass"]
    assert ro["cancelText"] == "Cancel"
    assert ro["focusId"] == "budget-remove-confirm"
    rm = result["removedOne"]
    assert rm["hidden"] is True
    assert rm["calls"] == ["PUT /admin/workspaces/w1/budgets", "GET /admin/workspaces/w1/budgets"]
    assert rm["state"] == "ready" and rm["order"] == ["weekly"]
    assert rm["notice"] == "Workspace budget removed." and rm["announcer"] == "Workspace budget removed."
    assert rm["summary"] == "1 budget configured"
    assert result["removedLast"]["put"] == [json.dumps({"budgets": []}, separators=(",", ":"))]
    assert result["removedLast"]["state"] == "empty" and result["removedLast"]["rows"] == 0
    assert "No workspace budgets set." in result["removedLast"]["text"]
    assert result["removedLast"]["announcer"] == "Workspace budget removed."


def test_write_error_outcomes(result: dict) -> None:
    s422 = result["save422"]
    assert s422["dialogHidden"] is False
    assert s422["error"] == "Workspace is archived." and s422["errorRole"] == "alert"
    assert s422["focusId"] == "budget-edit-error"
    assert s422["saveDisabled"] is False
    assert s422["calls"] == ["PUT /admin/workspaces/w1/budgets"]
    assert result["save422NoMessage"]["error"] == "budget list invalid"
    r403 = result["remove403"]
    assert r403["hidden"] is True and r403["state"] == "forbidden"
    assert "You do not have permission to view budgets. Ask an org owner or org admin." in r403["text"]
    r500 = result["remove500"]
    assert r500["hidden"] is False
    assert r500["error"] == "Something went wrong. Retry. Request ID: req-9"
    assert r500["confirmDisabled"] is False
    s404 = result["save404"]
    assert s404["hidden"] is True and s404["state"] == "not-found" and "Workspace not found." in s404["text"]


def test_only_get_and_put_budgets_routes_in_the_whole_run(result: dict) -> None:
    assert result["badCalls"] == []
    assert all(c.startswith(("GET /admin/workspaces/", "PUT /admin/workspaces/")) for c in result["allCalls"])
    for body in result["putBodies"]:
        parsed = json.loads(body)
        assert list(parsed.keys()) == ["budgets"]
        for item in parsed["budgets"]:
            assert set(item.keys()) == {"interval", "limit_micro_usd"}
            assert item["interval"] in ("daily", "weekly", "monthly", "lifetime")
            assert isinstance(item["limit_micro_usd"], int) and not isinstance(item["limit_micro_usd"], bool)
            assert item["limit_micro_usd"] >= 1


def test_budgets_source_has_no_patch_activity_or_float_money() -> None:
    js = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    start = js.find("// C-WP-05 Budgets")
    end = js.find("window.Compass = {", start)
    assert start != -1 and end > start
    section = js[start:end]
    for marker in (
        "PATCH",
        "/settings",
        "/budgets/activity",
        "/admin/api-keys",
        "/admin/usage",
        "parseFloat(",
        "toFixed(",
        "innerHTML",
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "Authorization",
        "http://",
        "https://",
        "api_key",
    ):
        assert marker not in section, marker
    assert 'id="budget-edit-dialog"' in html and 'id="budget-remove-dialog"' in html
    assert js.count("api_key") == 1
