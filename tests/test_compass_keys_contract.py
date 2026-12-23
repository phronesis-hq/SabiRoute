"""C-WP-04 customer Keys contract (Node VM simulation; doc 09 §5 paths only).

Fact for the gate: the module under test is ``web/compass/compass.js`` (the
customer Compass shell) plus ``web/compass/index.html`` (route registry).  The
behaviour under test is the C-WP-04 Keys surface: list and detail render,
create + one-time reveal, rotate, typed-name revoke, rate-limit and budget
edit/clear, role-matrix gating, and honest loading/empty/forbidden/error/404
states.  Existing sibling tests: ``tests/test_compass_auth_contract.py``,
``tests/test_compass_activity_contract.py``, ``tests/test_compass_route_registry.py``,
``tests/test_compass_webapp_static.py``, ``tests/test_compass_a11y_contract.py``,
``tests/test_compass_a11y_tree.py``; this file adds the keys contract.
Owner instruction (accepted): build and gate C-WP-04 per
``docs/planning/C_WP04_KEYS_SCOPE_SPEC.md`` (accepted 2026-12-22, Phase 83)
without backend routes, S3/S4, operator console, PATCH, reconcile-lineage,
/v1 or operator writes, and with no branch/commit/merge/rebase/push.

Every check below drives the real compass.js against a strict fetch mock that
refuses any path or method outside the accepted S2 tenant key routes.  The
mock never stores request bodies, and assertions on the one-time secret
compare lengths and shapes only.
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
const ALLOWED = [
  /^\/admin\/auth\/me$/,
  /^\/admin\/org\/workspaces\?limit=200$/,
  /^\/admin\/api-keys$/,
  /^\/admin\/api-keys\?limit=\d+&offset=\d+$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}\/(rotate|revoke|rate-limit|budget)$/,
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
  el.click = function () { el.dispatchEvent({ type: "click", preventDefault() {} }); };
  el.querySelector = function (sel) { return el.querySelectorAll(sel)[0] || null; };
  el.querySelectorAll = function (sel) {
    const out = [];
    (function walk(n) {
      (n.children || []).forEach((c) => {
        const ok = sel.split(",").map((s) => s.trim()).some((s) => {
          if (s === "a[href]") return c.tagName === "A" && c.getAttribute("href");
          const m = /^\[([a-z-]+)(?:="([^"]*)")?\]$/.exec(s);
          if (m) return m[2] === undefined ? c.getAttribute(m[1]) !== null : c.getAttribute(m[1]) === m[2];
          return false;
        });
        if (ok) out.push(c);
        walk(c);
      });
    })(el);
    return out;
  };
  el.contains = function (node) { let n = node; while (n) { if (n === el) return true; n = n.parentNode; } return false; };
  return el;
}

const elements = {};
const documentMock = {
  title: "", activeElement: null, addEventListener() {},
  createElement(tag) { return makeElement(tag); },
  getElementById(id) {
    if (!elements[id]) {
      const el = makeElement("div");
      el.setAttribute("id", id);
      el.id = id;
      if (id === "key-reveal-dialog") { el.className = "dialog reveal-dialog"; el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true"); el.setAttribute("tabindex", "-1"); el.hidden = true; }
      if (id === "keys-create-dialog" || id === "key-rotate-dialog" || id === "key-revoke-dialog" || id === "keys-confirm-dialog") { el.className = "dialog"; el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true"); el.hidden = true; }
      elements[id] = el;
    }
    return elements[id];
  },
  querySelector(sel) {
    if (sel === 'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])') {
      const scope = global.openDialogScope;
      return scope ? scope.querySelector(sel) : null;
    }
    return null;
  },
  querySelectorAll() { return []; },
  body: makeElement("body"), documentElement: makeElement("html"),
};
documentMock.getElementById("compass-route-registry").textContent = registry;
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
  calls.push({ n: calls.length + 1, url: String(url), method, csrf: headers["X-Sabi-Tenant-Request"] === "1", hasBody: Boolean(opts && opts.body), linked: Boolean(elements["keys-create-dialog"] && elements["key-reveal-dialog"] && elements["key-reveal-dialog"].hidden === false) });
  if (!pathAllowed(String(url))) throw new Error("forbidden path " + url);
  if (method !== "GET" && headers["X-Sabi-Tenant-Request"] !== "1") throw new Error("missing tenant header " + url);
  const isListGet = method === "GET" && /^\/admin\/api-keys\?/.test(String(url));
  const next = responses.length ? responses.shift() : (isListGet ? { status: 200, body: { items: [], count: 0, limit: 50, offset: 0 } } : { status: 200, body: { ok: true } });
  let resolveNext;
  const gate = new Promise((r) => { resolveNext = r; });
  hold.push(() => { resolveNext(next); });
  return {
    ok: next.status >= 200 && next.status < 300,
    status: next.status,
    __release: () => gate,
    headers: { get(name) { return /request-id/i.test(name) && next.requestId ? next.requestId : null; } },
    text: async () => { await gate; return JSON.stringify(next.body); },
  };
};
async function settle(promise) {
  let done = false;
  promise.then(() => { done = true; }, () => { done = true; });
  const end = Date.now() + 1000;
  while (!done && Date.now() < end) {
    while (hold.length) hold.pop()();
    await new Promise((r) => setTimeout(r, 2));
  }
  return done;
}

async function flush() {
  // Release every held mock response; wait until the app stops issuing new ones.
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

function walk(node, fn) { fn(node); (node.children || []).forEach((c) => walk(c, fn)); }
function textOf(node) { let out = ""; walk(node, (n) => { if (n.textContent && !(n.children || []).length) out += n.textContent + " | "; }); return out; }
function findByClass(node, cls) { const out = []; walk(node, (n) => { if (String(n.className || "").split(" ").indexOf(cls) !== -1) out.push(n); }); return out; }
function findById(node, id) { let found = null; walk(node, (n) => { if (n.id === id) found = n; }); return found; }

async function signedIn(roles) {
  calls.length = 0;
  responses.length = 0;
  Object.keys(elements).forEach((k) => delete elements[k]);
  C.state.status = "signed_out";
  C.state.roles = roles;
  C.state.me = { member: { id: "m1", email: "owner@example.com" }, organisation: { id: "o1", name: "Acme" }, roles };
  C.state.workspaces = [];
  C.state.scope = null;
  C.state.keysNotice = null;
  C.state.keysListStatus = "idle"; C.state.keysListKey = null; C.state.keysList = null;
  C.state.keysDetailStatus = "idle"; C.state.keysDetailKey = null; C.state.keysDetail = null;
  C.state.keysListSeq += 1; C.state.keysDetailSeq += 1;
  C.state.status = "signed_in";
  C.state.scopeLoaded = true;
}

const OWNER = [{ scope_type: "org", role: "org_owner", scope_id: "o1" }];
const MEMBER = [{ scope_type: "workspace", role: "workspace_member", scope_id: "w1" }];
const VIEWER = [{ scope_type: "org", role: "org_viewer", scope_id: "o1" }];

const out = {};
const jsSource = fs.readFileSync("web/compass/compass.js", "utf8");

// ---- pure helpers ----
out.contract = C.keysContract();
out.pathList = C.keysPath(null, null);
out.pathDetail = C.keysPath("abc_1", null);
out.pathRotate = C.keysPath("abc_1", "rotate");
out.pathRate = C.keysPath("abc_1", "rate-limit");
out.pathBudget = C.keysPath("abc_1", "budget");
out.pathEvil = C.keysPath("a/../b", "revoke");
function paramsObj(p) { const o = {}; p.forEach((v, k) => { o[k] = v; }); return o; }
out.qHigh = paramsObj(C.keysQuery(new URLSearchParams("limit=999&offset=-5&bogus=1")));
out.qLow = paramsObj(C.keysQuery(new URLSearchParams("limit=0&offset=0")));
out.qBad = paramsObj(C.keysQuery(new URLSearchParams("limit=abc&offset=1.5")));
out.qOk = paramsObj(C.keysQuery(new URLSearchParams("limit=20&offset=40&token=x")));
out.listDefault = C.keysListQuery(new URLSearchParams("")).toString();
out.listGiven = C.keysListQuery(new URLSearchParams("limit=999&offset=40")).toString();
out.hashDefault = C.keysHash(new URLSearchParams(""));
out.hashPaged = C.keysHash(new URLSearchParams("limit=20&offset=40&bogus=1"));
out.hashClamped = C.keysHash(new URLSearchParams("limit=999&offset=-5"));
out.detailHash = C.keyDetailHash("abc_1");
out.parseId = [C.parseKeyId("/keys/abc_1"), C.parseKeyId("/keys/a"), C.parseKeyId("/keys/" + "a".repeat(64)), C.parseKeyId("/keys/" + "a".repeat(65)), C.parseKeyId("/keys/a%2Fb"), C.parseKeyId("/keys/" + "A".repeat(64)), C.parseKeyId("/keys/"), C.parseKeyId("/keys/abc/def"), C.parseKeyId("/keys/" + "a".repeat(63) + "!")];
const SECRET_SHAPE = /^sr_live_[0-9a-f]{24}_[A-Za-z0-9_-]{43}$/;
const FAKE_SECRET = "sr_live_" + "0".repeat(24) + "_" + "A".repeat(43);
out.secretFrom = {
  ok: SECRET_SHAPE.test(C.oneTimeSecretFrom({ api_key: FAKE_SECRET, id: "x" }) || ""),
  none: C.oneTimeSecretFrom({ secret: FAKE_SECRET }),
  empty: C.oneTimeSecretFrom({ api_key: "" }),
  nullBody: C.oneTimeSecretFrom(null),
  number: C.oneTimeSecretFrom({ api_key: 7 }),
};
out.statusChip = [
  C.keyStatusOf({ revoked_at: null, expires_at: null }),
  C.keyStatusOf({ revoked_at: "2026-12-22T12:00:00Z" }),
  C.keyStatusOf({ revoked_at: null, expires_at: "2001-01-01T00:00:00Z" }),
  C.keyStatusOf({ revoked_at: null, expires_at: "2999-01-01T00:00:00Z" }),
];
out.allowlist = [C.allowlistSummary(null, "model"), C.allowlistSummary([], "model"), C.allowlistSummary(["fast", "cheap"], "model"), C.allowlistSummary(["openai"], "provider")];
out.rateSummary = [C.rateLimitSummary({}), C.rateLimitSummary({ rate_limit: { requests_per_minute: 60, burst_capacity: 10 } })];
out.budgetSummary = [
  C.budgetSummary({}),
  C.budgetSummary({ budget: { daily_tokens: 1000, monthly_tokens: null, daily_cost_usd: null, monthly_cost_usd: null } }),
  C.budgetSummary({ budget: { daily_tokens: null, monthly_tokens: 5000, daily_cost_usd: "1.5", monthly_cost_usd: "20" } }),
];
out.tokens = [C.splitKeyTokens("fast, cheap  gpt-4o"), C.splitKeyTokens(""), C.splitKeyTokens("  ,  ")];

// ---- role matrix ----
const KEY_ACTIONS = ["create", "rotate", "revoke", "rate_limit_write", "budget_write"];
for (const [name, roles] of Object.entries({ OWNER, MEMBER, VIEWER, WS_ADMIN: [{ scope_type: "workspace", role: "workspace_admin", scope_id: "w1" }], WS_VIEWER: [{ scope_type: "workspace", role: "workspace_viewer", scope_id: "w1" }] })) {
  C.state.roles = roles;
  out["roles_" + name] = KEY_ACTIONS.map((a) => (C.keyCan(a) ? "y" : "n")).join("");
}

await signedIn(OWNER);
C.state.status = "signed_out";
C.state.scopeLoaded = false;
windowMock.location.hash = "#/overview";
responses.length = 0; calls.length = 0;
responses.push({ status: 200, body: { member: { id: "m1", email: "owner@example.com", status: "active" }, roles: OWNER, organisation: { id: "o1", name: "Acme" } } });
responses.push({ status: 200, body: { items: [{ id: "w1", name: "Default" }, { id: "w2", name: "Second" }], next_cursor: null } });
const bootPromise = C.boot();
out.bootSettled = await settle(bootPromise);
out.bootWorkspaces = (C.state.workspaces || []).length;
out.bootCalls = calls.map((c) => c.method + " " + c.url);
windowMock.location.hash = "#/keys";

// ---- list: ready, forbidden, error, empty ----
await signedIn(OWNER);
windowMock.location.hash = "#/keys?bogus=1&limit=999&offset=-5";
const KEY1 = { key_id: "k1_abcdef", project_id: "p1", name: "ci-runner", created_at: "2026-12-22T10:00:00Z", revoked_at: null, lineage_id: "lin-1", allowed_models: ["fast", "cheap"], allowed_providers: null, expires_at: null, last_used_at: null, organisation_id: "o1", workspace_id: "w1", owner_member_id: "m1", rate_limit: null, budget: null, budget_usage: null };
responses.push({ status: 200, body: { items: [KEY1], count: 1, limit: 200, offset: 0 } });
C.render({ focus: false });
await flush();
const listView = elements["route-view"];
out.list = {
  hash: windowMock.location.hash,
  calls: calls.map((c) => c.method + " " + c.url),
  state: listView.getAttribute("data-route-id"),
  status: String(findByClass(listView, "keys-view")[0] && findByClass(listView, "keys-view")[0].getAttribute("data-state")),
  text: textOf(listView),
  links: findByClass(listView, "key-name-link").map((a) => a.getAttribute("href")),
  chips: findByClass(listView, "status-chip").map((c) => c.textContent),
  hasSecret: textOf(listView).indexOf("sr_live_") !== -1,
  title: documentMock.title,
  pageTitle: elements["page-title"].textContent,
  announcer: elements["route-announcer"].textContent,
};

await signedIn(OWNER);
windowMock.location.hash = "#/keys";
responses.push({ status: 403, body: { detail: { error: { type: "forbidden", message: "Not allowed." } } } });
C.render({ focus: false });
await flush();
out.listForbidden = { state: findByClass(elements["route-view"], "keys-view")[0].getAttribute("data-state"), alert: findByClass(elements["route-view"], "state-forbidden").length, text: textOf(elements["route-view"]) };

await signedIn(OWNER);
windowMock.location.hash = "#/keys";
responses.push({ status: 500, body: { detail: { error: { type: "internal", message: "boom" } } }, requestId: "req-42" });
C.render({ focus: false });
await flush();
out.listError = { state: findByClass(elements["route-view"], "keys-view")[0].getAttribute("data-state"), text: textOf(elements["route-view"]), errorNode: findByClass(elements["route-view"], "state-error").length, buttons: findByClass(elements["route-view"], "button").length };

// ---- create dialog + one-time reveal ----
await signedIn(OWNER);
C.state.workspaces = [{ id: "w1", name: "Default" }, { id: "w2", name: "Second" }];
windowMock.location.hash = "#/keys";
responses.push({ status: 200, body: { items: [], count: 0, limit: 50, offset: 0 } });
C.render({ focus: false });
await flush();
const createBtn = findById(elements["route-view"], "keys-create");
out.createBtn = { exists: Boolean(createBtn), disabled: createBtn ? createBtn.disabled : null, owner: C.keyCan("create") };
createBtn.click();
const createDialog = elements["keys-create-dialog"];
global.openDialogScope = createDialog;
out.createDialog = {
  hidden: createDialog.hidden,
  labelledby: createDialog.getAttribute("aria-labelledby"),
  labelExists: Boolean(findById(createDialog, "keys-create-title")),
  focusOnName: documentMock.activeElement === findById(createDialog, "key-name"),
};
const createForm = findById(createDialog, "keys-create-form");
findById(createDialog, "key-name").value = "";
createForm.dispatchEvent({ type: "submit", preventDefault() {} });
out.createInvalid = { error: findById(createDialog, "keys-create-error").textContent, posted: calls.filter((c) => c.method === "POST").length };
await flush();
findById(createDialog, "key-name").value = "ci-runner";
findById(createDialog, "key-models").value = "fast, cheap";
findById(createDialog, "key-providers").value = "OpenAI";
findById(createDialog, "key-workspace").value = "w2";
responses.push({ status: 201, body: { id: "k1_abcdef", project_id: "w2", name: "ci-runner", created_at: "2026-12-22T10:00:00Z", api_key: FAKE_SECRET } });
responses.push({ status: 200, body: { items: [], count: 0, limit: 50, offset: 0 } });
findById(createDialog, "keys-create-form").dispatchEvent({ type: "submit", preventDefault() {} });
await flush();
const revealDialog = elements["key-reveal-dialog"];
const secretEl = findById(revealDialog, "reveal-secret");
const doneBtn = findById(revealDialog, "reveal-done");
const postCall = calls.filter((c) => c.method === "POST")[0];
const listGets = calls.filter((c) => c.method === "GET" && /^\/admin\/api-keys\?/.test(c.url));
out.create = {
  dialogHidden: createDialog.hidden,
  revealHidden: revealDialog.hidden,
  revealRole: revealDialog.getAttribute("role"),
  revealLabelledby: revealDialog.getAttribute("aria-labelledby"),
  revealDescribed: revealDialog.getAttribute("aria-describedby"),
  secretShape: Boolean(secretEl && SECRET_SHAPE.test(secretEl.textContent)),
  doneDisabledBefore: doneBtn.disabled,
  postUrl: postCall ? postCall.url : null,
  postCsrf: postCall ? postCall.csrf : null,
  listGets: listGets.map((c) => ({ linked: c.linked })),
  listRefetchedAfterForm: listGets.filter((c) => c.linked).length,
  listRefetchOrder: calls.filter((c) => c.method !== "GET" || /^\/admin\/api-keys\?/.test(c.url)).map((c) => (c.method === "GET" ? "list" : c.url === "/admin/api-keys" ? "create" : c.method)),
};
const stored = findById(revealDialog, "reveal-stored");
stored.checked = true;
stored.dispatchEvent({ type: "change" });
out.doneEnabledAfterCheck = !doneBtn.disabled;
doneBtn.click();
await flush();
const allText = textOf(elements["route-view"]) + textOf(revealDialog) + documentMock.title + JSON.stringify(C.state);
out.afterDone = {
  revealHidden: revealDialog.hidden,
  secretCleared: (secretEl.textContent || "") === "",
  secretAnywhere: allText.indexOf("sr_live_") !== -1,
  notice: C.state.keysNotice,
  listState: findByClass(elements["route-view"], "keys-view")[0].getAttribute("data-state"),
};
out.escapeHookPresent = jsSource.indexOf('event.key === "Escape"') !== -1 && jsSource.indexOf('dialog.id === "key-reveal-dialog"') !== -1;
out.onCloseHookPresent = jsSource.indexOf("dialog._onClose") !== -1 && jsSource.indexOf('var el = document.getElementById("reveal-secret");') !== -1;

// ---- member: create restricted to their workspace ----
await signedIn(MEMBER);
C.state.workspaces = [{ id: "w1", name: "Default" }];
windowMock.location.hash = "#/keys";
responses.push({ status: 200, body: { items: [], count: 0, limit: 50, offset: 0 } });
C.render({ focus: false });
await flush();
findById(elements["route-view"], "keys-create").click();
const memberDialog = elements["keys-create-dialog"];
out.memberCreate = {
  workspaceSelect: Boolean(findById(memberDialog, "key-workspace")),
  fixedText: findById(memberDialog, "key-workspace-fixed") ? findById(memberDialog, "key-workspace-fixed").textContent : null,
};

// ---- detail: ready, rate limit save/remove, budget, revoke, 404, forbidden, error, revoked ----
await signedIn(OWNER);
windowMock.location.hash = "#/keys/k1_abcdef";
responses.push({ status: 200, body: KEY1 });
C.render({ focus: false });
await flush();
const detView = elements["route-view"];
const detSection = findByClass(detView, "key-detail")[0];
out.detail = {
  state: detSection.getAttribute("data-state"),
  keyId: detSection.getAttribute("data-key-id"),
  text: textOf(detView),
  meta: (() => { const pairs = []; findByClass(detView, "key-meta").forEach((dl) => { for (let k = 0; k + 1 < dl.children.length; k += 2) pairs.push([dl.children[k].textContent, dl.children[k + 1].textContent]); }); return pairs; })(),
  rotateDisabled: findById(detView, "key-rotate").disabled,
  revokeDisabled: findById(detView, "key-revoke").disabled,
  title: documentMock.title,
  calls: calls.map((c) => c.method + " " + c.url),
  hasSecret: textOf(detView).indexOf("sr_live_") !== -1,
};
findById(detView, "rate-requests").value = "60";
findById(detView, "rate-burst").value = "10";
responses.push({ status: 200, body: { key_id: "k1_abcdef", requests_per_minute: 60, burst_capacity: 10 } });
responses.push({ status: 200, body: Object.assign({}, KEY1, { rate_limit: { requests_per_minute: 60, burst_capacity: 10 } }) });
findById(detView, "rate-form").dispatchEvent({ type: "submit", preventDefault() {} });
await flush();
const putCall = calls.filter((c) => c.method === "PUT")[0];
out.rateSave = { call: putCall ? putCall.method + " " + putCall.url : null, csrf: putCall ? putCall.csrf : null, current: findById(elements["route-view"], "rate-current").textContent, notice: C.state.keysNotice };
findById(elements["route-view"], "rate-requests").value = "0";
findById(elements["route-view"], "rate-burst").value = "10";
const putsBefore = calls.filter((c) => c.method === "PUT").length;
findById(elements["route-view"], "rate-form").dispatchEvent({ type: "submit", preventDefault() {} });
out.rateInvalid = { error: findById(elements["route-view"], "rate-error").textContent, extraCalls: calls.filter((c) => c.method === "PUT").length - putsBefore };
global.openDialogScope = elements["keys-confirm-dialog"];
findById(elements["route-view"], "rate-remove").click();
const confirmDialog = elements["keys-confirm-dialog"];
out.confirmDialog = { visible: !confirmDialog.hidden, labelledby: confirmDialog.getAttribute("aria-labelledby"), text: textOf(confirmDialog) };
responses.push({ status: 200, body: { key_id: "k1_abcdef", status: "rate_limit_removed" } });
responses.push({ status: 200, body: KEY1 });
findById(confirmDialog, "keys-confirm-yes").click();
await flush();
out.rateRemove = { call: calls.filter((c) => c.method === "DELETE").map((c) => c.method + " " + c.url), current: findById(elements["route-view"], "rate-current").textContent };
const bView = elements["route-view"];
out.budgetInitial = { saveDisabled: findById(bView, "budget-save").disabled, removeDisabled: findById(bView, "budget-remove").disabled, current: findById(bView, "budget-current").textContent };
findById(bView, "budget-daily-tokens").value = "0";
findById(bView, "budget-daily-tokens").dispatchEvent({ type: "input" });
out.budgetInvalidInputSaveEnabled = !findById(bView, "budget-save").disabled;
findById(bView, "budget-form").dispatchEvent({ type: "submit", preventDefault() {} });
out.budgetInvalid = findById(bView, "budget-error").textContent;
await flush();
findById(bView, "budget-daily-tokens").value = "100000";
findById(bView, "budget-monthly-cost").value = "12.50";
responses.push({ status: 200, body: { key_id: "k1_abcdef", budget: { daily_tokens: 100000, monthly_cost_usd: "12.50" } } });
responses.push({ status: 200, body: Object.assign({}, KEY1, { budget: { daily_tokens: 100000, monthly_tokens: null, daily_cost_usd: null, monthly_cost_usd: "12.50" }, budget_usage: { day: { tokens: 0, cost_usd: "0" }, month: { tokens: 12, cost_usd: "0.25" } } }) });
findById(bView, "budget-form").dispatchEvent({ type: "submit", preventDefault() {} });
out.budgetValid = { csrf: (calls.filter((c) => c.method === "PUT")[1] || {}).csrf };
await flush();
out.budgetRendered = { current: findById(elements["route-view"], "budget-current").textContent, text: textOf(elements["route-view"]), putCalls: calls.filter((c) => c.method === "PUT").map((c) => c.method + " " + c.url) };
global.openDialogScope = elements["keys-confirm-dialog"];
findById(elements["route-view"], "budget-remove").click();
responses.push({ status: 200, body: { key_id: "k1_abcdef", status: "budget_removed" } });
responses.push({ status: 200, body: KEY1 });
findById(elements["keys-confirm-dialog"], "keys-confirm-yes").click();
await flush();
out.budgetRemove = { deletes: calls.filter((c) => c.method === "DELETE").map((c) => c.method + " " + c.url), current: findById(elements["route-view"], "budget-current").textContent };

global.openDialogScope = elements["key-revoke-dialog"];
findById(elements["route-view"], "key-revoke").click();
const revokeDialog = elements["key-revoke-dialog"];
const revokeInput = findById(revokeDialog, "key-revoke-confirm");
const revokeBtn = findById(revokeDialog, "revoke-confirm");
out.revokeInitial = { visible: !revokeDialog.hidden, labelledby: revokeDialog.getAttribute("aria-labelledby"), disabled: revokeBtn.disabled, prompt: textOf(revokeDialog) };
revokeInput.value = "ci-runne";
revokeInput.dispatchEvent({ type: "input" });
out.revokeWrong = { disabled: revokeBtn.disabled, posts: calls.filter((c) => c.method === "POST").length };
revokeInput.value = " ci-runner ";
revokeInput.dispatchEvent({ type: "input" });
out.revokeRight = { disabled: revokeBtn.disabled };
responses.push({ status: 200, body: { id: "k1_abcdef", status: "revoked" } });
responses.push({ status: 200, body: Object.assign({}, KEY1, { revoked_at: "2026-12-22T12:30:00Z" }) });
revokeBtn.click();
await flush();
const revokedView = elements["route-view"];
out.revoked = {
  dialogHidden: revokeDialog.hidden,
  state: findByClass(revokedView, "key-detail")[0].getAttribute("data-state"),
  chip: findByClass(revokedView, "status-chip").map((c) => c.textContent),
  rotateDisabled: findById(revokedView, "key-rotate").disabled,
  revokeDisabled: findById(revokedView, "key-revoke").disabled,
  rateSaveDisabled: findById(revokedView, "rate-save").disabled,
  budgetSaveDisabled: findById(revokedView, "budget-save").disabled,
  reasons: ["key-rotate-reason", "key-revoke-reason", "rate-reason", "budget-reason"].map((id) => (findById(revokedView, id) ? findById(revokedView, id).textContent : null)),
  call: calls.filter((c) => c.method === "POST").map((c) => c.method + " " + c.url),
  notice: C.state.keysNotice,
  text: textOf(revokedView),
};

// rotate dialog
await signedIn(OWNER);
windowMock.location.hash = "#/keys/k1_abcdef";
responses.push({ status: 200, body: KEY1 });
C.render({ focus: false });
await flush();
global.openDialogScope = elements["key-rotate-dialog"];
findById(elements["route-view"], "key-rotate").click();
const rotateDialog = elements["key-rotate-dialog"];
out.rotateDialog = { visible: !rotateDialog.hidden, labelledby: rotateDialog.getAttribute("aria-labelledby"), text: textOf(rotateDialog), confirmClass: findById(rotateDialog, "rotate-confirm").className };
responses.push({ status: 201, body: { id: "k3_new", project_id: "p1", name: "ci-runner", created_at: "2026-12-22T12:00:00Z", api_key: FAKE_SECRET } });
responses.push({ status: 200, body: KEY1 });
findById(rotateDialog, "rotate-form").dispatchEvent({ type: "submit", preventDefault() {} });
await flush();
out.rotate = {
  call: calls.filter((c) => c.method === "POST").map((c) => c.method + " " + c.url),
  revealHidden: elements["key-reveal-dialog"].hidden,
  secretShape: SECRET_SHAPE.test(findById(elements["key-reveal-dialog"], "reveal-secret").textContent || ""),
  doneDisabled: findById(elements["key-reveal-dialog"], "reveal-done").disabled,
};

// 404, viewer, error, secret-shaped id, expired session
await signedIn(OWNER);
windowMock.location.hash = "#/keys/missing_key";
responses.push({ status: 404, body: { detail: { error: { type: "key_not_found", message: "API key not found." } } } });
C.render({ focus: false });
await flush();
out.detail404 = { state: findByClass(elements["route-view"], "key-detail")[0].getAttribute("data-state"), text: textOf(elements["route-view"]), back: Boolean(findById(elements["route-view"], "keys-back")) };

await signedIn(VIEWER);
windowMock.location.hash = "#/keys/k1_abcdef";
responses.push({ status: 200, body: KEY1 });
C.render({ focus: false });
await flush();
const viewerView = elements["route-view"];
out.viewer = {
  state: findByClass(viewerView, "key-detail")[0].getAttribute("data-state"),
  rotateDisabled: findById(viewerView, "key-rotate").disabled,
  revokeDisabled: findById(viewerView, "key-revoke").disabled,
  rateSaveDisabled: findById(viewerView, "rate-save").disabled,
  rateRemoveDisabled: findById(viewerView, "rate-remove").disabled,
  budgetSaveDisabled: findById(viewerView, "budget-save").disabled,
  rateReason: findById(viewerView, "rate-reason") ? findById(viewerView, "rate-reason").textContent : null,
  budgetReason: findById(viewerView, "budget-reason") ? findById(viewerView, "budget-reason").textContent : null,
};
await flush();
windowMock.location.hash = "#/keys";
responses.push({ status: 200, body: { items: [], count: 0, limit: 50, offset: 0 } });
C.render({ focus: false });
await flush();
out.viewerList = { createDisabled: findById(elements["route-view"], "keys-create").disabled, reason: findById(elements["route-view"], "keys-create-reason") ? findById(elements["route-view"], "keys-create-reason").textContent : null };

await signedIn(OWNER);
windowMock.location.hash = "#/keys/k1_abcdef";
responses.push({ status: 502, body: null, requestId: "req-9" });
C.render({ focus: false });
await flush();
out.detailError = { state: findByClass(elements["route-view"], "key-detail")[0].getAttribute("data-state"), text: textOf(elements["route-view"]) };

await signedIn(OWNER);
windowMock.location.hash = "#/keys/" + FAKE_SECRET;
C.render({ focus: false });
await flush();
out.secretIdRoute = { routeId: elements["route-view"].getAttribute("data-route-id"), calls: calls.length, title: documentMock.title };

await signedIn(OWNER);
windowMock.location.hash = "#/keys";
responses.push({ status: 401, body: { detail: { error: { type: "unauthenticated" } } } });
C.render({ focus: false });
await flush();
out.expired = { status: C.state.status, hash: windowMock.location.hash };
windowMock.location.hash = "#/overview";

out.allCalls = calls.map((c) => c.method + " " + c.url);
out.forbiddenMethods = calls.filter((c) => !["GET", "POST", "PUT", "DELETE"].includes(c.method) || /reconcile-lineage/.test(c.url)).length;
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


def test_keys_contract_metadata_and_helpers(result: dict) -> None:
    c = result["contract"]
    assert c["nameMax"] == 128
    assert c["projectIdFrom"] == "workspace"
    assert c["rateLimitMin"] == 1 and c["rateLimitMax"] == 1_000_000
    assert c["budgetFields"] == ["daily_tokens", "monthly_tokens", "daily_cost_usd", "monthly_cost_usd"]
    assert c["pageSizeDefault"] == 50 and c["pageSizeMax"] == 200
    assert c["keyIdPattern"] == "^[A-Za-z0-9_-]{1,64}$"
    assert set(c["mutatingRoles"]) == {"create", "rotate", "revoke", "rate_limit_write", "budget_write"}

def test_keys_paths_are_the_accepted_s2_tenant_routes_only(result: dict) -> None:
    assert result["pathList"] == "/admin/api-keys"
    assert result["pathDetail"] == "/admin/api-keys/abc_1"
    assert result["pathRotate"] == "/admin/api-keys/abc_1/rotate"
    assert result["pathRate"] == "/admin/api-keys/abc_1/rate-limit"
    assert result["pathBudget"] == "/admin/api-keys/abc_1/budget"
    assert result["pathEvil"] == "/admin/api-keys/a%2F..%2Fb/revoke"
    for call in result["allCalls"]:
        url = call.split(" ", 1)[1]
        assert url.startswith("/admin/"), url
        assert "/v1" not in url and "/app" not in url and "reconcile-lineage" not in url
        assert "http" not in url
    assert result["forbiddenMethods"] == 0

def test_keys_query_hash_and_id_pattern(result: dict) -> None:
    assert result["qHigh"] == {"limit": "200"}
    assert result["qLow"] == {}
    assert result["qBad"] == {}
    assert result["qOk"] == {"limit": "20", "offset": "40"}
    assert result["listDefault"] == "limit=50&offset=0"
    assert result["listGiven"] == "limit=200&offset=40"
    assert result["hashDefault"] == "#/keys"
    assert result["hashPaged"] == "#/keys?limit=20&offset=40"
    assert result["hashClamped"] == "#/keys?limit=200"
    assert result["detailHash"] == "#/keys/abc_1"
    parsed = result["parseId"]
    assert parsed[0] == "abc_1" and parsed[1] == "a"
    assert parsed[2] == "a" * 64 and parsed[3] is None and parsed[4] is None
    assert parsed[5] == "A" * 64
    assert parsed[6] is None and parsed[7] is None and parsed[8] is None

def test_one_time_secret_reads_only_the_api_key_field(result: dict) -> None:
    s = result["secretFrom"]
    assert s["ok"] is True
    assert s["none"] is None and s["empty"] is None and s["nullBody"] is None and s["number"] is None

def test_display_helpers_never_show_fake_zero_or_prefix(result: dict) -> None:
    assert result["statusChip"] == ["Active", "Revoked", "Expired", "Active"]
    assert result["allowlist"] == ["Unrestricted", "0 models", "2 models", "1 provider"]
    assert result["rateSummary"] == ["Not set", "60/min, burst 10"]
    assert result["budgetSummary"] == ["Not set", "daily 1000 tokens", "monthly 5000 tokens / daily $1.5 / monthly $20"]
    assert result["tokens"] == [["fast", "cheap", "gpt-4o"], [], []]

def test_role_matrix_gating(result: dict) -> None:
    assert result["roles_OWNER"] == "yyyyy"
    assert result["roles_MEMBER"] == "yyynn"
    assert result["roles_VIEWER"] == "nnnnn"
    assert result["roles_WS_ADMIN"] == "yyyyy"
    assert result["roles_WS_VIEWER"] == "nnnnn"
    assert result["bootWorkspaces"] == 2

def test_keys_list_ready_forbidden_and_error_states(result: dict) -> None:
    lst = result["list"]
    assert lst["hash"] == "#/keys?limit=200"
    assert lst["state"] == "keys" and lst["status"] == "ready"
    assert lst["calls"][0] == "GET /admin/api-keys?limit=200&offset=0"
    assert lst["links"] == ["#/keys/k1_abcdef"]
    assert lst["chips"] == ["Active"]
    assert "ci-runner" in lst["text"] and "k1_abcdef" in lst["text"]
    assert "Not used yet" in lst["text"] and "Never" in lst["text"] and "Not set" in lst["text"]
    assert "2 models / Unrestricted" in lst["text"]
    assert "Showing 1 of 1 keys" in lst["text"]
    assert lst["hasSecret"] is False
    assert lst["title"] == "Keys \u2014 SabiRoute Customer Console" and lst["pageTitle"] == "Keys"
    assert lst["announcer"].startswith("Keys")
    forbidden = result["listForbidden"]
    assert forbidden["state"] == "forbidden" and forbidden["alert"] >= 1
    assert "You do not have permission to view keys." in forbidden["text"]
    err = result["listError"]
    assert err["state"] == "error" and err["errorNode"] >= 1
    assert "Something went wrong. Retry." in err["text"] and "Request ID: req-42" in err["text"]
    assert "Retry" in err["text"]

def test_create_flow_and_one_time_reveal(result: dict) -> None:
    assert result["createBtn"] == {"exists": True, "disabled": False, "owner": True}
    cd = result["createDialog"]
    assert cd["hidden"] is False and cd["labelledby"] == "keys-create-title" and cd["labelExists"] is True
    assert result["createInvalid"] == {"error": "Enter a key name of 1 to 128 characters.", "posted": 0}
    cr = result["create"]
    assert cr["dialogHidden"] is True and cr["revealHidden"] is False
    assert cr["revealRole"] == "dialog"
    assert cr["revealLabelledby"] == "reveal-title" and cr["revealDescribed"] == "reveal-desc"
    assert cr["secretShape"] is True
    assert cr["doneDisabledBefore"] is True
    assert cr["postUrl"] == "/admin/api-keys" and cr["postCsrf"] is True
    assert cr["listGets"] == [{"linked": False}, {"linked": False}]
    assert cr["listRefetchedAfterForm"] == 0
    assert cr["listRefetchOrder"] == ["list", "create", "list"]
    assert result["doneEnabledAfterCheck"] is True
    ad = result["afterDone"]
    assert ad["revealHidden"] is True and ad["secretCleared"] is True and ad["secretAnywhere"] is False
    assert ad["notice"] == "The key secret was shown once and is no longer available."
    assert ad["listState"] == "empty"
    assert result["escapeHookPresent"] is True
    assert result["onCloseHookPresent"] is True

def test_member_create_uses_only_their_workspace(result: dict) -> None:
    assert result["memberCreate"] == {"workspaceSelect": False, "fixedText": "Workspace: Default"}

def test_detail_rate_limit_budget_and_revoke(result: dict) -> None:
    d = result["detail"]
    assert d["state"] == "ready" and d["keyId"] == "k1_abcdef"
    assert ["Key ID", "k1_abcdef"] in d["meta"] and ["Status", "Active"] in d["meta"]
    assert ["Last used", "Not used yet"] in d["meta"] and ["Expires", "Never"] in d["meta"]
    assert ["Models", "2 models"] in d["meta"] and ["Providers", "Unrestricted"] in d["meta"]
    assert "key_hash" not in d["text"] and "last4" not in d["text"] and d["hasSecret"] is False
    assert d["rotateDisabled"] is False and d["revokeDisabled"] is False
    assert d["title"] == "Key detail \u2014 SabiRoute Customer Console"
    assert d["calls"] == ["GET /admin/api-keys/k1_abcdef"]
    rs = result["rateSave"]
    assert rs["call"] == "PUT /admin/api-keys/k1_abcdef/rate-limit" and rs["csrf"] is True
    assert rs["current"] == "60 requests per minute, burst 10" and rs["notice"] == "Rate limit updated"
    assert result["rateInvalid"]["extraCalls"] == 0
    assert "between 1 and 1000000" in result["rateInvalid"]["error"]
    cf = result["confirmDialog"]
    assert cf["visible"] is True and cf["labelledby"] == "keys-confirm-title" and "Remove rate limit?" in cf["text"]
    rr = result["rateRemove"]
    assert rr["call"] == ["DELETE /admin/api-keys/k1_abcdef/rate-limit"] and rr["current"] == "Not set"
    assert result["budgetInitial"] == {"saveDisabled": True, "removeDisabled": True, "current": "Not set"}
    assert result["budgetInvalidInputSaveEnabled"] is True
    assert "whole numbers of at least 1" in result["budgetInvalid"]
    assert result["budgetValid"]["csrf"] is True
    br = result["budgetRendered"]
    assert br["current"] == "daily 100000 tokens / monthly $12.50"
    assert "Usage day" in br["text"] and "12 tokens / $0.25" in br["text"]
    assert br["putCalls"] == [
        "PUT /admin/api-keys/k1_abcdef/rate-limit",
        "PUT /admin/api-keys/k1_abcdef/budget",
    ]
    brm = result["budgetRemove"]
    assert brm["deletes"] == ["DELETE /admin/api-keys/k1_abcdef/rate-limit", "DELETE /admin/api-keys/k1_abcdef/budget"]
    assert brm["current"] == "Not set"
    ri = result["revokeInitial"]
    assert ri["visible"] is True and ri["labelledby"] == "key-revoke-title" and ri["disabled"] is True
    assert 'Type the key name "ci-runner" to confirm' in ri["prompt"]
    assert result["revokeWrong"] == {"disabled": True, "posts": 0}
    assert result["revokeRight"]["disabled"] is False
    rv = result["revoked"]
    assert rv["dialogHidden"] is True and rv["state"] == "ready"
    assert "Status | Revoked | " in rv["text"]
    assert rv["rotateDisabled"] is True and rv["revokeDisabled"] is True
    assert rv["rateSaveDisabled"] is True and rv["budgetSaveDisabled"] is True
    assert rv["reasons"] == ["Key is already revoked"] * 4
    assert rv["call"] == ["POST /admin/api-keys/k1_abcdef/revoke"]
    assert "revoked" in rv["notice"]

def test_rotate_returns_to_one_time_reveal(result: dict) -> None:
    rd = result["rotateDialog"]
    assert rd["visible"] is True and rd["labelledby"] == "key-rotate-title" and "button-danger" in rd["confirmClass"]
    assert "current secret is revoked immediately" in rd["text"]
    r = result["rotate"]
    assert r["call"] == ["POST /admin/api-keys/k1_abcdef/rotate"]
    assert r["revealHidden"] is False and r["secretShape"] is True and r["doneDisabled"] is True

def test_not_found_forbidden_error_and_expired_states(result: dict) -> None:
    nf = result["detail404"]
    assert nf["state"] == "not-found" and "Key not found." in nf["text"] and nf["back"] is True
    v = result["viewer"]
    assert v["state"] == "ready"
    assert v["rotateDisabled"] is True and v["revokeDisabled"] is True
    assert v["rateSaveDisabled"] is True and v["rateRemoveDisabled"] is True and v["budgetSaveDisabled"] is True
    assert v["rateReason"] == "Requires Org Owner, Org Admin or Workspace Admin"
    assert v["budgetReason"] == "Requires Org Owner, Org Admin or Workspace Admin"
    vl = result["viewerList"]
    assert vl["createDisabled"] is True
    assert vl["reason"] == "Requires Org Owner, Org Admin, Workspace Admin or Workspace Member"
    de = result["detailError"]
    assert de["state"] == "error" and "Something went wrong. Retry." in de["text"] and "Request ID: req-9" in de["text"]
    sid = result["secretIdRoute"]
    assert sid["routeId"] == "not-found" and sid["calls"] == 0
    assert sid["title"].startswith("Page not found")
    assert result["expired"]["status"] == "signed_out"
    assert result["expired"]["hash"].startswith("#/sign-in")

def test_keys_contract_no_secret_or_operator_route_in_source() -> None:
    js = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    assert js.count("api_key") == 1
    assert "var value = body.api_key;" in js
    for marker in ("key_hash", "last4", "reconcile-lineage", "/admin/usage", "PATCH", "sr_live_", "Authorization", "/v1/", "innerHTML", "localStorage", "sessionStorage", "document.cookie", "console.log"):
        assert marker not in js, marker
    assert "innerHTML" not in html
    assert "sr_live_" not in html and "api_key" not in html
