(function () {
"use strict";

var DEFAULT_REGISTRY = {
version: 1,
base: "/portal/",
default: "overview",
queryKeys: ["from", "to", "tz", "model", "provider", "key", "member", "status", "group", "metric", "rollup", "bucket", "subgroup", "limit", "workspace", "trace", "tab"],
activityTabs: ["overview", "trends", "explore"],
activityContract: null,
routes: []
};

var ACTIVITY_CONTRACT_DEFAULT = {
metrics: ["spend", "requests", "tokens"],
buckets: ["hour", "day", "week"],
groups: [],
subgroups: [],
rollups: [],
defaultMetric: "requests",
defaultBucket: "day",
exportRoles: ["org_owner", "org_admin", "org_viewer"],
limitDefault: 50,
limitMax: 200,
maxRangeDays: 366,
defaultRangeHours: 24,
tracePattern: "^[A-Za-z0-9_.:-]{1,128}$"
};

var ACTIVITY_PATHS = {
overview: "/admin/activity/overview",
trends: "/admin/activity/trends",
explore: "/admin/activity/explore",
export: "/admin/activity/export"
};

var RFC3339_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:\d{2})$/;
var FILTER_TOKEN_RE = /^[A-Za-z0-9_.:\-]{1,64}$/;
var TZ_RE = /^[A-Za-z0-9_+\-]{1,32}(\/[A-Za-z0-9_+\-]{1,32}){0,2}$/;
var WORKSPACE_RE = /^[A-Za-z0-9_\-]{1,64}$/;
var TRACE_RE_DEFAULT = /^[A-Za-z0-9_.:\-]{1,128}$/;
var TRACE_REF_KEYS = ["trace_ref", "row_ref", "request_id", "trace", "id"];
var TRACE_HIDDEN_RE = /prompt|completion|content|messages?|secret|token|authorization/i;

var SOURCE_LABELS = {
provider_reported: "provider-reported",
"provider-reported": "provider-reported",
estimated: "estimated",
local: "local",
unknown: "unknown",
estimated_config: "estimated_config",
actual_config_price: "actual_config_price"
};

var AUTH_HEADER = "X-Sabi-Tenant-Request";
var REQUEST_ID_HEADER = "X-SabiRoute-Request-Id";

function readRegistry() {
var node = document.getElementById("compass-route-registry");
if (!node) return DEFAULT_REGISTRY;
try {
return JSON.parse(node.textContent || "{}");
} catch (err) {
return DEFAULT_REGISTRY;
}
}

var registry = readRegistry();
var routeById = {};
var routeByPath = {};
var routeList = Array.isArray(registry.routes) ? registry.routes : [];

routeList.forEach(function (route) {
routeById[route.id] = route;
if (route.hash && route.hash.indexOf("{") === -1) {
routeByPath[route.hash.replace(/^#/, "")] = route;
}
});

var state = {
status: "booting",
me: null,
roles: [],
organisation: null,
mfa: null,
scope: null,
scopes: [],
scopeLoaded: false,
sessions: null,
sessionsStatus: "idle",
sessionsMessage: null,
invitation: null,
invitationStatus: "idle",
invitationMessage: null,
invitationToken: "",
returnRoute: null,
notice: null,
requestId: null,
activityStatus: "idle",
activityKind: null,
activityTab: "overview",
activityKey: null,
activityData: null,
activityMessage: null,
activityRequestId: null,
activityClamped: false,
activitySeq: 0,
focusControlId: null,
focusTraceRef: null,
workspaces: [],
keysListStatus: "idle",
keysListKey: null,
keysList: null,
keysListMessage: null,
keysListRequestId: null,
keysListSeq: 0,
keysDetailStatus: "idle",
keysDetailKey: null,
keysDetail: null,
keysDetailMessage: null,
keysDetailRequestId: null,
keysDetailSeq: 0,
keysNotice: null,
budgetsStatus: "idle",
budgetsKey: null,
budgetsWorkspace: null,
budgetsParams: null,
budgetsData: null,
budgetsMessage: null,
budgetsRequestId: null,
budgetsNotice: null,
budgetsAnnounce: null,
budgetsKeepAnnounce: false,
budgetsFocusId: null,
budgetsSeq: 0
};

function allowedQueryKeys() {
return Array.isArray(registry.queryKeys) ? registry.queryKeys : [];
}

function allowedTabs() {
return Array.isArray(registry.activityTabs) ? registry.activityTabs : ["overview", "trends", "explore"];
}

function activityContract() {
var c = registry && registry.activityContract && typeof registry.activityContract === "object" ? registry.activityContract : null;
var out = {};
Object.keys(ACTIVITY_CONTRACT_DEFAULT).forEach(function (key) {
var value = c && c[key] !== undefined && c[key] !== null ? c[key] : ACTIVITY_CONTRACT_DEFAULT[key];
out[key] = value;
});
return out;
}

function isRfc3339(value) {
if (typeof value !== "string" || !RFC3339_RE.test(value)) return false;
return !isNaN(Date.parse(value));
}

function normalizeActivityFilters(rawQuery) {
var contract = activityContract();
var allowed = allowedQueryKeys();
var source = new URLSearchParams(rawQuery || "");
var picked = new URLSearchParams();
var clamped = false;
function take(key) {
if (allowed.indexOf(key) === -1) return null;
if (!source.has(key)) return null;
var value = String(source.get(key) || "").trim();
return value || null;
}
["from", "to"].forEach(function (key) {
var value = take(key);
if (value && isRfc3339(value)) picked.set(key, value);
});
if (picked.has("from") && picked.has("to")) {
var fromMs = Date.parse(picked.get("from"));
var toMs = Date.parse(picked.get("to"));
var maxMs = Number(contract.maxRangeDays || 366) * 86400000;
if (fromMs > toMs || (toMs - fromMs) > maxMs) {
picked.delete("from");
picked.delete("to");
clamped = true;
}
}
var tz = take("tz");
if (tz && TZ_RE.test(tz)) picked.set("tz", tz);
["model", "provider", "key", "member", "status"].forEach(function (key) {
var value = take(key);
if (value && FILTER_TOKEN_RE.test(value)) picked.set(key, value);
});
var metric = take("metric");
if (metric && (contract.metrics || []).indexOf(metric) !== -1) picked.set("metric", metric);
var bucket = take("bucket");
if (bucket && (contract.buckets || []).indexOf(bucket) !== -1) picked.set("bucket", bucket);
[["group", contract.groups], ["subgroup", contract.subgroups], ["rollup", contract.rollups]].forEach(function (pair) {
var value = take(pair[0]);
if (value && (pair[1] || []).indexOf(value) !== -1) picked.set(pair[0], value);
});
var limit = take("limit");
if (limit !== null && /^\d{1,4}$/.test(limit)) {
var n = parseInt(limit, 10);
var max = Number(contract.limitMax || 200);
if (n < 1) n = 1;
if (n > max) n = max;
picked.set("limit", String(n));
}
var workspace = take("workspace");
if (workspace && WORKSPACE_RE.test(workspace)) picked.set("workspace", workspace);
var trace = take("trace");
if (trace) {
var re;
try { re = new RegExp(contract.tracePattern || TRACE_RE_DEFAULT.source); } catch (err) { re = TRACE_RE_DEFAULT; }
if (re.test(trace)) picked.set("trace", trace);
}
var ordered = new URLSearchParams();
allowed.forEach(function (key) {
if (key === "tab") return;
if (picked.has(key)) ordered.set(key, picked.get(key));
});
return { params: ordered, clamped: clamped };
}

function filterParams(rawQuery, routeId) {
if (routeId === "budgets") return budgetsQuery(new URLSearchParams(rawQuery || ""));
if (routeId === "keys") return keysQuery(new URLSearchParams(rawQuery || ""));
if (routeId === "key-detail") return new URLSearchParams();
var params = normalizeActivityFilters(rawQuery).params;
if (routeId === "activity") {
var source = new URLSearchParams(rawQuery || "");
var requested = source.get("tab") || "overview";
if (allowedTabs().indexOf(requested) === -1) requested = "overview";
params.set("tab", requested);
return params;
}
["from", "to", "tz", "workspace"].forEach(function (key) {
if (params.has(key) && allowedQueryKeys().indexOf(key) === -1) params.delete(key);
});
["model", "provider", "key", "member", "status"].forEach(function (key) { params.delete(key); });
["group", "metric", "rollup", "bucket", "subgroup", "limit", "trace"].forEach(function (key) { params.delete(key); });
return params;
}

function isoSeconds(ms) {
return new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
}

function defaultRange(nowMs) {
var contract = activityContract();
var hours = Number(contract.defaultRangeHours || 24);
var anchor = typeof nowMs === "number" ? nowMs : Date.now();
return { from: isoSeconds(anchor - hours * 3600000), to: isoSeconds(anchor) };
}

function browserTz() {
try {
if (typeof Intl !== "undefined" && Intl.DateTimeFormat) {
var tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
if (tz && TZ_RE.test(tz)) return tz;
}
} catch (err) { return "UTC"; }
return "UTC";
}

function cssWorkspaceScope() {
if (state.scope && state.scope.indexOf("workspace:") === 0) {
var id = state.scope.slice("workspace:".length);
if (WORKSPACE_RE.test(id)) return id;
}
return null;
}

function effectiveParams(params, clamped) {
var out = new URLSearchParams(params ? params.toString() : "");
if (!out.has("from") || !out.has("to")) {
var range = defaultRange();
out.set("from", range.from);
out.set("to", range.to);
}
if (!out.has("tz")) out.set("tz", browserTz());
if (!out.has("workspace")) {
var ws = cssWorkspaceScope();
if (ws) out.set("workspace", ws);
}
return { params: out, clamped: Boolean(clamped) };
}

function buildActivityQuery(params, tabName, nowMs) {
var p = params || new URLSearchParams();
var contract = activityContract();
var out = new URLSearchParams();
var from = p.get("from");
var to = p.get("to");
if (!from || !to) {
var range = defaultRange(nowMs);
from = range.from;
to = range.to;
}
out.set("from", from);
out.set("to", to);
out.set("tz", p.get("tz") || browserTz());
["model", "provider", "key", "member", "status", "workspace"].forEach(function (key) {
if (p.has(key) && p.get(key)) out.set(key, p.get(key));
});
if (tabName === "trends" || tabName === "explore") {
var metric = p.get("metric") || contract.defaultMetric || "requests";
if ((contract.metrics || []).indexOf(metric) === -1) metric = contract.defaultMetric || "requests";
out.set("metric", metric);
}
if (tabName === "trends") {
var bucket = p.get("bucket") || contract.defaultBucket || "day";
if ((contract.buckets || []).indexOf(bucket) === -1) bucket = contract.defaultBucket || "day";
out.set("bucket", bucket);
}
if (tabName === "explore") {
["group", "subgroup", "rollup"].forEach(function (key) {
if (p.has(key) && p.get(key)) out.set(key, p.get(key));
});
var limit = p.get("limit") || String(contract.limitDefault || 50);
out.set("limit", limit);
}
return out;
}

function activityPath(tabName, params, nowMs) {
var path = ACTIVITY_PATHS[tabName] || ACTIVITY_PATHS.overview;
return path + "?" + buildActivityQuery(params, tabName, nowMs).toString();
}

function exportPath(params, tabName, nowMs) {
var name = tabName === "trends" || tabName === "explore" ? tabName : "overview";
return ACTIVITY_PATHS.export + "?" + buildActivityQuery(params, name, nowMs).toString();
}

function activityHash(tabName, params) {
var allowed = allowedQueryKeys();
var out = new URLSearchParams();
allowed.forEach(function (key) {
if (key === "tab") return;
if (params && params.has(key)) {
var value = params.get(key);
if (value !== null && value !== "") out.set(key, value);
}
});
var tab = allowedTabs().indexOf(tabName) === -1 ? "overview" : tabName;
out.set("tab", tab);
return "#/activity?" + out.toString();
}

function overviewHash(params) {
var out = new URLSearchParams();
["from", "to", "tz", "workspace"].forEach(function (key) {
if (params && params.has(key) && params.get(key)) out.set(key, params.get(key));
});
var q = out.toString();
return "#/overview" + (q ? "?" + q : "");
}

function exportAllowedForRoles(roles) {
var allowed = activityContract().exportRoles || [];
return (roles || []).some(function (role) { return allowed.indexOf(String(role)) !== -1; });
}

function orgRoleSlugs() {
return (state.roles || []).filter(function (r) { return r && r.scope_type === "org"; }).map(function (r) { return String(r.role || ""); });
}

function exportAllowed() {
return state.status === "signed_in" && exportAllowedForRoles(orgRoleSlugs());
}

function hasOrgRole() {
return (state.roles || []).some(function (r) { return r && r.scope_type === "org"; });
}

function sourceLabel(value) {
if (value === null || value === undefined || value === "") return "Source not reported";
var key = String(value).toLowerCase();
if (Object.prototype.hasOwnProperty.call(SOURCE_LABELS, key)) return SOURCE_LABELS[key];
return "Source not reported";
}

function formatMetricValue(value) {
if (value === null || value === undefined || value === "") return "Unknown";
if (typeof value === "number") {
if (!isFinite(value)) return "Unknown";
return String(value);
}
var text = String(value);
if (text === "null" || text === "undefined") return "Unknown";
return text;
}

function rowTraceRef(row) {
if (!row || typeof row !== "object") return null;
for (var i = 0; i < TRACE_REF_KEYS.length; i += 1) {
var value = row[TRACE_REF_KEYS[i]];
if (typeof value === "string" && value) return value;
}
return null;
}

function extractActivityRows(kind, body) {
if (Array.isArray(body)) return body;
if (!body || typeof body !== "object") return [];
if (kind === "overview") {
if (Array.isArray(body.metrics)) return body.metrics;
if (body.totals && typeof body.totals === "object" && !Array.isArray(body.totals)) {
var rows = [];
Object.keys(body.totals).forEach(function (key) {
var item = body.totals[key];
if (item && typeof item === "object" && !Array.isArray(item)) {
rows.push({ metric: key, label: item.label || key, value: item.value, source: item.source, cost_source: item.cost_source, previous: item.previous });
} else {
rows.push({ metric: key, label: key, value: item });
}
});
return rows;
}
return [];
}
if (Array.isArray(body.items)) return body.items;
if (Array.isArray(body.series)) return body.series;
if (Array.isArray(body.points)) return body.points;
if (Array.isArray(body.rows)) return body.rows;
return [];
}

function resolveRoute(rawHash) {
var raw = typeof rawHash === "string" ? rawHash : (window.location.hash || "");
if (raw.charAt(0) === "#") raw = raw.slice(1);
var split = raw.split("?");
var path = split[0] || "";
var query = split.slice(1).join("?");
if (!path || path === "/") path = "/overview";
if (path.charAt(0) !== "/") path = "/" + path;
path = path.replace(/\/+$/, "") || "/overview";

var route = routeByPath[path] || null;
if (!route && /^\/keys\/[^/]+$/.test(path)) {
route = routeById["key-detail"] || null;
}
var keyId = route && route.id === "key-detail" ? parseKeyId(path) : null;
if (route && route.id === "key-detail" && !keyId) route = routeById["not-found"] || null;
if (!route) route = routeById["not-found"] || { id: "not-found", title: "Page not found", state: "not-found", slice: "C-WP-01", roles: [] };

var params = filterParams(query, route.id);
var normalized = normalizeActivityFilters(query);
return { route: route, params: params, path: path, clamped: normalized.clamped, keyId: keyId };
}

function make(tag, attrs, text) {
var el = document.createElement(tag);
if (attrs) {
Object.keys(attrs).forEach(function (key) {
if (attrs[key] === null || attrs[key] === undefined || attrs[key] === false) return;
if (key === "className") el.className = attrs[key];
else el.setAttribute(key, attrs[key] === true ? "" : String(attrs[key]));
});
}
if (text !== undefined && text !== null) setNodeText(el, String(text));
return el;
}

var recordedNodes = [];

function setNodeText(el, value) {
if (!el) return;
if (recordedNodes.indexOf(el) === -1 && recordedNodes.length < 1000) { recordedNodes.push(el); el.ownText = true; }
el.textContent = value;
}

function dropOwnText(node) {
if (!node) return;
var targets = node.ownText ? [node] : [];
for (var i = 0; i < recordedNodes.length; i++) {
var n = recordedNodes[i];
if (n !== node && n.ownText && typeof node.contains === "function" && node.contains(n)) targets.push(n);
}
targets.forEach(function (t) { t.textContent = ""; t.ownText = false; });
}

function clearChecked(node) {
if (!node || typeof node.querySelectorAll !== "function") return;
var boxes = node.querySelectorAll('input[type="checkbox"]');
Array.prototype.forEach.call(boxes, function (box) { box.checked = false; });
}

function clear(node) {
if (!node) return;
if (recordedNodes.length < 1000) { if (node.ownText) dropOwnText(node); recordedNodes.push(node); }
while (node.firstChild) node.removeChild(node.firstChild);
}

function navKeyFor(routeId) {
if (routeId === "key-detail") return "keys";
if (routeId.indexOf("settings") === 0) return "settings";
return routeId;
}

function setNavCurrent(routeId) {
var navKey = navKeyFor(routeId);
var links = document.querySelectorAll("#primary-nav .nav-link");
Array.prototype.forEach.call(links, function (link) {
if (link.getAttribute("data-route") === navKey) link.setAttribute("aria-current", "page");
else link.removeAttribute("aria-current");
});
}

// ---------------------------------------------------------------------------
// S1 API client: relative same-origin paths only, cookie is browser-managed.
// ---------------------------------------------------------------------------

function request(method, path, options) {
var opts = options || {};
var init = { method: method, credentials: "same-origin", headers: { Accept: "application/json" } };
if (opts.csrf) init.headers[AUTH_HEADER] = "1";
if (opts.body !== undefined) {
init.headers["Content-Type"] = "application/json";
init.body = JSON.stringify(opts.body);
}
if (typeof fetch !== "function") return Promise.reject(new Error("fetch unavailable"));
return fetch(path, init).then(function (response) {
var requestId = null;
if (response.headers && typeof response.headers.get === "function") requestId = response.headers.get(REQUEST_ID_HEADER);
return response.text().then(function (text) {
var body = null;
if (text) { try { body = JSON.parse(text); } catch (err) { body = null; } }
return { ok: response.ok, status: response.status, body: body, requestId: requestId };
});
});
}

function parseErrorEnvelope(body) {
if (!body || typeof body !== "object") return null;
var candidate = body.detail && body.detail.error ? body.detail.error : (body.error ? body.error : null);
if (!candidate || typeof candidate !== "object") return null;
return { type: String(candidate.type || ""), message: String(candidate.message || "") };
}

function loginBody(values) {
var body = { email: String(values.email || "").trim(), password: String(values.password || "") };
var slug = String(values.organisation_slug || "").trim();
if (slug) body.organisation_slug = slug;
return body;
}

function acceptBody(token, password) {
return { token: String(token || ""), password: String(password || "") };
}

function safeReturnHash(rawHash) {
if (typeof rawHash !== "string") return null;
var raw = rawHash.charAt(0) === "#" ? rawHash.slice(1) : rawHash;
var path = raw.split("?")[0];
if (path.charAt(0) !== "/") return null;
var resolved = resolveRoute("#" + path);
if (!resolved || !resolved.route || resolved.route.id === "not-found") return null;
if (["sign-in", "sign-up", "invitation-accept"].indexOf(resolved.route.id) !== -1) return null;
if (resolved.route.hash.indexOf("{") !== -1) return null;
return resolved.route.hash;
}

function workspaceLabel(id, names) {
var name = names && names[id] ? String(names[id]).trim() : "";
return name ? "Workspace: " + name : "Workspace " + id;
}

function scopeChoicesFrom(me, workspaces, names) {
var orgRoles = (me.roles || []).filter(function (r) { return r.scope_type === "org"; });
var wsRoles = (me.roles || []).filter(function (r) { return r.scope_type === "workspace"; });
var choices = [];
if (orgRoles.length > 0) {
choices.push({ id: "org:" + (me.organisation ? me.organisation.id : ""), type: "org", label: "Organisation: " + (me.organisation ? me.organisation.name : "") });
}
var seen = {};
(workspaces || []).forEach(function (ws) {
if (!ws || !ws.id || seen[ws.id]) return;
seen[ws.id] = true;
choices.push({ id: "workspace:" + ws.id, type: "workspace", label: workspaceLabel(ws.id, roomsWithName(ws.id, ws.name, names)) });
});
wsRoles.forEach(function (r) {
if (!r.scope_id || seen[r.scope_id]) return;
seen[r.scope_id] = true;
choices.push({ id: "workspace:" + r.scope_id, type: "workspace", label: workspaceLabel(r.scope_id, names) });
});
return choices;
}

function roomsWithName(id, name, names) {
var out = {};
if (names) Object.keys(names).forEach(function (k) { out[k] = names[k]; });
if (name) out[id] = name;
return out;
}

function defaultScope(choices) {
if (!choices.length) return null;
return choices[0].id;
}

function roleLabel(role) {
var labels = {
org_owner: "Org owner",
org_admin: "Org admin",
org_viewer: "Org viewer",
workspace_admin: "Workspace admin",
workspace_member: "Workspace member",
workspace_viewer: "Workspace viewer"
};
return labels[role] || String(role);
}

function errorCopy(res, fallback) {
var err = parseErrorEnvelope(res && res.body) || { type: "", message: "" };
var type = err.type;
if (type === "unauthenticated") return "Email or password is incorrect.";
if (type === "ambiguous_login" || err.message === "ambiguous_login") return "This email belongs to more than one organisation. Enter an organisation slug.";
if (type === "rate_limited") return "Too many sign-in attempts. Try again later.";
if (type === "cloud_account_disabled") return "Customer console is not enabled";
if (type === "forbidden") return "You do not have permission for that action.";
if (type === "not_found") return "Invitation not found.";
if (type === "validation_error") return "Check the fields and try again.";
if (res && res.status === 429) return "Too many sign-in attempts. Try again later.";
if (res && res.status === 403) return "You do not have permission for that action.";
if (res && res.status === 401) return "Email or password is incorrect.";
return fallback || "Something went wrong. Retry.";
}

function invitationCopy(status, type) {
if (status === 404 || type === "not_found") return "Invitation not found.";
if (status === 409 || type === "conflict") return "This invitation has already been used.";
if (status === 410 || type === "gone") return "This invitation has expired or was revoked.";
if (status === 422 || type === "validation_error") return "Use 8\u2013256 characters.";
if (status === 403 || type === "forbidden") return "That action is not available for this invitation.";
return "Something went wrong. Retry.";
}

// ---------------------------------------------------------------------------
// State transitions
// ---------------------------------------------------------------------------

function setDocumentFlag(value) {
if (document.documentElement && document.documentElement.setAttribute) {
document.documentElement.setAttribute("data-cloud-account", value);
}
}

function resetSignedIn() {
state.me = null;
state.roles = [];
state.organisation = null;
state.mfa = null;
state.scope = null;
state.scopes = [];
state.scopeLoaded = false;
state.sessions = null;
state.sessionsStatus = "idle";
state.sessionsMessage = null;
resetActivity();
resetKeys();
resetBudgets();
}

function handleMeResult(res) {
if (res.ok && res.body) {
state.status = "signed_in";
state.me = res.body.member || null;
state.roles = Array.isArray(res.body.roles) ? res.body.roles : [];
state.organisation = res.body.organisation || null;
state.mfa = res.body.mfa || null;
state.requestId = res.requestId || null;
setDocumentFlag("enabled");
return;
}
resetSignedIn();
var err = parseErrorEnvelope(res.body) || { type: "" };
if (res.status === 404 || err.type === "cloud_account_disabled") {
state.status = "disabled";
setDocumentFlag("disabled");
} else if (res.status === 401) {
state.status = "signed_out";
setDocumentFlag("enabled");
} else if (res.status === 403) {
state.status = "signed_out";
state.notice = "You do not have permission for that action.";
setDocumentFlag("enabled");
} else {
state.status = "error";
state.requestId = res.requestId || null;
setDocumentFlag("disabled");
}
}

function boot() {
state.status = "booting";
renderRoute({ focus: false });
updateChrome();
if (typeof fetch !== "function") {
state.status = "disabled";
renderRoute({ focus: false });
return Promise.resolve();
}
return request("GET", "/admin/auth/me").then(function (res) {
handleMeResult(res);
if (state.status === "signed_in") return loadScopes();
return null;
}).catch(function () {
state.status = "error";
state.requestId = null;
}).then(function () {
renderRoute({ focus: false });
updateChrome();
});
}

function loadScopes() {
var orgRoles = state.roles.filter(function (r) { return r.scope_type === "org"; });
var names = {};
function fetchWorkspaceList(cursor, collected) {
var path = "/admin/org/workspaces?limit=200" + (cursor ? "&cursor=" + encodeURIComponent(cursor) : "");
return request("GET", path).then(function (res) {
if (!res.ok || !res.body) return collected;
var items = Array.isArray(res.body.items) ? res.body.items : [];
items.forEach(function (ws) { if (ws && ws.id) { collected.push(ws); if (ws.name) names[ws.id] = ws.name; } });
if (res.body.next_cursor) return fetchWorkspaceList(res.body.next_cursor, collected);
return collected;
});
}
var loader;
if (orgRoles.length > 0) {
loader = fetchWorkspaceList(null, []);
} else {
var wsIds = [];
state.roles.forEach(function (r) {
if (r.scope_type === "workspace" && r.scope_id && wsIds.indexOf(r.scope_id) === -1) wsIds.push(r.scope_id);
});
loader = Promise.all(wsIds.map(function (id) {
return request("GET", "/admin/org/workspaces/" + encodeURIComponent(id)).then(function (res) {
if (res.ok && res.body && res.body.workspace && res.body.workspace.name) names[id] = res.body.workspace.name;
}).catch(function () { return null; });
})).then(function () { return []; });
}
return loader.catch(function () { return []; }).then(function (workspaces) {
state.workspaces = Array.isArray(workspaces) ? workspaces : [];
state.scopes = scopeChoicesFrom({ roles: state.roles, organisation: state.organisation }, workspaces, names);
state.scopeLoaded = true;
if (!state.scope || !state.scopes.some(function (c) { return c.id === state.scope; })) {
state.scope = defaultScope(state.scopes);
}
updateChrome();
if (state.me) renderRoute({ focus: false });
});
}

function signOut() {
return request("POST", "/admin/auth/logout", { csrf: true }).then(function (res) {
if (res.status === 204 || res.ok) {
resetSignedIn();
state.status = "signed_out";
state.notice = null;
if (window.location) window.location.hash = "#/sign-in";
renderRoute({ focus: false });
updateChrome();
} else {
state.notice = errorCopy(res, "Something went wrong. Retry.");
renderRoute({ focus: false });
}
}).catch(function () {
state.notice = "Something went wrong. Retry.";
renderRoute({ focus: false });
});
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

function renderDisabled(route) {
var section = make("section", { className: "state-disabled", role: "status", "data-state": "disabled", "data-route-id": route.id });
section.appendChild(make("h2", { id: "disabled-title" }, "Customer console is not enabled"));
section.appendChild(make("p", null, "This is the static foundation for the SabiRoute customer console. Sign-in and account data are not available yet."));
section.appendChild(make("p", { className: "state-hint" }, "Route: " + route.title));
return section;
}

function renderNotFound() {
var section = make("section", { className: "state-not-found", "data-state": "not-found", "data-route-id": "not-found" });
section.appendChild(make("h2", null, "Page not found"));
section.appendChild(make("p", null, "That customer console route is not available. Choose a destination from the navigation."));
section.appendChild(make("a", { href: "#/overview" }, "Go to Overview"));
return section;
}

function renderLoading(route) {
var section = make("section", { className: "state-loading", role: "status", "aria-busy": "true", "data-state": "loading", "data-route-id": route.id });
section.appendChild(make("h2", null, route.title));
section.appendChild(make("p", null, "Loading sign-in state\u2026"));
return section;
}

function renderErrorState(route) {
var section = make("section", { className: "state-error", role: "alert", "data-state": "error", "data-route-id": route.id });
section.appendChild(make("h2", null, "Something went wrong"));
section.appendChild(make("p", null, "Something went wrong. Retry." + (state.requestId ? " Request ID: " + state.requestId : "")));
var retry = make("button", { className: "button", type: "button" }, "Retry");
retry.addEventListener("click", function () { boot(); });
section.appendChild(retry);
return section;
}

function renderSignedOutPrompt(route) {
var section = make("section", { className: "state-forbidden", "data-state": "signed-out", "data-route-id": route.id });
section.appendChild(make("h2", null, "Sign in to view this page."));
section.appendChild(make("p", null, "This page needs a signed-in customer session."));
var link = make("a", { href: "#/sign-in", className: "button button-secondary" }, "Sign in");
link.addEventListener("click", function () {
state.returnRoute = route.hash && route.hash.indexOf("{") === -1 ? route.hash : null;
});
section.appendChild(link);
return section;
}

function addField(form, id, labelText, type, autocomplete) {
var field = make("div", { className: "field" });
var label = make("label", { for: id }, labelText);
var input = make("input", { id: id, name: id, type: type, autocomplete: autocomplete, required: "required" });
field.appendChild(label);
field.appendChild(input);
form.appendChild(field);
return input;
}

function renderSignUpUnavailable(route) {
var section = make("section", { className: "auth-shell state-unavailable", "data-state": "unavailable", "data-route-id": route.id, "aria-labelledby": "auth-heading" });
section.appendChild(make("h2", { id: "auth-heading" }, "Create your account"));
section.appendChild(make("p", null, "Sign-up is not available yet. Ask an organisation owner or admin for an invitation."));
section.appendChild(make("a", { href: "#/invitations/accept" }, "Accept an invitation"));
return section;
}

function renderSignInForm(route) {
var section = make("section", { className: "auth-shell state-auth-live", "data-state": "auth-live", "data-route-id": route.id, "aria-labelledby": "auth-heading" });
section.appendChild(make("h2", { id: "auth-heading" }, "Sign in"));
var alert = make("div", { id: "auth-error", className: "auth-error", role: "alert", "aria-live": "assertive", tabindex: "-1", hidden: true });
section.appendChild(alert);
var form = make("form", { novalidate: true, "aria-describedby": "auth-note" });
var email = addField(form, "sign-in-email", "Email", "email", "email");
var password = addField(form, "sign-in-password", "Password", "password", "current-password");
var slugField = make("div", { className: "field", hidden: true });
slugField.appendChild(make("label", { for: "sign-in-organisation" }, "Organisation slug (optional)"));
var slug = make("input", { id: "sign-in-organisation", name: "sign-in-organisation", type: "text", autocomplete: "organization" });
slugField.appendChild(slug);
form.appendChild(slugField);
section.appendChild(make("p", { id: "auth-note", className: "state-hint" }, "MFA: not available"));
var submit = make("button", { className: "button", type: "submit" }, "Sign in");
form.appendChild(submit);
var oidc = make("p", { id: "oidc-note", className: "state-hint" }, "Single sign-on is not available in this release. Use email and password.");
section.appendChild(form);
section.appendChild(oidc);
section.appendChild(make("p", { className: "state-hint" }, "No account yet? "));
var signUpLink = make("a", { href: "#/sign-up" }, "Create your account");
section.appendChild(signUpLink);

function showError(copy) {
alert.textContent = copy;
alert.hidden = false;
if (typeof alert.focus === "function") alert.focus();
}
form.addEventListener("submit", function (event) {
event.preventDefault();
var errMsg = null;
if (!email.value || email.value.indexOf("@") === -1) errMsg = "Enter a valid email address.";
else if (!password.value) errMsg = "Enter your password.";
if (errMsg) { showError(errMsg); return; }
submit.disabled = true;
submit.setAttribute("aria-busy", "true");
var body = loginBody({ email: email.value, password: password.value, organisation_slug: slugField.hidden ? "" : slug.value });
request("POST", "/admin/auth/login", { body: body }).then(function (res) {
if (res.ok) {
return request("GET", "/admin/auth/me").then(function (meRes) {
handleMeResult(meRes);
if (state.status === "signed_in") return loadScopes().then(function () {
var target = state.returnRoute && safeReturnHash(state.returnRoute);
state.returnRoute = null;
if (target && window.location) window.location.hash = target;
renderRoute({ focus: false });
updateChrome();
});
renderRoute({ focus: false });
updateChrome();
});
}
var err = parseErrorEnvelope(res.body) || { type: "", message: "" };
if (res.status === 403 && err.type === "cloud_account_disabled") {
handleMeResult(res);
renderRoute({ focus: false });
updateChrome();
return;
}
if (res.status === 422 && (err.message === "ambiguous_login" || err.type === "ambiguous_login")) {
slugField.hidden = false;
showError("This email belongs to more than one organisation. Enter an organisation slug.");
} else {
showError(errorCopy(res, "Something went wrong. Retry."));
}
if (res.requestId) state.requestId = res.requestId;
}).catch(function () {
showError("Something went wrong. Retry.");
}).then(function () {
submit.disabled = false;
submit.removeAttribute("aria-busy");
});
});
section._form = form;
return section;
}

function renderSignedInLanding(route) {
var section = make("section", { className: "auth-shell state-signed-in", "data-state": "signed-in", "data-route-id": route.id, "aria-labelledby": "auth-heading" });
section.appendChild(make("h2", { id: "auth-heading" }, "You are signed in"));
if (state.me) section.appendChild(make("p", null, "Signed in as " + (state.me.email || "") + "."));
var link = make("a", { href: "#/overview" }, "Go to Overview");
section.appendChild(link);
return section;
}

function renderInvitation(route) {
var section = make("section", { className: "auth-shell state-auth-live", "data-state": "auth-live", "data-route-id": route.id, "aria-labelledby": "auth-heading" });
section.appendChild(make("h2", { id: "auth-heading" }, "Accept invitation"));
var alert = make("div", { id: "invitation-error", className: "auth-error", role: "alert", "aria-live": "assertive", tabindex: "-1", hidden: true });
section.appendChild(alert);
var lookup = make("form", { novalidate: true });
var token = addField(lookup, "invitation-token", "Invitation token", "password", "off");
token.setAttribute("autocomplete", "off");
var find = make("button", { className: "button", type: "submit" }, "Find invitation");
lookup.appendChild(find);
section.appendChild(lookup);
var result = make("div", { id: "invitation-result" });
section.appendChild(result);

function showInvitationError(copy) {
alert.textContent = copy;
alert.hidden = false;
if (typeof alert.focus === "function") alert.focus();
}

function invitationEmail(email) {
var text = String(email || "");
var at = text.indexOf("@");
if (at <= 0) return text;
var local = text.slice(0, at);
var domain = text.slice(at);
return local.charAt(0) + "***@" + domain.slice(1);
}

function renderFound() {
clear(result);
if (state.invitationStatus !== "found" || !state.invitation) return;
var info = state.invitation;
var dl = make("dl", { className: "invitation-meta" });
[["Email", invitationEmail(info.email)], ["Organisation", info.organisation_name], ["Role", info.org_role], ["Expires", info.expires_at]].forEach(function (pair) {
dl.appendChild(make("dt", null, pair[0]));
dl.appendChild(make("dd", null, pair[1] === null || pair[1] === undefined ? "" : pair[1]));
});
result.appendChild(dl);
var accept = make("form", { novalidate: true });
var pw = addField(accept, "invitation-password", "Password", "password", "new-password");
var confirm = addField(accept, "invitation-confirm", "Confirm password", "password", "new-password");
var acceptBtn = make("button", { className: "button", type: "submit" }, "Accept invitation");
accept.appendChild(acceptBtn);
result.appendChild(accept);
var hint = make("p", { className: "state-hint" }, "Use 8\u2013256 characters.");
result.appendChild(hint);
accept.addEventListener("submit", function (event) {
event.preventDefault();
clear(alert);
if (!pw.value || pw.value.length < 8 || pw.value.length > 256) { showInvitationError("Use 8\u2013256 characters."); return; }
if (pw.value !== confirm.value) { showInvitationError("Passwords do not match."); return; }
acceptBtn.disabled = true;
acceptBtn.setAttribute("aria-busy", "true");
var tokenValue = state.invitationToken;
request("POST", "/admin/auth/invitations/accept", { body: acceptBody(tokenValue, pw.value) }).then(function (res) {
if (res.ok) {
return request("GET", "/admin/auth/me").then(function (meRes) {
handleMeResult(meRes);
return loadScopes().then(function () {
renderRoute({ focus: false });
updateChrome();
});
});
}
var err = parseErrorEnvelope(res.body) || { type: "" };
if (res.status === 403 && err.type === "cloud_account_disabled") {
handleMeResult(res);
renderRoute({ focus: false });
updateChrome();
return;
}
showInvitationError(invitationCopy(res.status, err.type));
}).catch(function () {
showInvitationError("Something went wrong. Retry.");
}).then(function () {
acceptBtn.disabled = false;
acceptBtn.removeAttribute("aria-busy");
});
});
}

lookup.addEventListener("submit", function (event) {
event.preventDefault();
clear(alert);
var value = String(token.value || "").trim();
if (!value) { showInvitationError("Enter your invitation token."); return; }
state.invitationToken = value;
find.disabled = true;
find.setAttribute("aria-busy", "true");
request("GET", "/admin/auth/invitations/" + encodeURIComponent(value)).then(function (res) {
if (res.ok && res.body) {
state.invitation = res.body;
state.invitationStatus = "found";
renderFound();
} else {
state.invitation = null;
state.invitationStatus = "error";
renderFound();
var err = parseErrorEnvelope(res.body) || { type: "" };
if (res.status === 403 && err.type === "cloud_account_disabled") {
handleMeResult(res);
renderRoute({ focus: false });
updateChrome();
return;
}
showInvitationError(invitationCopy(res.status, err.type));
}
}).catch(function () {
showInvitationError("Something went wrong. Retry.");
}).then(function () {
find.disabled = false;
find.removeAttribute("aria-busy");
});
});

if (state.invitationStatus === "found") renderFound();
return section;
}

// ---------------------------------------------------------------------------
// C-WP-03 Overview and Activity (doc 09 §10 activity contract)
// ---------------------------------------------------------------------------

var UNAVAILABLE_COPY = "Activity analytics are not available yet. This page will show data once the analytics service is enabled for your organisation.";

function resetActivity() {
state.activityStatus = "idle";
state.activityKind = null;
state.activityKey = null;
state.activityData = null;
state.activityMessage = null;
state.activityRequestId = null;
state.activityClamped = false;
state.activitySeq += 1;
}

function activityRequestUrl(kind, tabName, params) {
if (kind === "overview") return ACTIVITY_PATHS.overview + "?" + buildActivityQuery(params, "overview").toString();
var path = ACTIVITY_PATHS[tabName] || ACTIVITY_PATHS.overview;
return path + "?" + buildActivityQuery(params, tabName).toString();
}

function ensureActivity(kind, tabName, params, clamped) {
var url = activityRequestUrl(kind, tabName, params);
if (state.activityKey === url && state.activityStatus !== "idle") return;
state.activityKey = url;
state.activityKind = kind;
state.activityTab = tabName;
state.activityStatus = "loading";
state.activityData = null;
state.activityMessage = null;
state.activityRequestId = null;
state.activityClamped = Boolean(clamped);
var seq = state.activitySeq + 1;
state.activitySeq = seq;
if (typeof fetch !== "function") {
state.activityStatus = "error";
state.activityMessage = "Something went wrong. Retry.";
return;
}
request("GET", url).then(function (res) {
handleActivityResponse(res, seq);
}).catch(function () {
if (seq !== state.activitySeq) return;
state.activityStatus = "error";
state.activityMessage = "Something went wrong. Retry.";
renderRoute({ focus: false });
});
}

function handleActivityResponse(res, seq) {
if (seq !== state.activitySeq) return;
var kind = state.activityKind;
var tabName = state.activityTab;
state.activityRequestId = res.requestId || null;
if (res.ok && res.body) {
var rows = extractActivityRows(kind, res.body);
state.activityData = {
kind: kind,
tab: tabName,
rows: rows,
source: res.body.source || null,
truncated: res.body.truncated === true
};
state.activityStatus = rows.length ? "ready" : "empty";
state.activityMessage = null;
} else if (res.ok) {
state.activityStatus = "error";
state.activityMessage = "Something went wrong. Retry.";
} else {
var err = parseErrorEnvelope(res.body) || { type: "" };
if (res.status === 401) {
resetSignedIn();
state.status = "signed_out";
setDocumentFlag("enabled");
if (window.location) window.location.hash = "#/sign-in";
updateChrome();
renderRoute({ focus: false });
return;
}
if (res.status === 403 && err.type === "cloud_account_disabled") {
resetSignedIn();
state.status = "disabled";
setDocumentFlag("disabled");
updateChrome();
renderRoute({ focus: false });
return;
}
if (res.status === 404) {
state.activityStatus = "unavailable";
state.activityMessage = null;
} else if (res.status === 403) {
state.activityStatus = "forbidden";
state.activityMessage = "You do not have permission to view this data. Ask an org owner or admin.";
} else if (res.status === 422 || res.status === 400) {
state.activityStatus = "error";
state.activityMessage = "Check the filters and try again.";
} else if (res.status === 429) {
state.activityStatus = "error";
state.activityMessage = "Too many requests. Try again later.";
} else {
state.activityStatus = "error";
state.activityMessage = "Something went wrong. Retry.";
}
}
renderRoute({ focus: false });
}

function buildActivityStatusBlock(status) {
if (status === "loading" || status === "idle") {
var loading = make("section", { className: "state-loading activity-status", role: "status", "aria-busy": "true", "data-state": "loading" });
loading.appendChild(make("p", null, "Loading\u2026"));
return loading;
}
if (status === "unavailable") {
var un = make("section", { className: "state-unavailable activity-status", role: "status", "data-state": "unavailable" });
un.appendChild(make("p", null, UNAVAILABLE_COPY));
return un;
}
if (status === "empty") {
var em = make("section", { className: "state-empty activity-status", role: "status", "data-state": "empty" });
em.appendChild(make("p", null, "No requests in this range."));
return em;
}
if (status === "forbidden") {
var fb = make("section", { className: "state-forbidden activity-status", role: "alert", "data-state": "forbidden" });
fb.appendChild(make("p", null, "You do not have permission to view this data. Ask an org owner or admin."));
return fb;
}
if (status === "error") {
var er = make("section", { className: "state-error activity-status", role: "alert", "data-state": "error" });
er.appendChild(make("p", null, (state.activityMessage || "Something went wrong. Retry.") + (state.activityRequestId ? " Request ID: " + state.activityRequestId : "")));
var retry = make("button", { className: "button", type: "button" }, "Retry");
retry.addEventListener("click", function () {
state.activityKey = null;
state.activityStatus = "idle";
renderRoute({ focus: false });
});
er.appendChild(retry);
return er;
}
return null;
}

function buildMetricCards(rows) {
var list = make("ul", { className: "metric-cards" });
rows.forEach(function (row) {
var item = make("li", { className: "metric-card" });
var record = row && typeof row === "object" ? row : { value: row };
var label = record.label || record.metric || record.key || "Metric";
item.appendChild(make("span", { className: "metric-label" }, String(label)));
var rawValue = record.value !== undefined ? record.value : record.amount;
item.appendChild(make("span", { className: "metric-value" }, formatMetricValue(rawValue)));
var source = record.source !== undefined ? record.source : record.cost_source;
item.appendChild(make("span", { className: "source-badge" }, sourceLabel(source)));
if (record.previous !== undefined && record.previous !== null) {
item.appendChild(make("span", { className: "metric-delta" }, "Previous: " + formatMetricValue(record.previous)));
}
list.appendChild(item);
});
return list;
}

function buildRowsTable(kind, rows) {
var table = make("table", { className: "data-table activity-table" });
table.appendChild(make("caption", null, kind === "trends" ? "Trend rows" : "Explore rows"));
var keySet = [];
rows.forEach(function (row) {
if (!row || typeof row !== "object") return;
Object.keys(row).forEach(function (key) {
if (TRACE_HIDDEN_RE.test(key)) return;
if (keySet.indexOf(key) === -1) keySet.push(key);
});
});
if (keySet.length > 12) keySet = keySet.slice(0, 12);
var hasTrace = kind !== "overview" && rows.some(function (row) { return Boolean(rowTraceRef(row)); });
var head = make("tr");
keySet.forEach(function (key) { head.appendChild(make("th", { scope: "col" }, key)); });
if (hasTrace) head.appendChild(make("th", { scope: "col" }, "Trace"));
var thead = make("thead");
thead.appendChild(head);
table.appendChild(thead);
var tbody = make("tbody");
rows.forEach(function (row) {
var tr = make("tr");
keySet.forEach(function (key) {
var value = row && typeof row === "object" ? row[key] : row;
var cellText = value && typeof value === "object" ? JSON.stringify(value) : formatMetricValue(value);
if (key === "source" || key === "cost_source") cellText = sourceLabel(value);
tr.appendChild(make("td", null, cellText));
});
if (hasTrace) {
var cell = make("td");
var ref = rowTraceRef(row);
if (ref && TRACE_RE_DEFAULT.test(ref)) {
var btn = make("button", { type: "button", className: "button button-secondary", "data-trace-ref": ref }, "View trace");
btn.addEventListener("click", function () { openActivityTrace(kind === "trends" ? "trends" : "explore", ref); });
cell.appendChild(btn);
}
tr.appendChild(cell);
}
tbody.appendChild(tr);
});
table.appendChild(tbody);
return table;
}

function currentRangePreset(params) {
if (!params || !params.has("from") || !params.has("to")) return "24";
var span = Date.parse(params.get("to")) - Date.parse(params.get("from"));
if (!isFinite(span)) return "custom";
if (Math.abs(span - 24 * 3600000) < 60000) return "24";
if (Math.abs(span - 7 * 86400000) < 60000) return "7";
if (Math.abs(span - 30 * 86400000) < 60000) return "30";
return "custom";
}

function updateActivityFilter(tabName, params, key, value, controlId) {
var next = new URLSearchParams(params ? params.toString() : "");
next.delete("tab");
next.delete("trace");
var v = String(value === null || value === undefined ? "" : value).trim();
if (v) next.set(key, v); else next.delete(key);
state.focusControlId = controlId || null;
if (window.location) window.location.hash = activityHash(tabName, next);
}

function applyActivityRange(tabName, params, hours, controlId) {
if (!(hours > 0)) return;
var next = new URLSearchParams(params ? params.toString() : "");
next.delete("tab");
next.delete("trace");
var range = defaultRange();
var toMs = Date.parse(range.to);
next.set("from", isoSeconds(toMs - hours * 3600000));
next.set("to", range.to);
state.focusControlId = controlId || null;
if (window.location) window.location.hash = activityHash(tabName, next);
}

function selectActivityTab(tabName, params) {
if (allowedTabs().indexOf(tabName) === -1) return;
var next = new URLSearchParams(params ? params.toString() : "");
next.delete("tab");
next.delete("trace");
state.focusControlId = "activity-tab-" + tabName;
if (window.location) window.location.hash = activityHash(tabName, next);
}

function handleTabKey(event, tabName, params) {
var tabs = allowedTabs();
var index = tabs.indexOf(tabName);
var next = null;
if (event.key === "ArrowRight") next = tabs[(index + 1) % tabs.length];
else if (event.key === "ArrowLeft") next = tabs[(index - 1 + tabs.length) % tabs.length];
else if (event.key === "Home") next = tabs[0];
else if (event.key === "End") next = tabs[tabs.length - 1];
else if (event.key === "Enter" || event.key === " ") next = tabName;
if (!next) return;
event.preventDefault();
selectActivityTab(next, params);
}

function openActivityTrace(tabName, ref) {
if (!ref || !TRACE_RE_DEFAULT.test(ref)) return;
var resolved = resolveRoute();
var next = new URLSearchParams(resolved.params.toString());
next.delete("tab");
next.delete("trace");
next.set("trace", ref);
state.focusTraceRef = ref;
if (window.location) window.location.hash = activityHash(tabName, next);
}

function closeActivityTrace() {
var resolved = resolveRoute();
var next = new URLSearchParams(resolved.params.toString());
next.delete("tab");
next.delete("trace");
if (window.location) window.location.hash = activityHash(resolved.params.get("tab") || "overview", next);
}

function buildExportControl(tabName, params, status) {
var wrap = make("div", { className: "export-control" });
var hintId = "export-hint-" + tabName;
var btn = make("button", { type: "button", id: "export-" + tabName, className: "button button-secondary", "aria-describedby": hintId }, "Export CSV");
var hint = make("p", { id: hintId, className: "state-hint" }, "Exports the current filters as CSV. Export is recorded in the organisation audit log.");
if (!exportAllowed()) {
btn.setAttribute("aria-disabled", "true");
btn.disabled = true;
hint.textContent = "Requires Org Owner, Org Admin or Org Viewer";
} else if (status !== "ready" && status !== "empty") {
btn.setAttribute("aria-disabled", "true");
btn.disabled = true;
hint.textContent = "Available when analytics are enabled";
} else {
btn.addEventListener("click", function () {
var url = exportPath(params, tabName);
if (window.location && typeof window.location.assign === "function") window.location.assign(url);
});
}
wrap.appendChild(btn);
wrap.appendChild(hint);
return wrap;
}

function addActivityInput(bar, kind, tabName, params, key, labelText, disabled, placeholder) {
var wrap = make("div", { className: "field filter-field" });
var id = "activity-" + key;
wrap.appendChild(make("label", { for: id }, labelText));
var attrs = { id: id, name: id, type: "text", autocomplete: "off", maxlength: "64" };
if (disabled) attrs.disabled = true;
if (placeholder) attrs.placeholder = placeholder;
var input = make("input", attrs);
input.value = params.get(key) || "";
if (!disabled) {
input.addEventListener("change", function () { updateActivityFilter(tabName, params, key, input.value, id); });
}
wrap.appendChild(input);
bar.appendChild(wrap);
return input;
}

function buildActivityFilterBar(kind, tabName, params, status) {
var bar = make("div", { className: "filter-bar", role: "group", "aria-label": "Filters" });
var target = kind === "activity" ? tabName : "overview";
var rangeWrap = make("div", { className: "field filter-field" });
rangeWrap.appendChild(make("label", { for: "activity-range" }, "Date range"));
var select = make("select", { id: "activity-range", name: "activity-range" });
var preset = currentRangePreset(params);
[["24", "Last 24 hours"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["custom", "Custom range"]].forEach(function (pair) {
var option = make("option", { value: pair[0] }, pair[1]);
if (pair[0] === preset) option.setAttribute("selected", "selected");
select.appendChild(option);
});
select.addEventListener("change", function () {
var value = Number(select.value);
if (value > 0) applyActivityRange(target, params, value, "activity-range");
});
rangeWrap.appendChild(select);
bar.appendChild(rangeWrap);
bar.appendChild(make("p", { className: "filter-meta", id: "activity-tz" }, "Timezone: " + (params.get("tz") || browserTz())));
bar.appendChild(make("p", { className: "filter-meta", id: "activity-scope" }, "Scope: " + currentScopeLabel()));
if (kind === "activity") {
addActivityInput(bar, kind, tabName, params, "model", "Model", true, "Available when analytics are enabled");
addActivityInput(bar, kind, tabName, params, "provider", "Provider", true, "Available when analytics are enabled");
addActivityInput(bar, kind, tabName, params, "key", "Key", false, "Key id");
addActivityInput(bar, kind, tabName, params, "status", "Status", false, "Status code");
if (hasOrgRole()) addActivityInput(bar, kind, tabName, params, "member", "Member", false, "Member id");
if (tabName === "trends") {
var metricWrap = make("div", { className: "field filter-field" });
metricWrap.appendChild(make("label", { for: "activity-metric" }, "Metric"));
var metricSelect = make("select", { id: "activity-metric", name: "activity-metric" });
(activityContract().metrics || []).forEach(function (name) {
var option = make("option", { value: name }, name);
if (name === (params.get("metric") || activityContract().defaultMetric)) option.setAttribute("selected", "selected");
metricSelect.appendChild(option);
});
metricSelect.addEventListener("change", function () { updateActivityFilter(tabName, params, "metric", metricSelect.value, "activity-metric"); });
metricWrap.appendChild(metricSelect);
bar.appendChild(metricWrap);
var bucketWrap = make("div", { className: "field filter-field" });
bucketWrap.appendChild(make("label", { for: "activity-bucket" }, "Bucket"));
var bucketSelect = make("select", { id: "activity-bucket", name: "activity-bucket" });
(activityContract().buckets || []).forEach(function (name) {
var option = make("option", { value: name }, name);
if (name === (params.get("bucket") || activityContract().defaultBucket)) option.setAttribute("selected", "selected");
bucketSelect.appendChild(option);
});
bucketSelect.addEventListener("change", function () { updateActivityFilter(tabName, params, "bucket", bucketSelect.value, "activity-bucket"); });
bucketWrap.appendChild(bucketSelect);
bar.appendChild(bucketWrap);
}
if (tabName === "explore") {
var metricWrap2 = make("div", { className: "field filter-field" });
metricWrap2.appendChild(make("label", { for: "activity-metric" }, "Metric"));
var metricSelect2 = make("select", { id: "activity-metric", name: "activity-metric" });
(activityContract().metrics || []).forEach(function (name) {
var option = make("option", { value: name }, name);
if (name === (params.get("metric") || activityContract().defaultMetric)) option.setAttribute("selected", "selected");
metricSelect2.appendChild(option);
});
metricSelect2.addEventListener("change", function () { updateActivityFilter(tabName, params, "metric", metricSelect2.value, "activity-metric"); });
metricWrap2.appendChild(metricSelect2);
bar.appendChild(metricWrap2);
}
var clear = make("button", { type: "button", id: "activity-clear", className: "button button-secondary" }, "Clear all");
clear.addEventListener("click", function () {
state.focusControlId = "activity-range";
if (window.location) {
window.location.hash = kind === "activity" ? activityHash(tabName, new URLSearchParams()) : "#/overview";
}
});
bar.appendChild(clear);
}
bar.appendChild(buildExportControl(kind === "activity" ? tabName : "overview", params, status));
return bar;
}

function buildTraceSubView(tabName, params, trace, status) {
var wrap = make("section", { id: "activity-trace", className: "trace-view", role: "region", "aria-labelledby": "activity-trace-title" });
var heading = make("h2", { id: "activity-trace-title", tabindex: "-1" }, "Trace detail");
wrap.appendChild(heading);
var back = make("button", { type: "button", id: "activity-trace-back", className: "button button-secondary" }, "Back to results");
back.addEventListener("click", function () {
state.focusRowRef = trace;
closeActivityTrace();
});
wrap.appendChild(back);
var rows = status === "ready" && state.activityData ? state.activityData.rows : [];
var row = null;
rows.forEach(function (candidate) {
if (!row && rowTraceRef(candidate) === trace) row = candidate;
});
if (status !== "ready") {
wrap.appendChild(make("p", null, status === "unavailable" ? UNAVAILABLE_COPY : "More trace detail is not available yet."));
} else if (!row) {
wrap.appendChild(make("p", null, "Trace not found."));
} else {
var dl = make("dl", { className: "trace-fields" });
var shown = 0;
Object.keys(row).forEach(function (key) {
if (TRACE_HIDDEN_RE.test(key)) return;
if (shown >= 16) return;
shown += 1;
dl.appendChild(make("dt", null, key));
var value = row[key];
var text = value && typeof value === "object" ? JSON.stringify(value) : formatMetricValue(value);
dl.appendChild(make("dd", null, text));
});
wrap.appendChild(dl);
wrap.appendChild(make("p", { className: "state-hint" }, "More trace detail is not available yet."));
}
return wrap;
}

function renderOverview(route, resolved) {
var raw = resolved.params;
var eff = effectiveParams(raw, resolved.clamped);
ensureActivity("overview", "overview", eff.params, eff.clamped);
var status = state.activityStatus;
var section = make("section", { className: "activity-view state-" + status, "data-state": status, "data-route-id": "overview" });
if (eff.clamped) section.appendChild(make("p", { className: "notice", role: "status" }, "The selected range was shortened to the last 24 hours."));
section.appendChild(buildActivityFilterBar("overview", "overview", raw, status));
if (status === "ready" && state.activityData) {
if (state.activityData.truncated) section.appendChild(make("p", { className: "notice", role: "status" }, "Partial data \u2014 results truncated."));
section.appendChild(buildMetricCards(state.activityData.rows));
section.appendChild(make("a", { href: activityHash("overview", raw), className: "button button-secondary" }, "View activity"));
}
var block = buildActivityStatusBlock(status);
if (block) section.appendChild(block);
return section;
}

function renderActivity(route, resolved) {
var tabName = resolved.params.get("tab") || "overview";
var raw = resolved.params;
var eff = effectiveParams(raw, resolved.clamped);
var params = raw;
ensureActivity("activity", tabName, eff.params, eff.clamped);
var status = state.activityStatus;
var section = make("section", { className: "activity-view state-" + status, "data-state": status, "data-route-id": "activity" });
var tablist = make("div", { className: "tablist", role: "tablist", "aria-label": "Activity views" });
allowedTabs().forEach(function (name) {
var selected = name === tabName;
var label = name.charAt(0).toUpperCase() + name.slice(1);
var tab = make("button", { type: "button", role: "tab", id: "activity-tab-" + name, className: "tab" + (selected ? " is-selected" : ""), "aria-selected": selected ? "true" : "false", "aria-controls": selected ? "activity-panel-" + name : null, tabindex: selected ? "0" : "-1" }, label);
tab.addEventListener("click", function () { selectActivityTab(name, params); });
tab.addEventListener("keydown", function (event) { handleTabKey(event, name, params); });
tablist.appendChild(tab);
});
section.appendChild(tablist);
if (eff.clamped) section.appendChild(make("p", { className: "notice", role: "status" }, "The selected range was shortened to the last 24 hours."));
section.appendChild(buildActivityFilterBar("activity", tabName, params, status));
var panel = make("div", { role: "tabpanel", id: "activity-panel-" + tabName, "aria-labelledby": "activity-tab-" + tabName, tabindex: "0", className: "tab-panel" });
if (status === "ready" && state.activityData) {
if (state.activityData.truncated) panel.appendChild(make("p", { className: "notice", role: "status" }, "Partial data \u2014 results truncated."));
if (tabName === "overview") panel.appendChild(buildMetricCards(state.activityData.rows));
else panel.appendChild(buildRowsTable(tabName === "trends" ? "trends" : "explore", state.activityData.rows));
} else {
var block = buildActivityStatusBlock(status);
if (block) panel.appendChild(block);
}
section.appendChild(panel);
var trace = params.get("trace");
if (trace) section.appendChild(buildTraceSubView(tabName, params, trace, status));
return section;
}

function activityAnnouncement(route) {
var status = state.activityStatus;
if (status === "loading" || status === "idle") return route.title + " \u2014 loading";
if (status === "unavailable") return route.title + " \u2014 not available yet";
if (status === "empty") return route.title + " \u2014 no requests in this range";
if (status === "forbidden") return route.title + " \u2014 forbidden";
if (status === "error") return route.title + " \u2014 error";
return route.title;
}

function canonicalizeActivityHash(resolved) {
try {
if (!window.location || !window.history || typeof window.history.replaceState !== "function") return;
var route = resolved.route;
var target = null;
if (route.id === "activity") target = activityHash(resolved.params.get("tab") || "overview", resolved.params);
else if (route.id === "overview") target = overviewHash(resolved.params);
else if (route.id === "keys") target = keysHash(resolved.params);
else if (route.id === "key-detail") target = keyDetailHash(resolved.keyId);
else if (route.id === "budgets") target = budgetsHash(resolved.params);
if (!target) return;
if ((window.location.hash || "") !== target) window.history.replaceState(null, "", target);
} catch (err) { /* canonicalization is best effort */ }
}

function renderRoute(options) {
var opts = options || {};
var resolved = resolveRoute();
var route = resolved.route;
var titleNode = document.getElementById("page-title");
var view = document.getElementById("route-view");
var announcer = document.getElementById("route-announcer");
var priorFocusId = document.activeElement && document.activeElement.id ? document.activeElement.id : "";

if (route.id === "activity" || route.id === "overview" || route.id === "keys" || route.id === "key-detail" || route.id === "budgets") canonicalizeActivityHash(resolved);
var displayTitle = route.title;
document.title = route.title + " \u2014 SabiRoute Customer Console";
if (titleNode) titleNode.textContent = displayTitle;
if (view) {
clear(view);
view.setAttribute("data-route-id", route.id);
if (state.status === "booting") view.appendChild(renderLoading(route));
else if (state.status === "disabled") view.appendChild(renderDisabled(route));
else if (state.status === "error") view.appendChild(renderErrorState(route));
else if (route.id === "not-found") view.appendChild(renderNotFound(route));
else if (route.id === "sign-up") view.appendChild(renderSignUpUnavailable(route));
else if (route.id === "sign-in") view.appendChild(state.status === "signed_in" ? renderSignedInLanding(route) : renderSignInForm(route));
else if (route.id === "invitation-accept") view.appendChild(renderInvitation(route));
else if (state.status === "signed_in" && route.id === "overview") view.appendChild(renderOverview(route, resolved));
else if (state.status === "signed_in" && route.id === "activity") view.appendChild(renderActivity(route, resolved));
else if (state.status === "signed_in" && route.id === "keys") view.appendChild(renderKeysList(route, resolved));
else if (state.status === "signed_in" && route.id === "key-detail") view.appendChild(renderKeyDetail(route, resolved));
else if (state.status === "signed_in" && route.id === "budgets") view.appendChild(renderBudgets(route, resolved));
else if (state.status === "signed_in") view.appendChild(renderDisabled(route));
else view.appendChild(renderSignedOutPrompt(route));
}
setNavCurrent(route.id);

if (state.focusTraceRef) {
var traceHeading = document.getElementById("activity-trace-title");
if (traceHeading && typeof traceHeading.focus === "function") traceHeading.focus({ preventScroll: true });
state.focusTraceRef = null;
}
if (state.focusRowRef) {
var rowButton = view && typeof view.querySelector === "function" ? view.querySelector('[data-trace-ref="' + state.focusRowRef + '"]') : null;
if (rowButton && typeof rowButton.focus === "function") rowButton.focus({ preventScroll: true });
state.focusRowRef = null;
}

if (priorFocusId && document.activeElement && document.activeElement.id !== priorFocusId) {
var sameFocus = document.getElementById(priorFocusId);
if (sameFocus && typeof sameFocus.focus === "function") sameFocus.focus({ preventScroll: true });
}

if (announcer) {
if (state.status === "booting") announcer.textContent = "Loading";
else if (state.status === "disabled") announcer.textContent = route.title + " \u2014 customer console is not enabled";
else if (state.status === "error") announcer.textContent = "Something went wrong";
else if (route.id === "not-found") announcer.textContent = "Page not found";
else if (state.status === "signed_in" && (route.id === "overview" || route.id === "activity")) announcer.textContent = activityAnnouncement(route);
else if (state.status === "signed_in" && (route.id === "keys" || route.id === "key-detail")) announcer.textContent = keysAnnouncement(route);
else if (state.status === "signed_in" && route.id === "budgets") announcer.textContent = budgetsAnnouncement(route);
else announcer.textContent = route.title;
}

if (opts.focus) {
var main = document.getElementById("main-content");
if (main && typeof main.focus === "function") main.focus({ preventScroll: true });
}
return resolved;
}

function currentScopeLabel() {
if (state.status !== "signed_in") return "No scope selected";
if (!state.scopeLoaded) return "Loading scope\u2026";
if (!state.scopes.length) return "No scope available";
var found = state.scopes.filter(function (c) { return c.id === state.scope; })[0];
if (found) return found.label;
return state.scopes[0].label;
}

function updateChrome() {
var signedIn = state.status === "signed_in";
var chip = document.getElementById("scope-chip");
var switcher = document.getElementById("scope-switcher");
var listbox = document.getElementById("scope-listbox");
var account = document.getElementById("account-name");
var sessionToggle = document.getElementById("session-toggle");
var signout = document.getElementById("signout-button");
var panel = document.getElementById("session-panel");
var label = currentScopeLabel();
if (chip) { chip.textContent = label; chip.setAttribute("aria-label", label); }
if (switcher) {
switcher.hidden = !signedIn;
switcher.textContent = "Scope: " + label;
switcher.setAttribute("aria-expanded", "false");
}
if (listbox) { listbox.hidden = true; clear(listbox); }
if (account) {
account.hidden = !signedIn;
account.textContent = signedIn && state.me ? (state.me.email || "") : "";
}
if (sessionToggle) sessionToggle.hidden = !signedIn;
if (signout) signout.hidden = !signedIn;
if (panel && !signedIn) { panel.hidden = true; clear(panel); state.sessionsStatus = "idle"; state.sessions = null; }
}

function openScopeList() {
var switcher = document.getElementById("scope-switcher");
var listbox = document.getElementById("scope-listbox");
if (!switcher || !listbox) return;
clear(listbox);
if (!state.scopes.length) {
listbox.appendChild(make("li", { role: "option", "aria-selected": "false", "aria-disabled": "true", className: "scope-option" }, "No scope available"));
} else {
state.scopes.forEach(function (choice, index) {
var option = make("li", { role: "option", id: "scope-option-" + index, "data-scope-id": choice.id, "aria-selected": choice.id === state.scope ? "true" : "false", tabindex: "-1", className: "scope-option" }, choice.label);
option.addEventListener("click", function () { selectScope(choice.id); });
option.addEventListener("keydown", function (event) {
handleScopeKey(event, listbox, index);
});
listbox.appendChild(option);
});
}
listbox.hidden = false;
switcher.setAttribute("aria-expanded", "true");
var selected = listbox.querySelector('[aria-selected="true"]') || listbox.querySelector('[role="option"]');
if (selected && typeof selected.focus === "function") selected.focus();
}

function closeScopeList(returnFocus) {
var switcher = document.getElementById("scope-switcher");
var listbox = document.getElementById("scope-listbox");
if (listbox) { listbox.hidden = true; }
if (switcher) switcher.setAttribute("aria-expanded", "false");
if (returnFocus && switcher && typeof switcher.focus === "function") switcher.focus();
}

function selectScope(id) {
state.scope = id;
closeScopeList(true);
updateChrome();
resetActivity();
if (state.status === "signed_in") renderRoute({ focus: false });
var announcer = document.getElementById("route-announcer");
if (announcer) announcer.textContent = currentScopeLabel();
}

function handleScopeKey(event, listbox, index) {
var options = Array.prototype.slice.call(listbox.querySelectorAll('[role="option"]'));
if (event.key === "Escape") { event.preventDefault(); closeScopeList(true); return; }
if (event.key === "ArrowDown" || event.key === "ArrowUp") {
event.preventDefault();
var next = event.key === "ArrowDown" ? index + 1 : index - 1;
if (next < 0) next = options.length - 1;
if (next >= options.length) next = 0;
if (options[next]) options[next].focus();
return;
}
if (event.key === "Enter" || event.key === " ") {
event.preventDefault();
var opt = options[index];
if (opt && opt.getAttribute("aria-disabled") !== "true") selectScope(opt.getAttribute("data-scope-id"));
}
}

function renderSessionsPanel() {
var panel = document.getElementById("session-panel");
if (!panel) return;
clear(panel);
panel.hidden = state.status !== "signed_in";
if (panel.hidden) return;

if (state.sessionsStatus === "loading") {
panel.appendChild(make("p", { role: "status" }, "Loading sessions\u2026"));
return;
}
if (state.sessionsMessage) {
var msg = make("p", { role: "alert" }, state.sessionsMessage);
panel.appendChild(msg);
}
if (state.sessionsStatus === "loaded" && Array.isArray(state.sessions)) {
if (state.sessions.length === 0) {
panel.appendChild(make("p", null, "No active sessions."));
} else {
var table = make("table", { className: "data-table" });
var thead = make("thead");
var headRow = make("tr");
["Started", "Last seen", "Session"].forEach(function (h) { headRow.appendChild(make("th", { scope: "col" }, h)); });
thead.appendChild(headRow);
table.appendChild(thead);
var tbody = make("tbody");
state.sessions.forEach(function (s) {
if (s.revoked_at) return;
var row = make("tr");
row.appendChild(make("td", null, s.created_at || ""));
row.appendChild(make("td", null, s.last_seen_at || ""));
row.appendChild(make("td", null, s.ip_hash || ""));
var cell = make("td");
var btn = make("button", { type: "button", className: "button button-secondary", "data-session-id": s.id }, "Revoke session");
btn.addEventListener("click", function () { revokeSession(s.id, btn); });
cell.appendChild(btn);
row.appendChild(cell);
tbody.appendChild(row);
});
table.appendChild(tbody);
panel.appendChild(table);
}
}
}

function revokeSession(id, button) {
if (typeof window.confirm === "function" && !window.confirm("Revoke this session?")) return;
if (button) button.disabled = true;
request("DELETE", "/admin/auth/sessions/" + encodeURIComponent(id), { csrf: true }).then(function (res) {
if (res.status === 204 || res.ok) {
state.sessions = (state.sessions || []).filter(function (s) { return s.id !== id; });
state.sessionsMessage = null;
return request("GET", "/admin/auth/me").then(function (meRes) {
if (meRes.status === 401) {
resetSignedIn();
state.status = "signed_out";
if (window.location) window.location.hash = "#/sign-in";
renderRoute({ focus: false });
updateChrome();
return;
}
renderSessionsPanel();
});
}
if (res.status === 404) {
state.sessionsMessage = "That session was not found.";
} else {
state.sessionsMessage = errorCopy(res, "Something went wrong. Retry.");
}
renderSessionsPanel();
}).catch(function () {
state.sessionsMessage = "Something went wrong. Retry.";
renderSessionsPanel();
});
}

function openSessions() {
var panel = document.getElementById("session-panel");
if (!panel) return;
if (!panel.hidden) { panel.hidden = true; return; }
state.sessionsStatus = "loading";
state.sessionsMessage = null;
renderSessionsPanel();
request("GET", "/admin/auth/sessions").then(function (res) {
if (res.ok && Array.isArray(res.body)) {
state.sessions = res.body;
state.sessionsStatus = "loaded";
} else {
state.sessionsStatus = "idle";
state.sessionsMessage = errorCopy(res, "Something went wrong. Retry.");
}
renderSessionsPanel();
}).catch(function () {
state.sessionsStatus = "idle";
state.sessionsMessage = "Something went wrong. Retry.";
renderSessionsPanel();
});
}

function closeNav(returnFocus) {
var nav = document.getElementById("primary-nav");
var toggle = document.getElementById("nav-toggle");
if (!nav || !toggle) return;
nav.classList.remove("is-open");
toggle.setAttribute("aria-expanded", "false");
if (returnFocus) toggle.focus();
}

function trapFocus(event, dialog) {
if (!dialog || event.key !== "Tab") return;
var focusable = dialog.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');
if (!focusable.length) return;
var first = focusable[0];
var last = focusable[focusable.length - 1];
if (event.shiftKey && document.activeElement === first) {
event.preventDefault();
last.focus();
} else if (!event.shiftKey && document.activeElement === last) {
event.preventDefault();
first.focus();
}
}

function openDialog(dialog, trigger) {
if (!dialog) return;
dialog.hidden = false;
dialog.setAttribute("data-return-focus", trigger && trigger.id ? trigger.id : "");
var first = dialog.querySelector('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])');
if (first && typeof first.focus === "function") first.focus();
}

function closeDialog(dialog) {
if (!dialog) return;
if (typeof dialog._onClose === "function") { var hook = dialog._onClose; dialog._onClose = null; hook(); }
var secretNode = document.getElementById("reveal-secret");
if (secretNode && secretNode.textContent) secretNode.textContent = "";
dialog.hidden = true;
var returnId = dialog.getAttribute("data-return-focus");
if (returnId) {
var target = document.getElementById(returnId);
if (target && typeof target.focus === "function") target.focus();
}
}

function wireChrome() {
var toggle = document.getElementById("nav-toggle");
var nav = document.getElementById("primary-nav");
if (toggle && nav) {
toggle.addEventListener("click", function () {
var open = nav.classList.toggle("is-open");
toggle.setAttribute("aria-expanded", open ? "true" : "false");
});
nav.addEventListener("click", function (event) {
var target = event.target;
if (target && target.closest && target.closest("a")) closeNav(false);
});
nav.addEventListener("keydown", function (event) {
if (event.key === "Escape" && nav.classList.contains("is-open")) { event.preventDefault(); closeNav(true); }
});
}
var switcher = document.getElementById("scope-switcher");
if (switcher) {
switcher.addEventListener("click", function () {
var expanded = switcher.getAttribute("aria-expanded") === "true";
if (expanded) closeScopeList(true); else openScopeList();
});
switcher.addEventListener("keydown", function (event) {
if (event.key === "ArrowDown" || event.key === "ArrowUp") {
event.preventDefault();
if (switcher.getAttribute("aria-expanded") !== "true") openScopeList();
}
});
}
var sessionToggle = document.getElementById("session-toggle");
if (sessionToggle) sessionToggle.addEventListener("click", openSessions);
var signout = document.getElementById("signout-button");
if (signout) signout.addEventListener("click", function () { signOut(); });
}

function init() {
wireChrome();
window.addEventListener("hashchange", function () {
var controlId = state.focusControlId;
state.focusControlId = null;
state.keysNotice = null;
state.budgetsNotice = null;
state.budgetsAnnounce = null;
state.budgetsKeepAnnounce = false;
renderRoute({ focus: !controlId });
if (controlId) {
var control = document.getElementById(controlId);
if (control && typeof control.focus === "function") control.focus({ preventScroll: true });
}
});
document.addEventListener("keydown", function (event) {
if (event.key === "Escape") {
var traceSection = document.getElementById("activity-trace");
if (traceSection) { closeActivityTrace(); return; }
var listbox = document.getElementById("scope-listbox");
if (listbox && !listbox.hidden) { closeScopeList(true); return; }
}
var dialog = document.querySelector('[role="dialog"][aria-modal="true"]:not([hidden])');
if (dialog) {
if (event.key === "Escape") {
closeDialog(dialog);
if (dialog.id === "key-reveal-dialog") renderRoute({ focus: false });
} else trapFocus(event, dialog);
}
});
renderRoute({ focus: false });
boot();
}


// ---------------------------------------------------------------------------
// C-WP-04 Keys (accepted S2 tenant key routes only; doc 09 §5)
// ---------------------------------------------------------------------------

var KEYS_BASE = "/admin/api-keys";

var KEYS_CONTRACT_DEFAULT = {
nameMax: 128,
projectIdFrom: "workspace",
rateLimitMin: 1,
rateLimitMax: 1000000,
budgetFields: ["daily_tokens", "monthly_tokens", "daily_cost_usd", "monthly_cost_usd"],
pageSizeDefault: 50,
pageSizeMax: 200,
keyIdPattern: "^[A-Za-z0-9_-]{1,64}$",
mutatingRoles: {
create: ["org_owner", "org_admin", "workspace_admin", "workspace_member"],
rotate: ["org_owner", "org_admin", "workspace_admin", "workspace_member"],
revoke: ["org_owner", "org_admin", "workspace_admin", "workspace_member"],
rate_limit_write: ["org_owner", "org_admin", "workspace_admin"],
budget_write: ["org_owner", "org_admin", "workspace_admin"]
}
};

var KEY_ID_RE_DEFAULT = /^[A-Za-z0-9_-]{1,64}$/;
var KEY_TOKEN_RE = /^[A-Za-z0-9_.:\/-]{1,128}$/;

function keysContract() {
var c = registry && registry.keysContract && typeof registry.keysContract === "object" ? registry.keysContract : null;
var out = {};
Object.keys(KEYS_CONTRACT_DEFAULT).forEach(function (key) {
var value = c && c[key] !== undefined && c[key] !== null ? c[key] : KEYS_CONTRACT_DEFAULT[key];
out[key] = value;
});
return out;
}

function keysPath(keyId, suffix) {
var path = KEYS_BASE;
if (keyId) path += "/" + encodeURIComponent(keyId);
if (suffix) path += "/" + suffix;
return path;
}

function oneTimeSecretFrom(body) {
if (!body || typeof body !== "object") return null;
var value = body.api_key;
if (typeof value !== "string" || !value) return null;
return value;
}

function parseKeyId(path) {
var match = /^\/keys\/([^/]+)$/.exec(path || "");
if (!match) return null;
var id = match[1];
try { id = decodeURIComponent(id); } catch (err) { return null; }
var re;
try { re = new RegExp(keysContract().keyIdPattern || KEY_ID_RE_DEFAULT.source); } catch (err2) { re = KEY_ID_RE_DEFAULT; }
return re.test(id) ? id : null;
}

function keysQuery(source) {
var contract = keysContract();
var out = new URLSearchParams();
if (!source) return out;
var limitRaw = source.get("limit");
if (limitRaw !== null && /^\d{1,4}$/.test(String(limitRaw).trim())) {
var n = parseInt(limitRaw, 10);
if (n >= 1) {
var max = Number(contract.pageSizeMax || 200);
if (n > max) n = max;
out.set("limit", String(n));
}
}
var offsetRaw = source.get("offset");
if (offsetRaw !== null && /^\d{1,6}$/.test(String(offsetRaw).trim())) {
var o = parseInt(offsetRaw, 10);
if (o > 0) out.set("offset", String(o));
}
return out;
}

function keysListQuery(params) {
var picked = keysQuery(params instanceof URLSearchParams ? params : new URLSearchParams(params ? params.toString() : ""));
var out = new URLSearchParams();
out.set("limit", picked.get("limit") || String(keysContract().pageSizeDefault || 50));
out.set("offset", picked.get("offset") || "0");
return out;
}

function keysHash(params) {
var picked = keysListQuery(params);
var out = new URLSearchParams();
if (picked.get("limit") !== String(keysContract().pageSizeDefault || 50)) out.set("limit", picked.get("limit"));
if (picked.get("offset") !== "0") out.set("offset", picked.get("offset"));
var q = out.toString();
return "#/keys" + (q ? "?" + q : "");
}

function keyDetailHash(keyId) {
return "#/keys/" + encodeURIComponent(String(keyId || ""));
}

function keysRoles() {
return (state.roles || []).map(function (r) { return r && r.role ? String(r.role) : ""; });
}

function keyCan(key) {
var allowed = (keysContract().mutatingRoles || {})[key] || [];
return keysRoles().some(function (role) { return allowed.indexOf(role) !== -1; });
}

function resetKeys() {
state.keysListStatus = "idle";
state.keysListKey = null;
state.keysList = null;
state.keysListMessage = null;
state.keysListRequestId = null;
state.keysListSeq += 1;
state.keysDetailStatus = "idle";
state.keysDetailKey = null;
state.keysDetail = null;
state.keysDetailMessage = null;
state.keysDetailRequestId = null;
state.keysDetailSeq += 1;
state.keysNotice = null;
}

function keysWorkspaceIds() {
var ids = [];
(state.workspaces || []).forEach(function (ws) { if (ws && ws.id && ids.indexOf(ws.id) === -1) ids.push(ws.id); });
(state.roles || []).forEach(function (r) {
if (r && r.scope_type === "workspace" && r.scope_id && ids.indexOf(r.scope_id) === -1) ids.push(r.scope_id);
});
return ids;
}

function keysWorkspaceName(id) {
var found = null;
(state.workspaces || []).forEach(function (ws) { if (ws && ws.id === id && ws.name) found = ws.name; });
return found || ("Workspace " + id);
}

function keysFailure(res) {
var err = parseErrorEnvelope(res.body) || { type: "", message: "" };
return { status: res.status, type: err.type, message: err.message };
}

function applyKeysCommonFailure(res) {
if (res.status === 401) {
resetSignedIn();
state.status = "signed_out";
setDocumentFlag("enabled");
if (window.location) window.location.hash = "#/sign-in";
updateChrome();
renderRoute({ focus: false });
return "handled";
}
if (res.status === 403 && keysFailure(res).type === "cloud_account_disabled") {
resetSignedIn();
state.status = "disabled";
setDocumentFlag("disabled");
updateChrome();
renderRoute({ focus: false });
return "handled";
}
return "";
}

function ensureKeysList(params, force) {
var q = keysListQuery(params).toString();
var url = KEYS_BASE + "?" + q;
if (!force && state.keysListKey === url && state.keysListStatus !== "idle") return;
state.keysListKey = url;
state.keysListStatus = "loading";
state.keysList = null;
state.keysListMessage = null;
state.keysListRequestId = null;
var seq = state.keysListSeq + 1;
state.keysListSeq = seq;
if (typeof fetch !== "function") {
state.keysListStatus = "error";
state.keysListMessage = "Something went wrong. Retry.";
return;
}
request("GET", url).then(function (res) {
handleKeysListResponse(res, seq);
}).catch(function () {
if (seq !== state.keysListSeq) return;
state.keysListStatus = "error";
state.keysListMessage = "Something went wrong. Retry.";
renderRoute({ focus: false });
});
}

function handleKeysListResponse(res, seq) {
if (seq !== state.keysListSeq) return;
state.keysListRequestId = res.requestId || null;
if (res.ok && res.body && Array.isArray(res.body.items)) {
var items = res.body.items;
state.keysList = {
items: items,
count: Number(res.body.count !== undefined ? res.body.count : items.length),
limit: Number(res.body.limit || keysContract().pageSizeDefault || 50),
offset: Number(res.body.offset || 0)
};
state.keysListStatus = items.length ? "ready" : "empty";
state.keysListMessage = null;
} else if (applyKeysCommonFailure(res)) {
return;
} else if (res.status === 403) {
state.keysListStatus = "forbidden";
state.keysListMessage = "You do not have permission to view keys. Ask an org owner, org admin or workspace admin.";
} else {
var fail = keysFailure(res);
state.keysListStatus = "error";
if (res.status === 422 && fail.message) state.keysListMessage = fail.message;
else if (res.status === 429) state.keysListMessage = "Too many requests. Try again later.";
else state.keysListMessage = "Something went wrong. Retry.";
}
renderRoute({ focus: false });
}

function ensureKeyDetail(keyId) {
if (state.keysDetailKey === keyId && state.keysDetailStatus !== "idle") return;
state.keysDetailKey = keyId;
state.keysDetailStatus = "loading";
state.keysDetail = null;
state.keysDetailMessage = null;
state.keysDetailRequestId = null;
var seq = state.keysDetailSeq + 1;
state.keysDetailSeq = seq;
if (typeof fetch !== "function") {
state.keysDetailStatus = "error";
state.keysDetailMessage = "Something went wrong. Retry.";
return;
}
request("GET", keysPath(keyId, null)).then(function (res) {
handleKeyDetailResponse(res, seq, keyId);
}).catch(function () {
if (seq !== state.keysDetailSeq) return;
state.keysDetailStatus = "error";
state.keysDetailMessage = "Something went wrong. Retry.";
renderRoute({ focus: false });
});
}

function handleKeyDetailResponse(res, seq, keyId) {
if (seq !== state.keysDetailSeq) return;
state.keysDetailRequestId = res.requestId || null;
if (res.ok && res.body && typeof res.body === "object" && !Array.isArray(res.body)) {
state.keysDetail = res.body;
state.keysDetailStatus = "ready";
state.keysDetailMessage = null;
} else if (applyKeysCommonFailure(res)) {
return;
} else if (res.status === 404) {
state.keysDetailStatus = "not-found";
state.keysDetailMessage = "Key not found.";
} else if (res.status === 403) {
state.keysDetailStatus = "forbidden";
state.keysDetailMessage = "You do not have permission to view keys. Ask an org owner, org admin or workspace admin.";
} else {
var fail = keysFailure(res);
state.keysDetailStatus = "error";
if (res.status === 422 && fail.message) state.keysDetailMessage = fail.message;
else if (res.status === 429) state.keysDetailMessage = "Too many requests. Try again later.";
else state.keysDetailMessage = "Something went wrong. Retry.";
}
renderRoute({ focus: false });
}

function formatKeyTime(value) {
if (!value) return null;
var ms = Date.parse(value);
if (isNaN(ms)) return String(value);
return new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
}

function keyStatusOf(record) {
if (record && record.revoked_at) return "Revoked";
if (record && record.expires_at) {
var ms = Date.parse(record.expires_at);
if (!isNaN(ms) && ms <= Date.now()) return "Expired";
}
return "Active";
}

function keyStatusChip(record) {
var status = keyStatusOf(record);
return make("span", { className: "status-chip status-" + status.toLowerCase() }, status);
}

function allowlistSummary(list, unit) {
if (!Array.isArray(list)) return "Unrestricted";
var n = list.length;
return n + " " + unit + (n === 1 ? "" : "s");
}

function rateLimitSummary(record) {
if (!record || !record.rate_limit) return "Not set";
return record.rate_limit.requests_per_minute + "/min, burst " + record.rate_limit.burst_capacity;
}

function budgetSummary(record) {
if (!record || !record.budget) return "Not set";
var parts = [];
var b = record.budget;
if (b.daily_tokens !== null && b.daily_tokens !== undefined) parts.push("daily " + b.daily_tokens + " tokens");
if (b.monthly_tokens !== null && b.monthly_tokens !== undefined) parts.push("monthly " + b.monthly_tokens + " tokens");
if (b.daily_cost_usd !== null && b.daily_cost_usd !== undefined) parts.push("daily $" + b.daily_cost_usd);
if (b.monthly_cost_usd !== null && b.monthly_cost_usd !== undefined) parts.push("monthly $" + b.monthly_cost_usd);
return parts.length ? parts.join(" / ") : "Not set";
}

function keysAnnouncement(route) {
if (route.id === "key-detail") {
var ds = state.keysDetailStatus;
if (ds === "not-found") return "Key detail \u2014 not found";
if (ds === "forbidden") return "Key detail \u2014 forbidden";
if (ds === "error") return "Key detail \u2014 error";
return "Key detail";
}
var ls = state.keysListStatus;
if (ls === "loading" || ls === "idle") return "Keys \u2014 loading";
if (ls === "empty") return "Keys \u2014 no keys yet";
if (ls === "forbidden") return "Keys \u2014 forbidden";
if (ls === "error") return "Keys \u2014 error";
return "Keys";
}

function buildKeysStatusBlock(status, kind) {
if (status === "loading" || status === "idle") {
var loading = make("section", { className: "state-loading keys-status", role: "status", "aria-busy": "true", "data-state": "loading" });
loading.appendChild(make("p", null, "Loading\u2026"));
return loading;
}
if (status === "empty") {
var em = make("section", { className: "state-empty keys-status", role: "status", "data-state": "empty" });
em.appendChild(make("p", null, "No keys yet."));
return em;
}
if (status === "not-found") {
var nf = make("section", { className: "state-not-found keys-status", role: "status", "data-state": "not-found" });
nf.appendChild(make("p", null, "Key not found."));
nf.appendChild(make("a", { href: keysHash(new URLSearchParams()), className: "button button-secondary" }, "Back to keys"));
return nf;
}
if (status === "forbidden") {
var fb = make("section", { className: "state-forbidden keys-status", role: "alert", "data-state": "forbidden" });
fb.appendChild(make("p", null, "You do not have permission to view keys. Ask an org owner, org admin or workspace admin."));
return fb;
}
if (status === "error") {
var message = kind === "detail" ? state.keysDetailMessage : state.keysListMessage;
var requestId = kind === "detail" ? state.keysDetailRequestId : state.keysListRequestId;
var er = make("section", { className: "state-error keys-status", role: "alert", "data-state": "error" });
er.appendChild(make("p", null, (message || "Something went wrong. Retry.") + (requestId ? " Request ID: " + requestId : "")));
var retry = make("button", { className: "button", type: "button" }, "Retry");
retry.addEventListener("click", function () {
if (kind === "detail") { state.keysDetailKey = null; state.keysDetailStatus = "idle"; }
else { state.keysListKey = null; state.keysListStatus = "idle"; }
renderRoute({ focus: false });
});
er.appendChild(retry);
return er;
}
return null;
}

function keysNoticeBlock() {
if (!state.keysNotice) return null;
return make("p", { className: "notice keys-notice", role: "status" }, state.keysNotice);
}

function buildKeysTable(list) {
var table = make("table", { className: "data-table keys-table" });
table.appendChild(make("caption", null, "API keys"));
var head = make("tr");
["Name", "Key ID", "Status", "Created", "Last used", "Expires", "Allowlists", "Rate limit", "Budget"].forEach(function (label) {
head.appendChild(make("th", { scope: "col" }, label));
});
var thead = make("thead");
thead.appendChild(head);
table.appendChild(thead);
var tbody = make("tbody");
list.items.forEach(function (record) {
var item = record && typeof record === "object" ? record : {};
var tr = make("tr");
var nameCell = make("td");
nameCell.appendChild(make("a", { href: keyDetailHash(item.key_id || ""), className: "key-name-link", "data-key-id": item.key_id || "" }, String(item.name || item.key_id || "Key")));
tr.appendChild(nameCell);
tr.appendChild(make("td", { className: "mono" }, String(item.key_id || "\u2014")));
var statusCell = make("td");
statusCell.appendChild(keyStatusChip(item));
tr.appendChild(statusCell);
tr.appendChild(make("td", null, formatKeyTime(item.created_at) || "\u2014"));
tr.appendChild(make("td", null, item.last_used_at ? (formatKeyTime(item.last_used_at) || String(item.last_used_at)) : "Not used yet"));
tr.appendChild(make("td", null, item.expires_at ? (formatKeyTime(item.expires_at) || String(item.expires_at)) : "Never"));
var allowCell = make("td", null, allowlistSummary(item.allowed_models, "model") + " / " + allowlistSummary(item.allowed_providers, "provider"));
tr.appendChild(allowCell);
tr.appendChild(make("td", null, rateLimitSummary(item)));
tr.appendChild(make("td", null, budgetSummary(item)));
tbody.appendChild(tr);
});
table.appendChild(tbody);
return table;
}

function renderKeysList(route, resolved) {
var params = resolved.params;
ensureKeysList(params, false);
var status = state.keysListStatus;
var section = make("section", { className: "keys-view state-" + status, "data-state": status, "data-route-id": "keys" });
var toolbar = make("div", { className: "keys-toolbar" });
var createButton = make("button", { type: "button", id: "keys-create", className: "button" }, "Create key");
if (keyCan("create")) {
createButton.addEventListener("click", function () { openCreateDialog(createButton); });
} else {
createButton.disabled = true;
createButton.setAttribute("aria-disabled", "true");
createButton.setAttribute("aria-describedby", "keys-create-reason");
}
toolbar.appendChild(createButton);
if (!keyCan("create")) toolbar.appendChild(make("p", { id: "keys-create-reason", className: "state-hint" }, "Requires Org Owner, Org Admin, Workspace Admin or Workspace Member"));
if (state.keysList) toolbar.appendChild(make("p", { className: "filter-meta", id: "keys-summary" }, "Showing " + state.keysList.items.length + " of " + state.keysList.count + " keys"));
section.appendChild(toolbar);
var notice = keysNoticeBlock();
if (notice) section.appendChild(notice);
if (status === "ready" && state.keysList) {
section.appendChild(buildKeysTable(state.keysList));
var pager = make("div", { className: "keys-pager" });
var limit = state.keysList.limit;
var offset = state.keysList.offset;
var prev = make("button", { type: "button", id: "keys-prev", className: "button button-secondary" }, "Previous");
if (offset <= 0) { prev.disabled = true; prev.setAttribute("aria-disabled", "true"); }
else prev.addEventListener("click", function () {
var next = new URLSearchParams();
if (limit !== Number(keysContract().pageSizeDefault || 50)) next.set("limit", String(limit));
next.set("offset", String(Math.max(0, offset - limit)));
state.focusControlId = "keys-prev";
if (window.location) window.location.hash = keysHash(next);
});
var nextButton = make("button", { type: "button", id: "keys-next", className: "button button-secondary" }, "Next");
if (offset + state.keysList.items.length >= state.keysList.count) { nextButton.disabled = true; nextButton.setAttribute("aria-disabled", "true"); }
else nextButton.addEventListener("click", function () {
var next = new URLSearchParams();
if (limit !== Number(keysContract().pageSizeDefault || 50)) next.set("limit", String(limit));
next.set("offset", String(offset + limit));
state.focusControlId = "keys-next";
if (window.location) window.location.hash = keysHash(next);
});
pager.appendChild(prev);
pager.appendChild(nextButton);
section.appendChild(pager);
} else if (status === "empty" && state.keysList && state.keysList.offset > 0) {
var em = make("section", { className: "state-empty keys-status", role: "status", "data-state": "empty" });
em.appendChild(make("p", null, "No keys on this page."));
section.appendChild(em);
} else {
var block = buildKeysStatusBlock(status, "list");
if (block) section.appendChild(block);
}
return section;
}

function detailRows(pairs) {
var dl = make("dl", { className: "key-meta" });
pairs.forEach(function (pair) {
dl.appendChild(make("dt", null, pair[0]));
dl.appendChild(make("dd", null, pair[1] === null || pair[1] === undefined || pair[1] === "" ? "\u2014" : String(pair[1])));
});
return dl;
}

function renderKeyDetail(route, resolved) {
var keyId = resolved.keyId;
ensureKeyDetail(keyId);
var status = state.keysDetailStatus;
var section = make("section", { className: "key-detail state-" + status, "data-state": status, "data-route-id": "key-detail", "data-key-id": keyId || "" });
var back = make("a", { href: keysHash(new URLSearchParams()), id: "keys-back", className: "button button-secondary" }, "Back to keys");
section.appendChild(back);
var notice = keysNoticeBlock();
if (notice) section.appendChild(notice);
var block = buildKeysStatusBlock(status, "detail");
if (block) { section.appendChild(block); return section; }
if (status !== "ready" || !state.keysDetail) return section;
var record = state.keysDetail;
var revoked = Boolean(record.revoked_at);
section.appendChild(detailRows([
["Name", record.name],
["Key ID", record.key_id],
["Status", keyStatusOf(record)],
["Created", formatKeyTime(record.created_at)],
["Last used", record.last_used_at ? formatKeyTime(record.last_used_at) : "Not used yet"],
["Expires", record.expires_at ? formatKeyTime(record.expires_at) : "Never"],
["Revoked", record.revoked_at ? formatKeyTime(record.revoked_at) : null],
["Lineage", record.lineage_id],
["Workspace", record.workspace_id ? keysWorkspaceName(record.workspace_id) : null],
["Owner member", record.owner_member_id],
["Project", record.project_id]
]));
var allowSection = make("section", { className: "key-section" });
allowSection.appendChild(make("h2", null, "Allowlists"));
allowSection.appendChild(detailRows([
["Models", allowlistSummary(record.allowed_models, "model")],
["Providers", allowlistSummary(record.allowed_providers, "provider")]
]));
if (Array.isArray(record.allowed_models) && record.allowed_models.length) allowSection.appendChild(make("p", { className: "state-hint" }, "Models: " + record.allowed_models.join(", ")));
if (Array.isArray(record.allowed_providers) && record.allowed_providers.length) allowSection.appendChild(make("p", { className: "state-hint" }, "Providers: " + record.allowed_providers.join(", ")));
allowSection.appendChild(make("p", { className: "state-hint" }, "Allowlists and expiry are set when a key is created or rotated. Editing them afterwards is not available yet."));
section.appendChild(allowSection);
section.appendChild(buildRateLimitSection(record, revoked));
section.appendChild(buildBudgetSection(record, revoked));
section.appendChild(buildKeyActionsSection(record, revoked));
return section;
}

function buildKeyActionsSection(record, revoked) {
var wrap = make("section", { className: "key-section key-actions" });
wrap.appendChild(make("h2", null, "Actions"));
var rotate = make("button", { type: "button", id: "key-rotate", className: "button" }, "Rotate key");
if (revoked) {
rotate.disabled = true;
rotate.setAttribute("aria-disabled", "true");
rotate.setAttribute("aria-describedby", "key-rotate-reason");
wrap.appendChild(rotate);
wrap.appendChild(make("p", { id: "key-rotate-reason", className: "state-hint" }, "Key is already revoked"));
} else if (!keyCan("rotate")) {
rotate.disabled = true;
rotate.setAttribute("aria-disabled", "true");
rotate.setAttribute("aria-describedby", "key-rotate-reason");
wrap.appendChild(rotate);
wrap.appendChild(make("p", { id: "key-rotate-reason", className: "state-hint" }, "Requires Org Owner, Org Admin or Workspace Admin"));
} else {
rotate.addEventListener("click", function () { openRotateDialog(record, rotate); });
wrap.appendChild(rotate);
}
var revoke = make("button", { type: "button", id: "key-revoke", className: "button button-danger" }, "Revoke key");
if (revoked) {
revoke.disabled = true;
revoke.setAttribute("aria-disabled", "true");
revoke.setAttribute("aria-describedby", "key-revoke-reason");
wrap.appendChild(revoke);
wrap.appendChild(make("p", { id: "key-revoke-reason", className: "state-hint" }, "Key is already revoked"));
} else if (!keyCan("revoke")) {
revoke.disabled = true;
revoke.setAttribute("aria-disabled", "true");
revoke.setAttribute("aria-describedby", "key-revoke-reason");
wrap.appendChild(revoke);
wrap.appendChild(make("p", { id: "key-revoke-reason", className: "state-hint" }, "Requires Org Owner, Org Admin or Workspace Admin"));
} else {
revoke.addEventListener("click", function () { openRevokeDialog(record, revoke); });
wrap.appendChild(revoke);
}
return wrap;
}

function writeDisabledReason(record, revoked, key) {
if (revoked) return "Key is already revoked";
if (!keyCan(key)) return "Requires Org Owner, Org Admin or Workspace Admin";
return "";
}

function buildRateLimitSection(record, revoked) {
var wrap = make("section", { className: "key-section" });
wrap.appendChild(make("h2", null, "Rate limit"));
var current = record.rate_limit ? (record.rate_limit.requests_per_minute + " requests per minute, burst " + record.rate_limit.burst_capacity) : "Not set";
wrap.appendChild(make("p", { id: "rate-current" }, current));
var reason = writeDisabledReason(record, revoked, "rate_limit_write");
var form = make("form", { id: "rate-form", novalidate: true, className: "key-form" });
var requestsField = keyNumberField(form, "rate-requests", "Requests per minute", record.rate_limit ? record.rate_limit.requests_per_minute : "", reason);
var burstField = keyNumberField(form, "rate-burst", "Burst capacity", record.rate_limit ? record.rate_limit.burst_capacity : "", reason);
var save = make("button", { type: "submit", id: "rate-save", className: "button" }, "Save rate limit");
var remove = make("button", { type: "button", id: "rate-remove", className: "button button-secondary" }, "Remove rate limit");
if (reason) {
save.disabled = true;
remove.disabled = true;
save.setAttribute("aria-disabled", "true");
remove.setAttribute("aria-disabled", "true");
save.setAttribute("aria-describedby", "rate-reason");
remove.setAttribute("aria-describedby", "rate-reason");
}
if (!record.rate_limit && !reason) {
remove.disabled = true;
remove.setAttribute("aria-disabled", "true");
}
wrap.appendChild(form);
wrap.appendChild(save);
wrap.appendChild(remove);
if (reason) wrap.appendChild(make("p", { id: "rate-reason", className: "state-hint" }, reason));
var errorNode = make("p", { id: "rate-error", role: "alert", className: "state-error-text" });
wrap.appendChild(errorNode);
form.appendChild(save); form.appendChild(remove);
form.addEventListener("submit", function (event) {
event.preventDefault();
if (reason) return;
var contract = keysContract();
var rpm = parseInt(String(requestsField.value).trim(), 10);
var burst = parseInt(String(burstField.value).trim(), 10);
if (!/^\d+$/.test(String(requestsField.value).trim()) || !/^\d+$/.test(String(burstField.value).trim()) || rpm < Number(contract.rateLimitMin || 1) || burst < Number(contract.rateLimitMin || 1) || rpm > Number(contract.rateLimitMax || 1000000) || burst > Number(contract.rateLimitMax || 1000000)) {
setNodeText(errorNode, "Enter whole numbers between 1 and 1000000 for both fields.");
return;
}
setNodeText(errorNode, "");
keysWrite("PUT", record.key_id, "rate-limit", { requests_per_minute: rpm, burst_capacity: burst }, "Rate limit updated", "rate-error");
});
if (!reason) remove.addEventListener("click", function () {
if (!record.rate_limit) return;
openConfirmDialog({
title: "Remove rate limit?",
body: "The key will fall back to the organisation default rate limit.",
confirmLabel: "Remove rate limit",
onConfirm: function () { keysWrite("DELETE", record.key_id, "rate-limit", undefined, "Rate limit removed", "rate-error"); }
}, remove);
});
return wrap;
}

function buildBudgetSection(record, revoked) {
var wrap = make("section", { className: "key-section" });
wrap.appendChild(make("h2", null, "Key budget"));
wrap.appendChild(make("p", { id: "budget-current" }, budgetSummary(record)));
if (record.budget_usage && typeof record.budget_usage === "object") {
var periods = Object.keys(record.budget_usage);
if (periods.length) {
var dl = make("dl", { className: "key-meta" });
periods.forEach(function (period) {
var usage = record.budget_usage[period] || {};
dl.appendChild(make("dt", null, "Usage " + period));
dl.appendChild(make("dd", null, formatMetricValue(usage.tokens) + " tokens / $" + formatMetricValue(usage.cost_usd)));
});
wrap.appendChild(dl);
}
}
var reason = writeDisabledReason(record, revoked, "budget_write");
var b = record.budget || {};
var form = make("form", { id: "budget-form", novalidate: true, className: "key-form" });
var fields = [
keyTextField(form, "budget-daily-tokens", "Daily token limit", b.daily_tokens !== null && b.daily_tokens !== undefined ? String(b.daily_tokens) : "", reason, "integer"),
keyTextField(form, "budget-monthly-tokens", "Monthly token limit", b.monthly_tokens !== null && b.monthly_tokens !== undefined ? String(b.monthly_tokens) : "", reason, "integer"),
keyTextField(form, "budget-daily-cost", "Daily cost limit (USD)", b.daily_cost_usd !== null && b.daily_cost_usd !== undefined ? String(b.daily_cost_usd) : "", reason, "decimal"),
keyTextField(form, "budget-monthly-cost", "Monthly cost limit (USD)", b.monthly_cost_usd !== null && b.monthly_cost_usd !== undefined ? String(b.monthly_cost_usd) : "", reason, "decimal")
];
var save = make("button", { type: "submit", id: "budget-save", className: "button" }, "Save budget");
var remove = make("button", { type: "button", id: "budget-remove", className: "button button-secondary" }, "Remove budget");
var errorNode = make("p", { id: "budget-error", role: "alert", className: "state-error-text" });
var hint = make("p", { id: "budget-save-hint", className: "state-hint" }, "Enter at least one limit, or use Remove budget.");
function refreshSave() {
var any = fields.some(function (f) { return String(f.value || "").trim() !== ""; });
if (reason || !any) {
save.disabled = true;
save.setAttribute("aria-disabled", "true");
} else {
save.disabled = false;
save.removeAttribute("aria-disabled");
}
}
fields.forEach(function (field) { field.addEventListener("input", refreshSave); });
if (reason) {
save.disabled = true;
remove.disabled = true;
save.setAttribute("aria-disabled", "true");
remove.setAttribute("aria-disabled", "true");
save.setAttribute("aria-describedby", "budget-reason");
remove.setAttribute("aria-describedby", "budget-reason");
} else if (!record.budget) {
remove.disabled = true;
remove.setAttribute("aria-disabled", "true");
}
refreshSave();
wrap.appendChild(form);
form.appendChild(save);
form.appendChild(remove);
if (reason) wrap.appendChild(make("p", { id: "budget-reason", className: "state-hint" }, reason));
wrap.appendChild(hint);
wrap.appendChild(errorNode);
form.addEventListener("submit", function (event) {
event.preventDefault();
if (reason) return;
var body = {};
var problems = [];
fields.forEach(function (field) {
var raw = String(field.value || "").trim();
if (!raw) return;
var key = field.id.replace("budget-", "").replace("daily-tokens", "daily_tokens").replace("monthly-tokens", "monthly_tokens").replace("daily-cost", "daily_cost_usd").replace("monthly-cost", "monthly_cost_usd");
if (field.getAttribute("data-kind") === "integer") {
if (!/^\d+$/.test(raw) || parseInt(raw, 10) < 1) { problems.push(field.id); return; }
body[key] = parseInt(raw, 10);
} else {
if (!/^\d+(\.\d+)?$/.test(raw) || !(parseFloat(raw) > 0)) { problems.push(field.id); return; }
body[key] = raw;
}
});
if (problems.length) {
setNodeText(errorNode, "Token limits must be whole numbers of at least 1; cost limits must be positive amounts.");
return;
}
if (!Object.keys(body).length) {
setNodeText(errorNode, "Enter at least one limit, or use Remove budget.");
return;
}
setNodeText(errorNode, "");
keysWrite("PUT", record.key_id, "budget", body, "Budget updated", "budget-error");
});
if (!reason) remove.addEventListener("click", function () {
if (!record.budget) return;
openConfirmDialog({
title: "Remove key budget?",
body: "The key will fall back to the workspace or organisation budget.",
confirmLabel: "Remove budget",
onConfirm: function () { keysWrite("DELETE", record.key_id, "budget", undefined, "Budget removed", "budget-error"); }
}, remove);
});
return wrap;
}

function keyNumberField(form, id, labelText, value, reason) {
var wrap = make("div", { className: "field" });
wrap.appendChild(make("label", { for: id }, labelText));
var input = make("input", { id: id, name: id, type: "number", min: "1", max: "1000000", step: "1", inputmode: "numeric" });
if (reason) { input.disabled = true; input.setAttribute("aria-describedby", "rate-reason"); }
input.value = value === null || value === undefined ? "" : String(value);
wrap.appendChild(input);
form.appendChild(wrap);
return input;
}

function keyTextField(form, id, labelText, value, reason, kind) {
var wrap = make("div", { className: "field" });
wrap.appendChild(make("label", { for: id }, labelText));
var input = make("input", { id: id, name: id, type: "text", inputmode: kind === "integer" ? "numeric" : "decimal", autocomplete: "off", "data-kind": kind });
if (reason) { input.disabled = true; input.setAttribute("aria-describedby", "budget-reason"); }
input.value = value;
wrap.appendChild(input);
form.appendChild(wrap);
return input;
}

function keysWrite(method, keyId, suffix, body, notice, errorId) {
var options = {};
if (body !== undefined) options.body = body;
request(method, keysPath(keyId, suffix), { csrf: true, body: options.body }).then(function (res) {
if (res.ok || (method === "POST" && res.status === 200)) {
state.keysNotice = notice;
state.keysDetailKey = null;
state.keysDetailStatus = "idle";
renderRoute({ focus: false });
return;
}
if (applyKeysCommonFailure(res)) return;
var fail = keysFailure(res);
var errorNode = document.getElementById(errorId || "");
var message = fail.message || (res.status === 401 ? "Your session has expired. Sign in again." : res.status === 403 ? "You do not have permission for that action." : res.status === 404 ? "Key not found." : res.status === 429 ? "Too many requests. Try again later." : "Something went wrong. Retry.") + (res.requestId ? " Request ID: " + res.requestId : "");
if (errorNode) setNodeText(errorNode, message);
else state.keysNotice = message;
renderRoute({ focus: false });
}).catch(function () {
var errorNode = document.getElementById(errorId || "");
if (errorNode) setNodeText(errorNode, "Something went wrong. Retry.");
});
}

function closeKeysDialogById(id) {
var dialog = document.getElementById(id);
if (dialog) closeDialog(dialog);
}

function openRevealDialog(secret, returnId) {
var dialog = document.getElementById("key-reveal-dialog");
if (!dialog || !secret) return;
var priorSecret = document.getElementById("reveal-secret");
dropOwnText(priorSecret);
clear(dialog);
dialog.removeAttribute("aria-describedby");
dialog.appendChild(make("h2", { id: "reveal-title" }, "Save your new key now"));
dialog.setAttribute("aria-labelledby", "reveal-title");
dialog.setAttribute("aria-describedby", "reveal-desc");
dialog.appendChild(make("p", { id: "reveal-desc" }, "This is the only time the secret is shown. Copy it and store it safely; it cannot be shown again."));
var secretEl = make("code", { id: "reveal-secret", className: "reveal-secret mono", "aria-label": "New API key secret" }, secret);
dialog.appendChild(secretEl);
var copy = make("button", { type: "button", id: "reveal-copy", className: "button button-secondary" }, "Copy");
copy.addEventListener("click", function () {
var text = secretEl.textContent || "";
try {
if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
navigator.clipboard.writeText(text).then(function () { var status = document.getElementById("reveal-copied"); if (status) setNodeText(status, "Copied."); }).catch(function () {});
} else {
var status = document.getElementById("reveal-copied");
if (status) setNodeText(status, "Copy unavailable. Select the key text and copy it.");
}
} catch (err) { /* clipboard unavailable */ }
});
dialog.appendChild(copy);
dialog.appendChild(make("p", { id: "reveal-copied", className: "state-hint", "aria-live": "polite" }));
var checkWrap = make("div", { className: "field field-inline" });
var checkbox = make("input", { type: "checkbox", id: "reveal-stored" });
var label = make("label", { for: "reveal-stored" }, "I have stored this key");
checkWrap.appendChild(checkbox);
checkWrap.appendChild(label);
dialog.appendChild(checkWrap);
var done = make("button", { type: "button", id: "reveal-done", className: "button" }, "Done");
done.disabled = true;
done.setAttribute("aria-disabled", "true");
checkbox.addEventListener("change", function () {
done.disabled = !checkbox.checked;
if (checkbox.checked) done.removeAttribute("aria-disabled"); else done.setAttribute("aria-disabled", "true");
});
done.addEventListener("click", function () {
if (!checkbox.checked) return;
finishReveal(dialog);
});
dialog.appendChild(done);
dialog._onClose = function () {
var el = document.getElementById("reveal-secret");
if (el) setNodeText(el, "");
state.keysNotice = "The key secret was shown once and is no longer available.";
};
openDialog(dialog, returnId ? { id: returnId } : null);
}

function finishReveal(dialog) {
dropOwnText(dialog);
clearChecked(dialog);
state.keysNotice = "The key secret was shown once and is no longer available.";
closeDialog(dialog);
state.keysListKey = null;
state.keysListStatus = "idle";
state.keysDetailKey = null;
state.keysDetailStatus = "idle";
renderRoute({ focus: false });
}

function openCreateDialog(trigger) {
var dialog = document.getElementById("keys-create-dialog");
if (!dialog) return;
clear(dialog);
dialog.removeAttribute("aria-labelledby");
dialog.appendChild(make("h2", { id: "keys-create-title" }, "Create key"));
dialog.setAttribute("aria-labelledby", "keys-create-title");
var form = make("form", { id: "keys-create-form", novalidate: true, className: "key-form" });
function addField(id, labelText, type) {
var wrap = make("div", { className: "field" });
wrap.appendChild(make("label", { for: id }, labelText));
var input = make("input", { id: id, name: id, type: type || "text", autocomplete: "off" });
wrap.appendChild(input);
form.appendChild(wrap);
return input;
}
var nameField = addField("key-name", "Key name", "text");
var wsIds = keysWorkspaceIds();
var workspaceField = null;
if (wsIds.length > 1 && !hasOrgRole()) {
var wsWrap = make("div", { className: "field" });
wsWrap.appendChild(make("label", { for: "key-workspace" }, "Workspace"));
workspaceField = make("select", { id: "key-workspace", name: "key-workspace" });
wsIds.forEach(function (id) {
var option = make("option", { value: id }, keysWorkspaceName(id));
workspaceField.appendChild(option);
});
wsWrap.appendChild(workspaceField);
form.appendChild(wsWrap);
} else if (wsIds.length === 1) {
var wsText = make("p", { id: "key-workspace-fixed", className: "state-hint" }, "Workspace: " + keysWorkspaceName(wsIds[0]));
form.appendChild(wsText);
} else if (hasOrgRole()) {
var wsWrap2 = make("div", { className: "field" });
wsWrap2.appendChild(make("label", { for: "key-workspace" }, "Workspace"));
workspaceField = make("select", { id: "key-workspace", name: "key-workspace" });
(wsIds.length ? wsIds : [""]).forEach(function (id) {
var option = make("option", { value: id }, id ? keysWorkspaceName(id) : "No workspace available");
workspaceField.appendChild(option);
});
wsWrap2.appendChild(workspaceField);
form.appendChild(wsWrap2);
}
var modelsField = addField("key-models", "Allowed models (optional)", "text");
form.appendChild(make("p", { className: "state-hint" }, "Leave empty for unrestricted. Enter model names exactly as configured, comma separated."));
var providersField = addField("key-providers", "Allowed providers (optional)", "text");
form.appendChild(make("p", { className: "state-hint" }, "Leave empty for unrestricted. Entry names a declared provider identity \u2014 deployment name, aggregator or source_type \u2014 not an upstream behind an aggregator."));
var expiresField = addField("key-expires", "Expires at (optional)", "datetime-local");
form.appendChild(make("p", { className: "state-hint" }, "Leave empty for no expiry."));
var errorNode = make("p", { id: "keys-create-error", role: "alert", className: "state-error-text" });
form.appendChild(errorNode);
var submit = make("button", { type: "submit", id: "keys-create-submit", className: "button" }, "Create key");
var cancel = make("button", { type: "button", id: "keys-create-cancel", className: "button button-secondary" }, "Cancel");
form.appendChild(submit);
form.appendChild(cancel);
dialog.appendChild(form);
cancel.addEventListener("click", function () { closeDialog(dialog); });
form.addEventListener("submit", function (event) {
event.preventDefault();
setNodeText(errorNode, "");
var name = String(nameField.value || "").trim();
var contract = keysContract();
if (!name || name.length > Number(contract.nameMax || 128)) {
setNodeText(errorNode, "Enter a key name of 1 to 128 characters.");
if (typeof nameField.focus === "function") nameField.focus();
return;
}
var workspaceId = workspaceField && workspaceField.value ? String(workspaceField.value) : (wsIds[0] || "");
if (!workspaceId) {
setNodeText(errorNode, "No workspace is available for this key.");
return;
}
var body = { project_id: workspaceId, name: name, workspace_id: workspaceId, metadata: {} };
var models = splitKeyTokens(modelsField.value);
if (models.length) body.allowed_models = models;
var providers = splitKeyTokens(providersField.value).map(function (v) { return v.toLowerCase(); });
if (providers.length) body.allowed_providers = providers;
var expiresRaw = String(expiresField.value || "").trim();
if (expiresRaw) {
var ms = Date.parse(expiresRaw);
if (isNaN(ms)) {
setNodeText(errorNode, "Enter a valid expiry date and time.");
return;
}
body.expires_at = isoSeconds(ms);
}
request("POST", KEYS_BASE, { csrf: true, body: body }).then(function (res) {
if (res.status === 201 && res.ok) {
var secret = oneTimeSecretFrom(res.body);
closeDialog(dialog);
state.keysListKey = null;
state.keysListStatus = "idle";
renderRoute({ focus: false });
if (secret) openRevealDialog(secret, "keys-create");
else state.keysNotice = "Key created, but the secret was not returned. Rotate the key to get a new secret.";
return;
}
if (applyKeysCommonFailure(res)) return;
var fail = keysFailure(res);
setNodeText(errorNode, fail.message || (res.status === 403 ? "You do not have permission for that action." : res.status === 401 ? "Your session has expired. Sign in again." : res.status === 429 ? "Too many requests. Try again later." : "Check the fields and try again.") + (res.requestId ? " Request ID: " + res.requestId : ""));
});
});
openDialog(dialog, trigger);
}

function splitKeyTokens(value) {
return String(value || "").split(/[\s,]+/).map(function (v) { return v.trim(); }).filter(Boolean);
}

function openRotateDialog(record, trigger) {
var dialog = document.getElementById("key-rotate-dialog");
if (!dialog || !record) return;
clear(dialog);
dialog.removeAttribute("aria-labelledby");
dialog.appendChild(make("h2", { id: "key-rotate-title" }, "Rotate key"));
dialog.setAttribute("aria-labelledby", "key-rotate-title");
dialog.appendChild(make("p", null, "A new secret is created and shown once. The current secret is revoked immediately."));
dialog.appendChild(make("p", { className: "state-hint" }, "Key: " + String(record.name || "") + " (" + String(record.key_id || "") + ")"));
var form = make("form", { id: "rotate-form", novalidate: true, className: "key-form" });
var originalProviders = Array.isArray(record.allowed_providers) ? record.allowed_providers.join(", ") : "";
var providersWrap = make("div", { className: "field" });
providersWrap.appendChild(make("label", { for: "rotate-providers" }, "Allowed providers (leave unchanged to keep)"));
var providersField = make("input", { id: "rotate-providers", name: "rotate-providers", type: "text", autocomplete: "off" });
providersField.value = originalProviders;
providersWrap.appendChild(providersField);
form.appendChild(providersWrap);
var originalExpires = record.expires_at ? String(formatKeyTime(record.expires_at) || "").slice(0, 16) : "";
var expiresWrap = make("div", { className: "field" });
expiresWrap.appendChild(make("label", { for: "rotate-expires" }, "Expires at (leave unchanged to keep)"));
var expiresField = make("input", { id: "rotate-expires", name: "rotate-expires", type: "datetime-local" });
expiresField.value = originalExpires;
expiresWrap.appendChild(expiresField);
form.appendChild(expiresWrap);
var errorNode = make("p", { id: "rotate-error", role: "alert", className: "state-error-text" });
form.appendChild(errorNode);
var confirm = make("button", { type: "submit", id: "rotate-confirm", className: "button button-danger" }, "Rotate key");
var cancel = make("button", { type: "button", id: "rotate-cancel", className: "button button-secondary" }, "Cancel");
form.appendChild(confirm);
form.appendChild(cancel);
dialog.appendChild(form);
cancel.addEventListener("click", function () { closeDialog(dialog); });
form.addEventListener("submit", function (event) {
event.preventDefault();
setNodeText(errorNode, "");
var body = {};
var providersText = String(providersField.value || "").trim();
if (providersText !== originalProviders.trim()) {
var tokens = splitKeyTokens(providersText).map(function (v) { return v.toLowerCase(); });
if (tokens.length) body.allowed_providers = tokens;
}
var expiresText = String(expiresField.value || "").trim();
if (expiresText !== originalExpires.trim() && expiresText) {
var ms = Date.parse(expiresText);
if (isNaN(ms)) { setNodeText(errorNode, "Enter a valid expiry date and time."); return; }
body.expires_at = isoSeconds(ms);
}
request("POST", keysPath(record.key_id, "rotate"), { csrf: true, body: body }).then(function (res) {
if (res.status === 201 && res.ok) {
var secret = oneTimeSecretFrom(res.body);
closeDialog(dialog);
state.keysDetailKey = null;
state.keysDetailStatus = "idle";
state.keysListKey = null;
state.keysListStatus = "idle";
renderRoute({ focus: false });
if (secret) openRevealDialog(secret, "key-rotate");
return;
}
if (applyKeysCommonFailure(res)) return;
var fail = keysFailure(res);
setNodeText(errorNode, fail.message || (res.status === 404 ? "Key not found." : res.status === 403 ? "You do not have permission for that action." : "Something went wrong. Retry.") + (res.requestId ? " Request ID: " + res.requestId : ""));
});
});
openDialog(dialog, trigger);
}

function openRevokeDialog(record, trigger) {
var dialog = document.getElementById("key-revoke-dialog");
if (!dialog || !record) return;
clear(dialog);
dialog.removeAttribute("aria-labelledby");
dialog.appendChild(make("h2", { id: "key-revoke-title" }, "Revoke key"));
dialog.setAttribute("aria-labelledby", "key-revoke-title");
dialog.appendChild(make("p", null, "Revoking this key stops it working on the next request. This cannot be undone. The key stays in your list as revoked."));
var wrap = make("div", { className: "field" });
var label = make("label", { for: "key-revoke-confirm" }, "Type the key name \"" + String(record.name || "") + "\" to confirm");
wrap.appendChild(label);
var input = make("input", { id: "key-revoke-confirm", name: "key-revoke-confirm", type: "text", autocomplete: "off" });
wrap.appendChild(input);
dialog.appendChild(wrap);
var errorNode = make("p", { id: "revoke-error", role: "alert", className: "state-error-text" });
dialog.appendChild(errorNode);
var confirm = make("button", { type: "button", id: "revoke-confirm", className: "button button-danger" }, "Revoke key");
var cancel = make("button", { type: "button", id: "revoke-cancel", className: "button button-secondary" }, "Cancel");
confirm.disabled = true;
confirm.setAttribute("aria-disabled", "true");
function refresh() {
var ok = String(input.value || "").trim() === String(record.name || "");
confirm.disabled = !ok;
if (ok) confirm.removeAttribute("aria-disabled"); else confirm.setAttribute("aria-disabled", "true");
}
input.addEventListener("input", refresh);
input.addEventListener("change", refresh);
confirm.addEventListener("click", function () {
if (String(input.value || "").trim() !== String(record.name || "")) return;
setNodeText(errorNode, "");
request("POST", keysPath(record.key_id, "revoke"), { csrf: true }).then(function (res) {
if (res.ok) {
closeDialog(dialog);
state.keysNotice = "Key " + String(record.name || "") + " revoked.";
state.keysDetailKey = null;
state.keysDetailStatus = "idle";
state.keysListKey = null;
state.keysListStatus = "idle";
renderRoute({ focus: false });
return;
}
if (applyKeysCommonFailure(res)) return;
var fail = keysFailure(res);
setNodeText(errorNode, fail.message || (res.status === 404 ? "Key not found." : res.status === 403 ? "You do not have permission for that action." : "Something went wrong. Retry.") + (res.requestId ? " Request ID: " + res.requestId : ""));
});
});
cancel.addEventListener("click", function () { closeDialog(dialog); });
dialog.appendChild(confirm);
dialog.appendChild(cancel);
openDialog(dialog, trigger);
}

function openConfirmDialog(config, trigger) {
var dialog = document.getElementById("keys-confirm-dialog");
if (!dialog) return;
clear(dialog);
dialog.removeAttribute("aria-labelledby");
var confirmTitle = dialog.appendChild(make("h2", { id: "keys-confirm-title" }, config.title));
dialog.setAttribute("aria-labelledby", "keys-confirm-title");
dialog.appendChild(make("p", null, config.body));
var confirm = make("button", { type: "button", id: "keys-confirm-yes", className: "button button-danger" }, config.confirmLabel || "Confirm");
var cancel = make("button", { type: "button", id: "keys-confirm-no", className: "button button-secondary" }, "Cancel");
confirm.addEventListener("click", function () {
closeDialog(dialog);
if (typeof config.onConfirm === "function") config.onConfirm();
});
cancel.addEventListener("click", function () { closeDialog(dialog); });
dialog.appendChild(confirm);
dialog.appendChild(cancel);
openDialog(dialog, trigger);
}

// ---------------------------------------------------------------------------
// C-WP-05 Budgets (accepted S3 workspace-budget routes only; doc 09 §6)
// ---------------------------------------------------------------------------

var BUDGETS_BASE = "/admin/workspaces";
var BUDGETS_CONTRACT_DEFAULT = {
intervals: ["daily", "weekly", "monthly", "lifetime"],
intervalOrder: ["lifetime", "monthly", "weekly", "daily"],
workspaceIdPattern: "^[A-Za-z0-9_-]{1,64}$",
editRoles: ["org_owner", "org_admin"],
microUsdScale: 1000000,
contract: "budgets-v1"
};
var BUDGETS_INTERVAL_LABELS = {
daily: "Daily",
weekly: "Weekly",
monthly: "Monthly",
lifetime: "Lifetime"
};
var BUDGETS_FORBIDDEN_COPY = "You do not have permission to view budgets. Ask an org owner or org admin.";
var BUDGETS_REQUIRED_ROLE_COPY = "Requires Org Owner or Org Admin";
var BUDGETS_EMPTY_COPY = "No workspace budgets set.";
var BUDGETS_EMPTY_HINT = "This workspace has no spend ceiling.";
var BUDGETS_NOT_FOUND_COPY = "Workspace not found.";
var BUDGETS_BYOK_NOTE = "BYOK credentials are not available in this version; this setting has no effect.";
var BUDGETS_REFUSAL_NOTE = "When a limit is reached, requests in this workspace are refused with HTTP 403 naming the exceeded interval.";
var BUDGETS_SAVED_COPY = "Workspace budgets saved.";
var BUDGETS_REMOVED_COPY = "Workspace budget removed.";
var BUDGETS_NOTHING_COPY = "Nothing to save. Use Remove to clear a budget.";
var BUDGETS_INVALID_AMOUNT_COPY = "Enter a positive USD amount with up to 6 decimals.";
var BUDGETS_EDIT_HINT = "Leave a field empty for no limit at that interval. A longer interval's limit must be greater than or equal to every shorter interval's limit.";
var BUDGETS_MAX_MICRO = 9007199254740991;

function budgetsContract() {
var c = registry && registry.budgetsContract && typeof registry.budgetsContract === "object" ? registry.budgetsContract : null;
var out = {};
Object.keys(BUDGETS_CONTRACT_DEFAULT).forEach(function (key) {
var value = c && c[key] !== undefined && c[key] !== null ? c[key] : BUDGETS_CONTRACT_DEFAULT[key];
out[key] = value;
});
return out;
}

function budgetsPath(workspaceId) {
return BUDGETS_BASE + "/" + encodeURIComponent(String(workspaceId || "")) + "/budgets";
}

function parseWorkspaceId(value) {
if (value === null || value === undefined) return null;
var text = String(value).trim();
var re;
try { re = new RegExp(budgetsContract().workspaceIdPattern || WORKSPACE_RE.source); } catch (err) { re = WORKSPACE_RE; }
return re.test(text) ? text : null;
}

function budgetsHash(params) {
var p = params instanceof URLSearchParams ? params : new URLSearchParams(params ? params.toString() : "");
var ws = parseWorkspaceId(p.get("workspace"));
return ws ? "#/budgets?workspace=" + encodeURIComponent(ws) : "#/budgets";
}

function budgetsQuery(source) {
var out = new URLSearchParams();
if (!source) return out;
var ws = parseWorkspaceId(source.get("workspace"));
if (ws) out.set("workspace", ws);
return out;
}

function intervalLabel(interval) {
return BUDGETS_INTERVAL_LABELS[interval] || String(interval);
}

function orderBudgetSet(set) {
var order = budgetsContract().intervals || [];
var out = [];
order.forEach(function (interval) {
set.forEach(function (item) {
if (item && item.interval === interval) out.push(item);
});
});
return out;
}

function microDigits(micro) {
if (typeof micro === "number") {
if (!isFinite(micro) || Math.floor(micro) !== micro || micro < 0) return null;
if (micro > BUDGETS_MAX_MICRO) return null;
return String(micro);
}
if (typeof micro === "string" && /^\d{1,20}$/.test(micro)) return micro;
return null;
}

function formatMicroUsd(micro) {
var digits = microDigits(micro);
if (digits === null) return "-";
digits = digits.replace(/^0+(?=\d)/, "");
while (digits.length < 7) digits = "0" + digits;
var whole = digits.slice(0, digits.length - 6);
var frac = digits.slice(digits.length - 6);
var grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
var trimmed = frac.replace(/0+$/, "");
if (trimmed === "") trimmed = "00";
else if (trimmed.length === 1) trimmed = trimmed + "0";
return "$" + grouped + "." + trimmed;
}

function usdInputToMicro(value) {
if (value === null || value === undefined) return null;
var text = String(value).trim();
if (!/^\d+(\.\d{1,6})?$/.test(text)) return null;
var parts = text.split(".");
var whole = parts[0].replace(/^0+/, "");
var frac = (parts[1] || "") + "000000";
frac = frac.slice(0, 6);
var digits = (whole + frac).replace(/^0+/, "");
if (!digits) return null;
if (digits.length > 16) return null;
var micro = parseInt(digits, 10);
if (!isFinite(micro) || micro < 1 || micro > BUDGETS_MAX_MICRO) return null;
return micro;
}

function microToUsdInput(micro) {
var digits = microDigits(micro);
if (digits === null) return "";
digits = digits.replace(/^0+(?=\d)/, "");
while (digits.length < 7) digits = "0" + digits;
var whole = digits.slice(0, digits.length - 6);
var frac = digits.slice(digits.length - 6).replace(/0+$/, "");
return frac ? whole + "." + frac : whole;
}

function validateBudgetDraft(draft) {
var source = draft || {};
var intervals = budgetsContract().intervals || [];
var set = [];
for (var i = 0; i < intervals.length; i++) {
var interval = intervals[i];
var raw = source[interval];
var text = raw === null || raw === undefined ? "" : String(raw).trim();
if (!text) continue;
var micro = usdInputToMicro(text);
if (micro === null) return { ok: false, code: "amount", error: BUDGETS_INVALID_AMOUNT_COPY, set: [] };
set.push({ interval: interval, limit_micro_usd: micro });
}
if (!set.length) return { ok: false, code: "empty", error: BUDGETS_NOTHING_COPY, set: [] };
for (var j = 1; j < set.length; j++) {
var shorter = set[j - 1];
var longer = set[j];
if (longer.limit_micro_usd < shorter.limit_micro_usd) {
return {
ok: false,
code: "order",
set: set,
error: intervalLabel(longer.interval) + " limit must be greater than or equal to the " + String(shorter.interval) + " limit."
};
}
}
return { ok: true, code: "", error: "", set: set };
}

function sameBudgetSet(a, b) {
var left = orderBudgetSet(a || []);
var right = orderBudgetSet(b || []);
if (left.length !== right.length) return false;
for (var i = 0; i < left.length; i++) {
if (left[i].interval !== right[i].interval) return false;
if (left[i].limit_micro_usd !== right[i].limit_micro_usd) return false;
}
return true;
}

function budgetsRoles() {
return (state.roles || []).map(function (r) { return r && r.role ? String(r.role) : ""; });
}

function canEditBudgets() {
var allowed = budgetsContract().editRoles || [];
return budgetsRoles().some(function (role) { return allowed.indexOf(role) !== -1; });
}

function resetBudgets() {
state.budgetsStatus = "idle";
state.budgetsKey = null;
state.budgetsWorkspace = null;
state.budgetsParams = null;
state.budgetsData = null;
state.budgetsMessage = null;
state.budgetsRequestId = null;
state.budgetsNotice = null;
state.budgetsAnnounce = null;
state.budgetsKeepAnnounce = false;
state.budgetsFocusId = null;
state.budgetsSeq += 1;
}

function budgetsWorkspaceOptions() {
var out = [];
var seen = {};
(state.workspaces || []).forEach(function (ws) {
if (!ws || !ws.id) return;
var id = parseWorkspaceId(ws.id);
if (!id || seen[id]) return;
seen[id] = true;
var names = {};
if (ws.name) names[id] = ws.name;
out.push({ id: id, name: ws.name ? String(ws.name) : "", label: workspaceLabel(id, names) });
});
return out;
}

function defaultBudgetsWorkspace(options) {
var scopeWs = cssWorkspaceScope();
var found = null;
if (scopeWs) {
options.forEach(function (o) { if (o.id === scopeWs) found = o.id; });
if (found) return found;
}
(state.workspaces || []).forEach(function (ws) {
if (!ws || !ws.id || ws.is_default !== true) return;
var id = parseWorkspaceId(ws.id);
if (id && !found) found = id;
});
if (found) return found;
return options.length ? options[0].id : null;
}

function resolveBudgetsWorkspace(params) {
var explicit = params ? parseWorkspaceId(params.get("workspace")) : null;
if (explicit) return explicit;
return defaultBudgetsWorkspace(budgetsWorkspaceOptions());
}

function normalizeBudgetRow(raw) {
if (!raw || typeof raw !== "object") return null;
var intervals = budgetsContract().intervals || [];
var interval = typeof raw.interval === "string" ? raw.interval : "";
if (intervals.indexOf(interval) === -1) return null;
var limit = microDigits(raw.limit_micro_usd);
var limitNum = limit === null ? null : parseInt(limit, 10);
var spentDigits = raw.spent_micro_usd === null || raw.spent_micro_usd === undefined ? null : microDigits(raw.spent_micro_usd);
var spentNum = spentDigits === null ? null : parseInt(spentDigits, 10);
var periodEnd = null;
if (typeof raw.period_end === "string" && raw.period_end) periodEnd = raw.period_end;
return {
id: typeof raw.id === "string" ? raw.id : null,
interval: interval,
limit_micro_usd: limitNum,
spent_micro_usd: spentNum,
period_end: periodEnd,
exceeded: raw.exceeded === true
};
}

function budgetsFailure(res) {
var err = parseErrorEnvelope(res && res.body) || { type: "", message: "" };
return { status: res ? res.status : 0, type: err.type, message: err.message };
}

function applyBudgetsCommonFailure(res) {
return applyKeysCommonFailure(res);
}

function ensureBudgets(params, force) {
var wsId = resolveBudgetsWorkspace(params);
state.budgetsWorkspace = wsId;
if (!wsId) {
state.budgetsStatus = "error";
state.budgetsMessage = "No workspace is available.";
state.budgetsData = null;
return;
}
var url = budgetsPath(wsId);
if (!force && state.budgetsKey === url && state.budgetsStatus !== "idle") return;
if (!state.budgetsKeepAnnounce) state.budgetsAnnounce = null;
state.budgetsKey = url;
state.budgetsStatus = "loading";
state.budgetsData = null;
state.budgetsMessage = null;
state.budgetsRequestId = null;
var seq = state.budgetsSeq + 1;
state.budgetsSeq = seq;
if (typeof fetch !== "function") {
state.budgetsStatus = "error";
state.budgetsMessage = "Something went wrong. Retry.";
return;
}
request("GET", url).then(function (res) {
handleBudgetsResponse(res, seq);
}).catch(function () {
if (seq !== state.budgetsSeq) return;
state.budgetsStatus = "error";
state.budgetsMessage = "Something went wrong. Retry.";
state.budgetsRequestId = null;
state.budgetsFocusId = null;
renderRoute({ focus: false });
});
}

function handleBudgetsResponse(res, seq) {
if (seq !== state.budgetsSeq) return;
state.budgetsRequestId = res.requestId || null;
if (res.ok && res.body && Array.isArray(res.body.budgets)) {
var rows = [];
res.body.budgets.forEach(function (raw) {
var row = normalizeBudgetRow(raw);
if (row) rows.push(row);
});
state.budgetsData = { rows: rows, includeByokSpend: res.body.include_byok_spend === true };
state.budgetsStatus = rows.length ? "ready" : "empty";
state.budgetsMessage = null;
} else if (applyBudgetsCommonFailure(res)) {
return;
} else if (res.status === 403) {
state.budgetsStatus = "forbidden";
state.budgetsMessage = BUDGETS_FORBIDDEN_COPY;
state.budgetsData = null;
} else if (res.status === 404) {
state.budgetsStatus = "not-found";
state.budgetsMessage = BUDGETS_NOT_FOUND_COPY;
state.budgetsData = null;
} else {
var fail = budgetsFailure(res);
state.budgetsStatus = "error";
state.budgetsData = null;
if (res.status === 422 && fail.message) state.budgetsMessage = fail.message;
else if (res.status === 429) state.budgetsMessage = "Too many requests. Try again later.";
else state.budgetsMessage = "Something went wrong. Retry.";
}
renderRoute({ focus: false });
state.budgetsKeepAnnounce = false;
if (state.budgetsFocusId) {
var focusId = state.budgetsFocusId;
state.budgetsFocusId = null;
var node = document.getElementById(focusId);
if (!node || typeof node.focus !== "function") node = document.getElementById("main-content");
if (node && typeof node.focus === "function") node.focus({ preventScroll: true });
}
}

function budgetsAnnouncement(route) {
if (state.budgetsAnnounce) return state.budgetsAnnounce;
var status = state.budgetsStatus;
if (status === "loading" || status === "idle") return "Budgets \u2014 loading";
if (status === "empty") return "Budgets \u2014 no workspace budgets set";
if (status === "forbidden") return "Budgets \u2014 forbidden";
if (status === "not-found") return "Budgets \u2014 workspace not found";
if (status === "error") return "Budgets \u2014 error";
return "Budgets";
}

function budgetsNoticeBlock() {
if (!state.budgetsNotice) return null;
return make("p", { className: "notice budgets-notice", role: "status" }, state.budgetsNotice);
}

function buildBudgetsStatusBlock(status) {
if (status === "loading" || status === "idle") {
var loading = make("section", { className: "state-loading budgets-status", role: "status", "aria-busy": "true", "data-state": "loading" });
loading.appendChild(make("p", null, "Loading..."));
return loading;
}
if (status === "empty") {
var em = make("section", { className: "state-empty budgets-status", role: "status", "data-state": "empty" });
em.appendChild(make("p", null, BUDGETS_EMPTY_COPY));
em.appendChild(make("p", null, BUDGETS_EMPTY_HINT));
return em;
}
if (status === "forbidden") {
var fb = make("section", { className: "state-forbidden budgets-status", role: "alert", "data-state": "forbidden" });
fb.appendChild(make("p", null, state.budgetsMessage || BUDGETS_FORBIDDEN_COPY));
return fb;
}
if (status === "not-found") {
var nf = make("section", { className: "state-not-found budgets-status", role: "status", "data-state": "not-found" });
nf.appendChild(make("p", null, BUDGETS_NOT_FOUND_COPY));
nf.appendChild(make("a", { href: budgetsHash(new URLSearchParams()), className: "button button-secondary" }, "Back to budgets"));
return nf;
}
if (status === "error") {
var er = make("section", { className: "state-error budgets-status", role: "alert", "data-state": "error" });
er.appendChild(make("p", null, (state.budgetsMessage || "Something went wrong. Retry.") + (state.budgetsRequestId ? " Request ID: " + state.budgetsRequestId : "")));
var retry = make("button", { type: "button", id: "budgets-retry", className: "button" }, "Retry");
retry.addEventListener("click", function () {
state.budgetsKey = null;
state.budgetsStatus = "idle";
state.budgetsFocusId = "budgets-retry";
renderRoute({ focus: false });
});
er.appendChild(retry);
return er;
}
return null;
}

function buildBudgetRow(row, allRows, workspaceId, canEdit) {
var interval = row.interval;
var label = intervalLabel(interval);
var article = make("article", { className: "budget-row", "data-interval": interval });
article.appendChild(make("h2", { className: "budget-interval" }, label));
var limitText = row.limit_micro_usd === null ? "-" : formatMicroUsd(row.limit_micro_usd);
var spentText = row.spent_micro_usd === null ? "-" : formatMicroUsd(row.spent_micro_usd);
var amounts = make("dl", { className: "budget-amounts" });
amounts.appendChild(make("dt", null, "Limit"));
amounts.appendChild(make("dd", { className: "budget-limit" }, limitText));
amounts.appendChild(make("dt", null, "Spent"));
amounts.appendChild(make("dd", { className: "budget-spent" }, spentText));
article.appendChild(amounts);
var limit = row.limit_micro_usd;
var spent = row.spent_micro_usd;
var pct = 0;
var percentText = "-";
if (limit !== null && limit > 0 && spent !== null) {
pct = Math.floor(spent * 100 / limit);
if (pct > 100) pct = 100;
percentText = spent >= limit ? "100%+" : pct + "%";
}
var barAttrs = {
className: "budget-bar",
role: "progressbar",
"aria-label": label + " budget usage",
"aria-valuemin": "0",
"aria-valuetext": spentText + " of " + limitText
};
if (limit !== null) barAttrs["aria-valuemax"] = String(limit);
if (limit !== null && spent !== null) barAttrs["aria-valuenow"] = String(spent > limit ? limit : spent);
else if (limit === null && spent !== null) barAttrs["aria-valuenow"] = String(spent);
var bar = make("div", barAttrs);
if (row.exceeded === true) bar.className = "budget-bar is-exceeded";
var fill = make("div", { className: "budget-bar-fill", "data-percent": String(pct) });
fill.style.width = pct + "%";
bar.appendChild(fill);
article.appendChild(bar);
article.appendChild(make("p", { className: "budget-percent" }, "Usage: " + percentText));
if (row.exceeded === true) {
var chip = make("p", { className: "budget-exceeded" });
chip.appendChild(make("span", { className: "budget-exceeded-symbol", "aria-hidden": "true" }, "!"));
chip.appendChild(make("span", { className: "budget-exceeded-text" }, "Exceeded"));
article.appendChild(chip);
article.appendChild(make("p", { className: "budget-exceeded-note" }, "Workspace " + interval + " budget exceeded. Requests in this workspace are refused with 403 until the limit is raised or the period resets."));
}
var reset = make("p", { className: "budget-reset" });
if (row.period_end === null) {
reset.appendChild(make("span", { className: "budget-reset-label" }, "No reset"));
} else {
var ms = Date.parse(row.period_end);
if (isNaN(ms)) {
reset.appendChild(make("span", { className: "budget-reset-label" }, "-"));
} else {
var utcIso = isoSeconds(ms);
var local = "";
try { local = new Date(ms).toLocaleString(); } catch (err) { local = utcIso; }
reset.appendChild(make("span", { className: "budget-reset-label" }, "Resets "));
reset.appendChild(make("time", { datetime: utcIso, title: utcIso }, local));
}
}
article.appendChild(reset);
var actions = make("div", { className: "budget-actions" });
var editButton = make("button", { type: "button", id: "budget-edit-" + interval, className: "button button-secondary", "aria-label": "Edit " + interval + " budget" }, "Edit");
var removeButton = make("button", { type: "button", id: "budget-remove-" + interval, className: "button button-danger", "aria-label": "Remove " + interval + " budget" }, "Remove");
if (canEdit) {
editButton.addEventListener("click", function () { openBudgetEditDialog(workspaceId, allRows, editButton); });
removeButton.addEventListener("click", function () { openBudgetRemoveDialog(workspaceId, row, allRows, removeButton); });
} else {
editButton.disabled = true;
editButton.setAttribute("aria-disabled", "true");
editButton.setAttribute("aria-describedby", "budgets-edit-reason");
removeButton.disabled = true;
removeButton.setAttribute("aria-disabled", "true");
removeButton.setAttribute("aria-describedby", "budgets-edit-reason");
}
actions.appendChild(editButton);
actions.appendChild(removeButton);
article.appendChild(actions);
return article;
}

function renderBudgets(route, resolved) {
var params = resolved.params;
state.budgetsParams = params;
ensureBudgets(params, false);
var status = state.budgetsStatus;
var data = state.budgetsData;
var rows = data && Array.isArray(data.rows) ? data.rows : null;
var wsId = state.budgetsWorkspace;
var canEdit = canEditBudgets();
var options = budgetsWorkspaceOptions();
var section = make("section", { className: "budgets-view state-" + status, "data-state": status, "data-route-id": "budgets" });
var toolbar = make("div", { className: "budgets-toolbar" });
if (options.length > 1) {
toolbar.appendChild(make("label", { for: "budgets-workspace" }, "Workspace"));
var select = make("select", { id: "budgets-workspace", name: "budgets-workspace" });
options.forEach(function (o) {
select.appendChild(make("option", { value: o.id }, o.label));
});
select.value = wsId || "";
toolbar.appendChild(select);
select.addEventListener("change", function () {
var next = parseWorkspaceId(select.value);
if (!next) return;
state.focusControlId = "budgets-workspace";
var p = new URLSearchParams();
p.set("workspace", next);
if (window.location) window.location.hash = budgetsHash(p);
});
} else if (options.length === 1 && wsId === options[0].id) {
toolbar.appendChild(make("label", { for: "budgets-workspace-fixed" }, "Workspace"));
toolbar.appendChild(make("p", { className: "filter-meta", id: "budgets-workspace-fixed" }, options[0].label));
}
if (status === "ready" || status === "empty") {
var allFour = rows && rows.length >= 4;
var addButton = make("button", { type: "button", id: "budgets-add", className: "button" }, allFour ? "Edit budgets" : "Add budget");
if (canEdit) addButton.addEventListener("click", function () { openBudgetEditDialog(wsId, rows || [], addButton); });
else {
addButton.disabled = true;
addButton.setAttribute("aria-disabled", "true");
addButton.setAttribute("aria-describedby", "budgets-edit-reason");
}
toolbar.appendChild(addButton);
if (!canEdit) toolbar.appendChild(make("p", { id: "budgets-edit-reason", className: "state-hint" }, BUDGETS_REQUIRED_ROLE_COPY));
}
section.appendChild(toolbar);
var notice = budgetsNoticeBlock();
if (notice) section.appendChild(notice);
if ((status === "ready" || status === "empty") && data) {
if (rows && rows.length) section.appendChild(make("p", { className: "filter-meta", id: "budgets-summary" }, rows.length === 1 ? "1 budget configured" : rows.length + " budgets configured"));
var settings = make("div", { className: "budget-settings" });
settings.appendChild(make("p", { id: "budgets-byok", className: "filter-meta" }, "Include BYOK spend: " + (data.includeByokSpend ? "On" : "Off")));
settings.appendChild(make("p", { className: "state-hint" }, BUDGETS_BYOK_NOTE));
section.appendChild(settings);
}
if (status === "ready" && rows && rows.length) {
section.appendChild(make("p", { className: "budget-refusal-note" }, BUDGETS_REFUSAL_NOTE));
var list = make("div", { className: "budget-rows" });
rows.forEach(function (row) { list.appendChild(buildBudgetRow(row, rows, wsId, canEdit)); });
section.appendChild(list);
} else {
var block = buildBudgetsStatusBlock(status);
if (block) section.appendChild(block);
}
return section;
}

function budgetDraftFromRows(rows) {
var draft = { daily: "", weekly: "", monthly: "", lifetime: "" };
(rows || []).forEach(function (row) {
if (row && Object.prototype.hasOwnProperty.call(draft, row.interval) && row.limit_micro_usd !== null && row.limit_micro_usd !== undefined) {
draft[row.interval] = microToUsdInput(row.limit_micro_usd);
}
});
return draft;
}

function budgetsCurrentSet(rows) {
var out = [];
(rows || []).forEach(function (row) {
if (row && row.limit_micro_usd !== null && row.limit_micro_usd !== undefined) out.push({ interval: row.interval, limit_micro_usd: row.limit_micro_usd });
});
return orderBudgetSet(out);
}

function budgetsWrite(workspaceId, set, options) {
var opts = options || {};
var dialog = opts.dialog || null;
var errorNode = opts.errorNode || null;
var busy = opts.busyButton || null;
var body = { budgets: orderBudgetSet(set || []).map(function (item) { return { interval: item.interval, limit_micro_usd: item.limit_micro_usd }; }) };
if (busy) { busy.disabled = true; busy.setAttribute("aria-disabled", "true"); }
function fail(message, focusAlert) {
if (busy) { busy.disabled = false; busy.removeAttribute("aria-disabled"); }
if (errorNode) {
setNodeText(errorNode, message);
if (focusAlert && typeof errorNode.focus === "function") errorNode.focus();
} else {
state.budgetsNotice = message;
renderRoute({ focus: false });
}
}
request("PUT", budgetsPath(workspaceId), { csrf: true, body: body }).then(function (res) {
if (res.ok && res.body && Array.isArray(res.body.budgets)) {
if (dialog) closeDialog(dialog);
state.budgetsNotice = opts.notice || BUDGETS_SAVED_COPY;
state.budgetsAnnounce = opts.notice || BUDGETS_SAVED_COPY;
state.budgetsKeepAnnounce = true;
state.budgetsFocusId = opts.triggerId || null;
state.budgetsKey = null;
state.budgetsStatus = "idle";
state.budgetsData = null;
renderRoute({ focus: false });
return;
}
if (applyBudgetsCommonFailure(res)) {
if (dialog) closeDialog(dialog);
return;
}
if (res.status === 403) {
if (dialog) closeDialog(dialog);
state.budgetsStatus = "forbidden";
state.budgetsMessage = BUDGETS_FORBIDDEN_COPY;
state.budgetsData = null;
state.budgetsKey = budgetsPath(workspaceId);
renderRoute({ focus: false });
return;
}
if (res.status === 404) {
if (dialog) closeDialog(dialog);
state.budgetsStatus = "not-found";
state.budgetsMessage = BUDGETS_NOT_FOUND_COPY;
state.budgetsData = null;
state.budgetsKey = budgetsPath(workspaceId);
renderRoute({ focus: false });
return;
}
var failEnvelope = budgetsFailure(res);
var copy;
if (res.status === 422) copy = failEnvelope.message || "Check the fields and try again.";
else if (res.status === 429) copy = "Too many requests. Try again later.";
else copy = "Something went wrong. Retry." + (res.requestId ? " Request ID: " + res.requestId : "");
fail(copy, res.status === 422);
}).catch(function () {
fail("Something went wrong. Retry.", false);
});
}

function openBudgetEditDialog(workspaceId, current, trigger) {
var dialog = document.getElementById("budget-edit-dialog");
if (!dialog || !workspaceId) return;
clear(dialog);
dialog.removeAttribute("aria-labelledby");
dialog.removeAttribute("aria-describedby");
var rows = Array.isArray(current) ? current : [];
var titleText = rows.length ? "Edit workspace budgets" : "Add workspace budget";
var title = make("h2", { id: "budget-edit-title" }, titleText);
dialog.appendChild(title);
dialog.setAttribute("aria-labelledby", "budget-edit-title");
var desc = make("p", { id: "budget-edit-desc", className: "state-hint" }, "Set a USD spend limit for each interval you want to cap on this workspace.");
dialog.appendChild(desc);
dialog.setAttribute("aria-describedby", "budget-edit-desc");
var form = make("form", { id: "budget-edit-form", novalidate: true, className: "budget-form" });
var defs = [["daily", "Daily limit (USD)"], ["weekly", "Weekly limit (USD)"], ["monthly", "Monthly limit (USD)"], ["lifetime", "Lifetime limit (USD)"]];
var draft = budgetDraftFromRows(rows);
var fields = {};
defs.forEach(function (def) {
var interval = def[0];
var wrap = make("div", { className: "field" });
wrap.appendChild(make("label", { for: "budget-" + interval }, def[1]));
var input = make("input", { id: "budget-" + interval, name: "budget-" + interval, type: "text", inputmode: "decimal", autocomplete: "off", "aria-describedby": "budget-edit-hint" });
input.value = draft[interval];
wrap.appendChild(input);
form.appendChild(wrap);
fields[interval] = input;
});
form.appendChild(make("p", { id: "budget-edit-hint", className: "state-hint" }, BUDGETS_EDIT_HINT));
var errorNode = make("p", { id: "budget-edit-error", role: "alert", className: "state-error-text", tabindex: "-1" });
form.appendChild(errorNode);
var saveButton = make("button", { type: "submit", id: "budget-save", className: "button" }, "Save budgets");
var cancelButton = make("button", { type: "button", id: "budget-edit-cancel", className: "button button-secondary" }, "Cancel");
form.appendChild(saveButton);
form.appendChild(cancelButton);
dialog.appendChild(form);
var currentSet = budgetsCurrentSet(rows);
function readDraft() {
var raw = {};
Object.keys(fields).forEach(function (interval) { raw[interval] = String(fields[interval].value || "").trim(); });
return validateBudgetDraft(raw);
}
function refresh(showEmpty) {
var result = readDraft();
if (!result.ok) {
if (result.code === "empty" && showEmpty === false) setNodeText(errorNode, "");
else setNodeText(errorNode, result.error);
} else {
setNodeText(errorNode, "");
}
var unchanged = result.ok && sameBudgetSet(result.set, currentSet);
saveButton.disabled = !result.ok || unchanged;
if (saveButton.disabled) saveButton.setAttribute("aria-disabled", "true");
else saveButton.removeAttribute("aria-disabled");
}
Object.keys(fields).forEach(function (interval) {
fields[interval].addEventListener("input", function () { refresh(true); });
});
cancelButton.addEventListener("click", function () { closeDialog(dialog); });
form.addEventListener("submit", function (event) {
event.preventDefault();
var result = readDraft();
if (!result.ok) {
refresh(true);
if (typeof errorNode.focus === "function") errorNode.focus();
return;
}
if (sameBudgetSet(result.set, currentSet)) return;
setNodeText(errorNode, "");
budgetsWrite(workspaceId, result.set, { dialog: dialog, errorNode: errorNode, busyButton: saveButton, notice: BUDGETS_SAVED_COPY, triggerId: trigger && trigger.id ? trigger.id : null });
});
refresh(false);
openDialog(dialog, trigger);
}

function openBudgetRemoveDialog(workspaceId, row, current, trigger) {
var dialog = document.getElementById("budget-remove-dialog");
if (!dialog || !workspaceId || !row) return;
clear(dialog);
dialog.removeAttribute("aria-labelledby");
dialog.removeAttribute("aria-describedby");
var rows = Array.isArray(current) ? current : [];
var interval = row.interval;
var title = make("h2", { id: "budget-remove-title" }, "Remove workspace budget");
dialog.appendChild(title);
dialog.setAttribute("aria-labelledby", "budget-remove-title");
var limitText = row.limit_micro_usd === null || row.limit_micro_usd === undefined ? "-" : formatMicroUsd(row.limit_micro_usd);
var desc = make("p", { id: "budget-remove-desc" }, "Remove the " + String(interval) + " workspace budget (" + limitText + ")? Requests will no longer be checked against this limit.");
dialog.appendChild(desc);
dialog.setAttribute("aria-describedby", "budget-remove-desc");
var errorNode = make("p", { id: "budget-remove-error", role: "alert", className: "state-error-text", tabindex: "-1" });
dialog.appendChild(errorNode);
var confirmButton = make("button", { type: "button", id: "budget-remove-confirm", className: "button button-danger" }, "Remove budget");
var cancelButton = make("button", { type: "button", id: "budget-remove-cancel", className: "button button-secondary" }, "Cancel");
dialog.appendChild(confirmButton);
dialog.appendChild(cancelButton);
cancelButton.addEventListener("click", function () { closeDialog(dialog); });
confirmButton.addEventListener("click", function () {
var remaining = [];
rows.forEach(function (r) {
if (r && r.interval !== interval && r.limit_micro_usd !== null && r.limit_micro_usd !== undefined) remaining.push({ interval: r.interval, limit_micro_usd: r.limit_micro_usd });
});
setNodeText(errorNode, "");
budgetsWrite(workspaceId, orderBudgetSet(remaining), { dialog: dialog, errorNode: errorNode, busyButton: confirmButton, notice: BUDGETS_REMOVED_COPY, triggerId: trigger && trigger.id ? trigger.id : null });
});
openDialog(dialog, trigger);
}

window.Compass = {
registry: registry,
state: state,
resolve: resolveRoute,
render: renderRoute,
trapFocus: trapFocus,
openDialog: openDialog,
closeDialog: closeDialog,
parseErrorEnvelope: parseErrorEnvelope,
loginBody: loginBody,
acceptBody: acceptBody,
safeReturnHash: safeReturnHash,
scopeChoicesFrom: scopeChoicesFrom,
invitationCopy: invitationCopy,
errorCopy: errorCopy,
activityContract: activityContract,
normalizeActivityFilters: normalizeActivityFilters,
buildActivityQuery: buildActivityQuery,
activityPath: activityPath,
exportPath: exportPath,
activityHash: activityHash,
overviewHash: overviewHash,
sourceLabel: sourceLabel,
formatMetricValue: formatMetricValue,
exportAllowedForRoles: exportAllowedForRoles,
extractActivityRows: extractActivityRows,
defaultRange: defaultRange,
effectiveParams: effectiveParams,
currentRangePreset: currentRangePreset,
rowTraceRef: rowTraceRef,
isoSeconds: isoSeconds,
keysContract: keysContract,
keysPath: keysPath,
keysQuery: keysQuery,
keysListQuery: keysListQuery,
keysHash: keysHash,
keyDetailHash: keyDetailHash,
parseKeyId: parseKeyId,
keyCan: keyCan,
keyStatusOf: keyStatusOf,
allowlistSummary: allowlistSummary,
rateLimitSummary: rateLimitSummary,
budgetSummary: budgetSummary,
oneTimeSecretFrom: oneTimeSecretFrom,
splitKeyTokens: splitKeyTokens,
budgetsContract: budgetsContract,
budgetsPath: budgetsPath,
budgetsHash: budgetsHash,
budgetsQuery: budgetsQuery,
parseWorkspaceId: parseWorkspaceId,
formatMicroUsd: formatMicroUsd,
usdInputToMicro: usdInputToMicro,
microToUsdInput: microToUsdInput,
intervalLabel: intervalLabel,
validateBudgetDraft: validateBudgetDraft,
sameBudgetSet: sameBudgetSet,
budgetsRoles: budgetsRoles,
canEditBudgets: canEditBudgets,
boot: boot
};

init();
})();
