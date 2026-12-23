(function () {
"use strict";

var DEFAULT_REGISTRY = {
version: 1,
base: "/portal/",
default: "overview",
queryKeys: ["from", "to", "tz", "model", "provider", "key", "member", "status", "group", "metric", "rollup", "tab"],
activityTabs: ["overview", "trends", "explore"],
routes: []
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
requestId: null
};

function allowedQueryKeys() {
return Array.isArray(registry.queryKeys) ? registry.queryKeys : [];
}

function allowedTabs() {
return Array.isArray(registry.activityTabs) ? registry.activityTabs : ["overview", "trends", "explore"];
}

function filterParams(rawQuery, routeId) {
var allowed = allowedQueryKeys();
var params = new URLSearchParams();
var source = new URLSearchParams(rawQuery || "");
allowed.forEach(function (key) {
if (!source.has(key)) return;
if (key === "tab") return;
source.getAll(key).forEach(function (value) { params.append(key, value); });
});
if (routeId === "activity") {
var requested = source.get("tab") || "overview";
if (allowedTabs().indexOf(requested) === -1) requested = "overview";
params.set("tab", requested);
}
return params;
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
if (!route) route = routeById["not-found"] || { id: "not-found", title: "Page not found", state: "not-found", slice: "C-WP-01", roles: [] };

var params = filterParams(query, route.id);
return { route: route, params: params, path: path };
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
if (text !== undefined && text !== null) el.textContent = String(text);
return el;
}

function clear(node) {
while (node && node.firstChild) node.removeChild(node.firstChild);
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

function renderRoute(options) {
var opts = options || {};
var resolved = resolveRoute();
var route = resolved.route;
var titleNode = document.getElementById("page-title");
var view = document.getElementById("route-view");
var announcer = document.getElementById("route-announcer");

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
else if (state.status === "signed_in") view.appendChild(renderDisabled(route));
else view.appendChild(renderSignedOutPrompt(route));
}
setNavCurrent(route.id);

if (announcer) {
if (state.status === "booting") announcer.textContent = "Loading";
else if (state.status === "disabled") announcer.textContent = route.title + " \u2014 customer console is not enabled";
else if (state.status === "error") announcer.textContent = "Something went wrong";
else if (route.id === "not-found") announcer.textContent = "Page not found";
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
window.addEventListener("hashchange", function () { renderRoute({ focus: true }); });
document.addEventListener("keydown", function (event) {
if (event.key === "Escape") {
var listbox = document.getElementById("scope-listbox");
if (listbox && !listbox.hidden) { closeScopeList(true); return; }
}
var dialog = document.querySelector('[role="dialog"][aria-modal="true"]:not([hidden])');
if (dialog) {
if (event.key === "Escape") closeDialog(dialog);
else trapFocus(event, dialog);
}
});
renderRoute({ focus: false });
boot();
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
boot: boot
};

init();
})();
