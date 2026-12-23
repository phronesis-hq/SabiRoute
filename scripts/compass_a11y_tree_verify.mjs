#!/usr/bin/env node
/**
 * C-WP-01 — customer webapp foundation accessibility-tree verification.
 *
 * WHAT THIS PROVES
 * The static customer shell exposes the required landmarks, names, states and
 * route behavior through the browser accessibility tree and DOM, with no
 * network calls to /admin or external origins and no fabricated data.
 *
 * WHAT THIS DOES NOT PROVE
 * It is not a human screen-reader pass. It proves the C-WP-02 customer auth,
 * invitation and scope-switcher states that are reachable without credentials;
 * signed-in checks (scope switcher, session panel) run only when the caller
 * supplies COMPASS_A11Y_LOGIN_EMAIL and COMPASS_A11Y_LOGIN_PASSWORD, and the
 * invitation-found check only when COMPASS_A11Y_INVITATION_TOKEN is supplied.
 * Credentials are read from the environment, never from this script.
 *
 * USAGE
 * node scripts/compass_a11y_tree_verify.mjs \
 *   [--url http://127.0.0.1:8099/portal/] [--out <path>] [--shots-dir <dir>]
 *
 * Exit status: 0 all checks passed, 1 at least one failed, 2 setup error.
 */

import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";

const CHROME =
  process.env.COMPASS_CHROME ||
  process.env.PHASE15_CHROME ||
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const DEFAULT_URL = "http://127.0.0.1:8099/portal/";

function parseArgs(argv) {
  const out = { url: DEFAULT_URL, outPath: null, shotsDir: null };
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === "--url") out.url = argv[++i];
    else if (argv[i] === "--out") out.outPath = argv[++i];
    else if (argv[i] === "--shots-dir") out.shotsDir = argv[++i];
  }
  return out;
}

class CDP {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id !== undefined) {
        const p = this.pending.get(msg.id);
        if (!p) return;
        this.pending.delete(msg.id);
        if (msg.error) p.reject(new Error(msg.method + ": " + msg.error.message));
        else p.resolve(msg.result);
        return;
      }
      const list = this.listeners.get(msg.method);
      if (list) for (const fn of list) fn(msg.params, msg.sessionId);
    });
  }

  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((resolve, reject) => {
      ws.addEventListener("open", resolve, { once: true });
      ws.addEventListener("error", () => reject(new Error("CDP socket failed")), { once: true });
    });
    return new CDP(ws);
  }

  send(method, params = {}, sessionId) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify(payload));
    });
  }

  on(method, fn) {
    const list = this.listeners.get(method) || [];
    list.push(fn);
    this.listeners.set(method, list);
  }

  once(method) {
    return new Promise((resolve) => {
      const fn = (params) => {
        const list = this.listeners.get(method) || [];
        this.listeners.set(method, list.filter((f) => f !== fn));
        resolve(params);
      };
      this.on(method, fn);
    });
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function evaluate(cdp, sessionId, expression) {
  const res = await cdp.send(
    "Runtime.evaluate",
    { expression, returnByValue: true, awaitPromise: true },
    sessionId,
  );
  if (res.exceptionDetails) {
    throw new Error("Runtime.evaluate failed: " + JSON.stringify(res.exceptionDetails));
  }
  return res.result.value;
}

const PAGE_AUDIT = String.raw`(() => {
  const doc = document;
  const out = {};
  const allIds = [...doc.querySelectorAll("[id]")].map((e) => e.id);
  out.duplicateIds = [...new Set(allIds.filter((id, i) => allIds.indexOf(id) !== i))];

  const IDREF_ATTRS = ["aria-labelledby", "aria-describedby", "aria-controls", "aria-activedescendant", "aria-owns", "aria-details"];
  out.missingIdrefs = [];
  for (const attr of IDREF_ATTRS) {
    for (const el of doc.querySelectorAll("[" + attr + "]")) {
      const raw = (el.getAttribute(attr) || "").trim();
      if (!raw) continue;
      for (const id of raw.split(/\s+/)) {
        if (!doc.getElementById(id)) out.missingIdrefs.push({ attr, id, tag: el.tagName.toLowerCase() });
      }
    }
  }

  const FOCUSABLE = 'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])';
  out.focusableHidden = [];
  for (const host of doc.querySelectorAll('[aria-hidden="true"]')) {
    const hidden = [...host.querySelectorAll(FOCUSABLE)];
    if (hidden.length) out.focusableHidden.push({ tag: host.tagName.toLowerCase(), contained: hidden.length });
    if (host.matches && host.matches(FOCUSABLE)) out.focusableHidden.push({ tag: host.tagName.toLowerCase(), contained: 1, self: true });
  }

  const nameOf = (el) => {
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return aria.trim();
    const labelled = el.getAttribute("aria-labelledby");
    if (labelled) {
      const text = labelled.split(/\s+/).map((id) => {
        const n = doc.getElementById(id);
        return n ? (n.textContent || "").trim() : "";
      }).join(" ").trim();
      if (text) return text;
    }
    if (el.id) {
      const label = doc.querySelector('label[for="' + el.id + '"]');
      if (label && (label.textContent || "").trim()) return label.textContent.trim();
    }
    const title = el.getAttribute("title");
    if (title && title.trim()) return title.trim();
    return (el.textContent || "").trim();
  };

  const visible = (el) => {
    const s = getComputedStyle(el);
    return s.display !== "none" && s.visibility !== "hidden" && el.getClientRects().length > 0;
  };

  out.interactive = [...doc.querySelectorAll(FOCUSABLE)].filter(visible).map((el) => ({
    tag: el.tagName.toLowerCase(),
    id: el.id || "",
    type: el.getAttribute("type") || "",
    name: nameOf(el),
    disabled: Boolean(el.disabled),
    ariaDisabled: el.getAttribute("aria-disabled") || "",
  }));

  out.landmarks = {
    banner: Boolean(doc.querySelector('header[role="banner"], body > header')),
    navigation: Boolean(doc.querySelector('nav[aria-label]')),
    main: Boolean(doc.querySelector('main#main-content')),
    contentinfo: Boolean(doc.querySelector('footer[role="contentinfo"]')),
  };
  out.h1s = [...doc.querySelectorAll("h1")].map((h) => (h.textContent || "").trim());
  out.skipLink = (() => {
    const a = doc.querySelector("a.skip-link");
    if (!a) return null;
    const href = a.getAttribute("href") || "";
    return { text: (a.textContent || "").trim(), href, targetExists: href.startsWith("#") && Boolean(doc.getElementById(href.slice(1))) };
  })();
  out.navCurrent = [...doc.querySelectorAll('#primary-nav a.nav-link[aria-current="page"]')].map((a) => (a.textContent || "").trim());
  out.navLinks = [...doc.querySelectorAll("#primary-nav a")].map((a) => ({ text: (a.textContent || "").trim(), href: a.getAttribute("href") || "", name: nameOf(a) }));
  out.liveRegions = [...doc.querySelectorAll('[role="status"], [aria-live]')].map((el) => ({
    id: el.id || "",
    role: el.getAttribute("role") || "",
    live: el.getAttribute("aria-live") || "",
    atomic: el.getAttribute("aria-atomic") || "",
  }));
  const view = doc.getElementById("route-view");
  out.routeId = view ? view.getAttribute("data-route-id") : null;
  out.pageTitle = (doc.getElementById("page-title") || {}).textContent || "";
  out.disabledState = (() => {
    const el = doc.querySelector(".state-disabled");
    return el ? { text: (el.textContent || "").trim(), role: el.getAttribute("role") || "" } : null;
  })();
  out.metricValues = [...doc.querySelectorAll(".metric-value")].map((e) => (e.textContent || "").trim());
  out.auth = (() => {
    const shell = doc.querySelector(".auth-shell");
    if (!shell) return null;
    const forms = [...shell.querySelectorAll("form")];
    const submits = [...shell.querySelectorAll('button[type="submit"], input[type="submit"]')];
    return {
      text: (shell.textContent || "").trim(),
      forms: forms.length,
      actionForms: forms.filter((f) => f.hasAttribute("action")).length,
      enabledSubmits: submits.filter((b) => !b.disabled).length,
      inputs: [...shell.querySelectorAll("input")].map((i) => ({ id: i.id, type: i.getAttribute("type") || "", disabled: Boolean(i.disabled), name: nameOf(i) })),
    };
  })();
out.alerts = [...doc.querySelectorAll('[role="alert"]')].filter(visible).map((el) => ({ id: el.id || "", live: el.getAttribute("aria-live") || "", text: (el.textContent || "").trim() }));
out.activeElementId = doc.activeElement && doc.activeElement.id ? doc.activeElement.id : "";
out.scopeSwitcher = (() => {
  const b = doc.getElementById("scope-switcher");
  const l = doc.getElementById("scope-listbox");
  if (!b) return null;
  return {
    hidden: Boolean(b.hidden),
    haspopup: b.getAttribute("aria-haspopup") || "",
    expanded: b.getAttribute("aria-expanded") || "",
    controls: b.getAttribute("aria-controls") || "",
    controlsExists: Boolean(l && b.getAttribute("aria-controls") === "scope-listbox"),
    text: (b.textContent || "").trim(),
    listHidden: l ? Boolean(l.hidden) : true,
    options: l ? [...l.querySelectorAll('[role="option"]')].map((o) => ({ text: (o.textContent || "").trim(), selected: o.getAttribute("aria-selected") || "", disabled: o.getAttribute("aria-disabled") || "" })) : [],
  };
})();
out.invitation = (() => {
  const view = doc.getElementById("route-view");
  if (!view) return null;
  const meta = view.querySelector(".invitation-meta");
  return {
    hash: location.hash,
    href: location.href,
    hasTokenInput: Boolean(view.querySelector('input[id="invitation-token"]')),
    tokenInUrl: /token=/i.test(location.href),
    hasMeta: Boolean(meta),
    metaText: meta ? (meta.textContent || "").trim() : "",
    text: (view.textContent || "").trim(),
  };
})();
out.copy = (doc.getElementById("route-view") || {}).textContent || "";
const reg = doc.getElementById("compass-route-registry");
  out.registry = reg ? JSON.parse(reg.textContent || "{}") : null;
  out.title = document.title;
  out.lang = doc.documentElement.getAttribute("lang") || "";
  out.cloudAccount = doc.documentElement.getAttribute("data-cloud-account") || "";
  return out;
})()`;

async function main() {
  const args = parseArgs(process.argv);
  if (!existsSync(CHROME)) {
    console.error("setup error: Chrome not found at " + CHROME);
    return 2;
  }

  const profile = mkdtempSync(join(tmpdir(), "compass-a11y-"));
  const chrome = spawn(
    CHROME,
    [
      "--headless=new",
      "--remote-debugging-port=0",
      "--user-data-dir=" + profile,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-gpu",
      "--hide-scrollbars",
      "--window-size=1440,900",
      "about:blank",
    ],
    { stdio: "ignore" },
  );

  const results = [];
  const record = (id, title, ok, detail) => {
    results.push({ id, title, ok: Boolean(ok), detail });
    console.log(`${ok ? "PASS" : "FAIL"} ${id} ${title}`);
    if (!ok && detail) console.log(" " + JSON.stringify(detail));
  };

  let cdp = null;
  let sessionId = null;
  const requests = [];

  try {
    const portFile = join(profile, "DevToolsActivePort");
    const deadline = Date.now() + 15000;
    while (!existsSync(portFile) && Date.now() < deadline) await sleep(100);
    if (!existsSync(portFile)) throw new Error("Chrome did not expose a devtools port");
    const port = readFileSync(portFile, "utf8").split("\n")[0].trim();
    const version = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
    cdp = await CDP.connect(version.webSocketDebuggerUrl);
    const target = await cdp.send("Target.createTarget", { url: "about:blank" });
    const attached = await cdp.send("Target.attachToTarget", { targetId: target.targetId, flatten: true });
    sessionId = attached.sessionId;

    await cdp.send("Page.enable", {}, sessionId);
    await cdp.send("Runtime.enable", {}, sessionId);
    await cdp.send("Network.enable", {}, sessionId);
    await cdp.send("DOM.enable", {}, sessionId);
    await cdp.send("Accessibility.enable", {}, sessionId);
    const keyRequests = [];
    const budgetRequests = [];
    let keySecretSeen = false;
    const captureBody = async (requestId) => {
      try {
        const body = await cdp.send("Network.getResponseBody", { requestId }, sessionId);
        const text = String((body && body.body) || "");
        let parsed = null;
        try { parsed = JSON.parse(text); } catch { /* not JSON */ }
        if (parsed && typeof parsed === "object" && typeof parsed.api_key === "string") keySecretSeen = true;
        return text.length;
      } catch {
        return 0;
      }
    };
    cdp.on("Network.requestWillBeSent", (params) => {
      if (!params || !params.request || !params.request.url) return;
      requests.push(params.request.url);
      try {
        const u = new URL(params.request.url);
        if (u.origin === new URL(args.url).origin && (u.pathname === "/admin/api-keys" || u.pathname.startsWith("/admin/api-keys/"))) {
          keyRequests.push({ id: params.requestId, method: params.request.method, path: u.pathname, query: u.search });
        }
        if (u.origin === new URL(args.url).origin && /^\/admin\/workspaces\/[A-Za-z0-9_-]{1,64}\/budgets$/.test(u.pathname)) {
          budgetRequests.push({ id: params.requestId, method: params.request.method, path: u.pathname, postData: typeof params.request.postData === "string" ? params.request.postData : "" });
        }
      } catch { /* ignore */ }
    });
    cdp.on("Network.responseReceived", (params) => {
      const req = params && params.requestId && (keyRequests.find((r) => r.id === params.requestId) || budgetRequests.find((r) => r.id === params.requestId));
      if (req) {
        req.status = params.response.status;
        req.mime = params.response.mimeType;
      }
    });
    cdp.on("Network.loadingFinished", (params) => {
      const req = params && params.requestId && keyRequests.find((r) => r.id === params.requestId);
      if (req) captureBody(params.requestId).then((n) => { req.bodyBytes = n; });
    });

    const loaded = cdp.once("Page.loadEventFired");
    await cdp.send("Page.navigate", { url: args.url }, sessionId);
    await Promise.race([loaded, sleep(5000)]);
    await sleep(300);

    const base = args.url.replace(/#.*$/, "");
    const baseOrigin = new URL(base).origin;
    const setHash = async (hash) => {
      await evaluate(cdp, sessionId, `location.hash = ${JSON.stringify(hash)}; true`);
      await sleep(90);
 if (hash === "#/sign-in" || hash === "#/invitations/accept") { await sleep(700); }
    };
const audit = () => evaluate(cdp, sessionId, PAGE_AUDIT);
const waitFor = async (expression, timeoutMs = 4000) => {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    const value = await evaluate(cdp, sessionId, expression).catch(() => null);
    if (value) return value;
    await sleep(75);
  }
  return null;
};
const waitSettled = () => waitFor('(() => { const v = document.getElementById("route-view"); return Boolean(v && v.getAttribute("data-route-id") && !v.querySelector(".state-loading")); })()');

    let a = await audit();
    const ax = await cdp.send("Accessibility.getFullAXTree", {}, sessionId);
    const axRoles = (ax.nodes || []).map((n) => n.role && n.role.value).filter(Boolean);

    record(
      "C01",
      "document has a title and lang=en",
      Boolean(a.title && a.title.includes("SabiRoute") && a.lang === "en"),
      { title: a.title, lang: a.lang },
    );

    record(
      "C02",
      "banner, navigation, main and contentinfo landmarks are exposed",
      a.landmarks.banner && a.landmarks.navigation && a.landmarks.main && a.landmarks.contentinfo &&
        ["banner", "navigation", "main", "contentinfo"].every((role) => axRoles.includes(role)),
      { landmarks: a.landmarks, axRoles: ["banner", "navigation", "main", "contentinfo"].filter((r) => axRoles.includes(r)) },
    );

    record(
      "C03",
      "skip link names and targets #main-content",
      Boolean(a.skipLink && /skip to main content/i.test(a.skipLink.text) && a.skipLink.href === "#main-content" && a.skipLink.targetExists),
      a.skipLink,
    );

    record(
      "C04",
      "primary navigation has named links and one aria-current page",
      a.navLinks.length === 10 && a.navLinks.every((l) => l.name && l.href.startsWith("#/")) && a.navCurrent.length === 1 && a.navCurrent[0] === "Overview",
      { navLinks: a.navLinks.length, navCurrent: a.navCurrent },
    );

    const announcer = a.liveRegions.find((r) => r.id === "route-announcer");
    record(
      "C05",
      "one h1 and a polite atomic route announcer exist",
      a.h1s.length === 1 && a.h1s[0].length > 0 && Boolean(announcer) && announcer.role === "status" && announcer.live === "polite" && announcer.atomic === "true",
      { h1s: a.h1s, announcer },
    );

    const registry = a.registry || { routes: [] };
    const routeFailures = [];
    for (const route of registry.routes || []) {
      let hash = route.hash || "#/overview";
      if (route.id === "key-detail") hash = "#/keys/demo-key";
      if (route.id === "activity") hash = "#/activity?tab=trends";
      await setHash(hash);
      const state = await evaluate(
        cdp,
        sessionId,
        `(() => { const v = document.getElementById("route-view"); return { id: v && v.getAttribute("data-route-id"), title: (document.getElementById("page-title") || {}).textContent || "", text: (v && v.textContent || "").trim() }; })()`,
      );
      if (state.id !== route.id || !state.title.trim() || !state.text) routeFailures.push({ route: route.id, hash, state });
    }
    await setHash("#/does-not-exist");
    const unknown = await evaluate(cdp, sessionId, `document.getElementById("route-view").getAttribute("data-route-id")`);
    record(
      "C06",
      "all 23 registry routes resolve and unknown hash is neutral not-found",
      (registry.routes || []).length === 23 && routeFailures.length === 0 && unknown === "not-found",
      { routeCount: (registry.routes || []).length, routeFailures, unknown },
    );

await waitSettled();
await setHash("#/overview");
a = await audit();
const honestOverview = (a.disabledState && a.disabledState.role === "status" && /Customer console is not enabled/.test(a.disabledState.text) && !/\b0\b/.test(a.disabledState.text)) ||
/Sign in to view this page/.test(a.copy || "");
record(
  "C07",
  "overview shows an honest disabled or signed-out state and fabricates no metric value",
  honestOverview && a.metricValues.length === 0,
  { disabledState: a.disabledState, metricValues: a.metricValues },
);

const authFailures = [];
for (const routeId of ["sign-in", "sign-up", "invitation-accept"]) {
  await setHash("#/" + (routeId === "invitation-accept" ? "invitations/accept" : routeId));
  await sleep(150);
  const authAudit = await audit();
  const disabledOk = Boolean(authAudit.disabledState) && /Customer console is not enabled/.test(authAudit.disabledState.text);
  let liveOk = false;
  if (authAudit.auth) {
    if (routeId === "sign-up") {
      liveOk = authAudit.auth.forms === 0 && authAudit.auth.enabledSubmits === 0 && /Sign-up is not available yet\. Ask an organisation owner or admin for an invitation\./.test(authAudit.auth.text);
    } else {
      liveOk = authAudit.auth.forms === 1 && authAudit.auth.actionForms === 0 && authAudit.auth.inputs.length > 0 && authAudit.auth.inputs.every((i) => i.name && !i.disabled);
    }
  }
  if (!disabledOk && !liveOk) authFailures.push({ routeId, auth: authAudit.auth, disabled: authAudit.disabledState });
}
record(
  "C08",
  "auth routes render the live named forms or the honest disabled/unavailable pages, never an action form",
  authFailures.length === 0,
  { authFailures },
);

    await setHash("#/overview");
    a = await audit();
    const unnamed = a.interactive.filter((c) => !c.name);
    record(
      "C09",
      "all visible interactive controls have accessible names",
      a.interactive.length > 0 && unnamed.length === 0,
      { interactive: a.interactive.length, unnamed },
    );

    record(
      "C10",
      "no broken IDREFs, duplicate ids or focusable aria-hidden content",
      a.missingIdrefs.length === 0 && a.duplicateIds.length === 0 && a.focusableHidden.length === 0,
      { missingIdrefs: a.missingIdrefs, duplicateIds: a.duplicateIds, focusableHidden: a.focusableHidden },
    );

    await cdp.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true }, sessionId);
    await setHash("#/overview");
    await sleep(120);
    const mobileBefore = await evaluate(
      cdp,
      sessionId,
      `(() => { const t = document.getElementById("nav-toggle"); const n = document.getElementById("primary-nav"); return { toggleVisible: Boolean(t && t.getClientRects().length), expanded: t && t.getAttribute("aria-expanded"), navDisplay: n ? getComputedStyle(n).display : "" }; })()`,
    );
    await evaluate(cdp, sessionId, `document.getElementById("nav-toggle").click(); true`);
    await sleep(80);
    const mobileOpen = await evaluate(
      cdp,
      sessionId,
      `(() => { const t = document.getElementById("nav-toggle"); const n = document.getElementById("primary-nav"); return { expanded: t && t.getAttribute("aria-expanded"), navDisplay: n ? getComputedStyle(n).display : "" }; })()`,
    );
    await evaluate(cdp, sessionId, `document.getElementById("primary-nav").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); true`);
    await sleep(80);
    const mobileClosed = await evaluate(
      cdp,
      sessionId,
      `(() => { const t = document.getElementById("nav-toggle"); const n = document.getElementById("primary-nav"); return { expanded: t && t.getAttribute("aria-expanded"), navDisplay: n ? getComputedStyle(n).display : "", focusId: document.activeElement && document.activeElement.id }; })()`,
    );
    await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }, sessionId);
    record(
      "C11",
      "mobile 390px nav disclosure toggles, closes on Escape and restores focus",
      mobileBefore.toggleVisible && mobileBefore.expanded === "false" && mobileBefore.navDisplay === "none" &&
        mobileOpen.expanded === "true" && mobileOpen.navDisplay !== "none" &&
        mobileClosed.expanded === "false" && mobileClosed.navDisplay === "none" && mobileClosed.focusId === "nav-toggle",
      { mobileBefore, mobileOpen, mobileClosed },
    );

const ALLOWED_ADMIN = [
  /^\/admin\/auth\/login$/,
  /^\/admin\/auth\/logout$/,
  /^\/admin\/auth\/me$/,
  /^\/admin\/auth\/sessions$/,
  /^\/admin\/auth\/sessions\/[^/]+$/,
  /^\/admin\/auth\/invitations\/accept$/,
  /^\/admin\/auth\/invitations\/[^/]+$/,
  /^\/admin\/org\/workspaces$/,
  /^\/admin\/org\/workspaces\/[^/]+$/,
  /^\/admin\/activity\/overview$/,
  /^\/admin\/activity\/trends$/,
  /^\/admin\/activity\/explore$/,
  /^\/admin\/activity\/export$/,
  /^\/admin\/api-keys$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}\/rotate$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}\/revoke$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}\/rate-limit$/,
  /^\/admin\/api-keys\/[A-Za-z0-9_-]{1,64}\/budget$/,
  // C-WP-05: accepted S3 workspace-budget routes only (GET and PUT; the same
  // path pattern is checked by method in C25-C28).
  /^\/admin\/workspaces\/[A-Za-z0-9_-]{1,64}\/budgets$/,
];
// C-WP-04: accepted S2 tenant key routes only. The operator-only reconcile-lineage
// route, PATCH, /v1 and /app remain refused by omission above.
const badRequests = requests.filter((url) => {
  try {
    const u = new URL(url);
    if (u.origin !== baseOrigin) return true;
    if (u.pathname.includes("/v1") || u.pathname.startsWith("/app")) return true;
    if (u.pathname.startsWith("/admin")) return !ALLOWED_ADMIN.some((rx) => rx.test(u.pathname));
    return false;
  } catch {
    return true;
  }
});
record(
  "C12",
  "only the accepted S1 relative paths are requested; no /v1, /app, other /admin or external request",
  badRequests.length === 0,
  { requestCount: requests.length, badRequests },
);

const loginEmail = process.env.COMPASS_A11Y_LOGIN_EMAIL || "";
const loginPassword = process.env.COMPASS_A11Y_LOGIN_PASSWORD || "";
const invitationEmail = process.env.COMPASS_A11Y_INVITATION_EMAIL || "invitee@example.com";
const MASKED_EMAIL_FULL = "invitee@example.com";
const invitationToken = process.env.COMPASS_A11Y_INVITATION_TOKEN || "";
await setHash("#/sign-in");
await sleep(400);
const signInAudit = await audit();
let c13ok = false;
let c13detail = { auth: signInAudit.auth, disabled: signInAudit.disabledState };
if (signInAudit.auth && signInAudit.auth.forms === 1) {
  const emailOk = signInAudit.auth.inputs.some((i) => i.name === "Email" && i.type === "email");
  const passOk = signInAudit.auth.inputs.some((i) => i.name === "Password" && i.type === "password");
  await evaluate(cdp, sessionId, '(() => { const b = document.querySelector(\'#route-view button[type="submit"]\'); if (b) b.click(); return true; })()');
  await sleep(150);
  const afterSubmit = await audit();
  const alert = (afterSubmit.alerts || []).find((x) => x.live === "assertive" && x.text);
  const alertId = alert && alert.id ? alert.id : "";
  c13ok = emailOk && passOk && Boolean(alert) && Boolean(alertId) && afterSubmit.activeElementId === alertId;
  c13detail = { emailOk, passOk, alert, alertId, activeElementId: afterSubmit.activeElementId };
} else if (signInAudit.disabledState) {
  c13ok = /Customer console is not enabled/.test(signInAudit.disabledState.text);
}
record(
  "C13",
  "sign-in form has named Email/Password fields and a focused assertive validation alert",
  c13ok,
  c13detail,
);

await setHash("#/invitations/accept");
await sleep(400);
const invBefore = await audit();
let c14ok = Boolean(invBefore.invitation) && !invBefore.invitation.tokenInUrl && invBefore.invitation.hash === "#/invitations/accept" && (invBefore.invitation.hasTokenInput || Boolean(invBefore.disabledState));
let c14detail = { before: invBefore.invitation ? { hash: invBefore.invitation.hash, tokenInUrl: invBefore.invitation.tokenInUrl, hasTokenInput: invBefore.invitation.hasTokenInput } : null };
if (invitationToken && invBefore.invitation && invBefore.invitation.hasTokenInput) {
  await evaluate(cdp, sessionId, `(() => { const i = document.getElementById("invitation-token"); i.value = ${JSON.stringify(invitationToken)}; const b = document.querySelector('#route-view button[type="submit"]'); if (b) b.click(); return true; })()`);
  const found = await waitFor('(() => { const m = document.querySelector("#route-view .invitation-meta"); return m ? m.textContent : ""; })()');
  const afterFind = await audit();
  const meta = String(found || "");
  const masked = meta.includes("@example.com") && /i\*\*\*@example\.com/.test(meta) && !meta.includes(invitationToken) && !meta.includes("invitee@example.com") && !/[A-Za-z0-9_]@example\.com/.test(meta);
  const noLeak = !afterFind.invitation.text.includes(invitationToken) && !afterFind.invitation.href.includes(invitationToken);
  const c14parts = { beforeOk: c14ok, found: Boolean(found), masked, noLeak, hashOk: afterFind.invitation.hash === "#/invitations/accept" };
 c14ok = c14parts.beforeOk && c14parts.found && c14parts.masked && c14parts.noLeak && c14parts.hashOk;
  c14detail = { ...c14detail, c14parts, found: Boolean(found), masked, maskedParts: { stars: meta.includes("@example.com"), pattern: /i\*\*\*@example\.com/.test(meta), noToken: !meta.includes(invitationToken), noFull: !meta.includes("invitee@example.com"), noBare: !/[A-Za-z0-9_]@example\.com/.test(meta) }, noLeak, hash: afterFind.invitation.hash, text: afterFind.invitation.text.slice(0,200), metaLen: meta.length, meta: afterFind.invitation.metaText };
}
record(
  "C14",
  "invitation acceptance keeps the token out of the URL and shows only the masked invitation email",
  c14ok,
  c14detail,
);

let signedIn = Boolean(await evaluate(cdp, sessionId, 'Boolean(window.Compass && window.Compass.state && window.Compass.state.status === "signed_in")').catch(() => false));
if (!signedIn && loginEmail && loginPassword) {
  await setHash("#/sign-in");
  await sleep(150);
  // The live form is only on the sign-in route; overview while signed out has no .state-auth-live.
  const liveFlag = Boolean(await evaluate(cdp, sessionId, '(() => { const v = document.getElementById("route-view"); return Boolean(v && v.querySelector(".state-auth-live")); })()').catch(() => false));
  if (liveFlag) {
    await evaluate(cdp, sessionId, `(() => { const e = document.getElementById("sign-in-email"); const p = document.getElementById("sign-in-password"); if (e && p) { e.value = ${JSON.stringify(loginEmail)}; p.value = ${JSON.stringify(loginPassword)}; const b = document.querySelector('#route-view button[type="submit"]'); if (b) b.click(); } return true; })()`);
    signedIn = Boolean(await waitFor('(() => window.Compass && window.Compass.state.status === "signed_in" && window.Compass.state.scopeLoaded)()'));
    await sleep(200);
  }
}

await setHash("#/overview");
await sleep(150);
if (signedIn) {
  const before = await audit();
  const sw = before.scopeSwitcher;
  await evaluate(cdp, sessionId, 'document.getElementById("scope-switcher").click(); true');
  await sleep(120);
  const open = await audit();
  const options = open.scopeSwitcher.options || [];
  const selectedCount = options.filter((o) => o.selected === "true").length;
  await evaluate(cdp, sessionId, 'document.getElementById("primary-nav").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); true');
  await sleep(120);
  const closed = await audit();
  await evaluate(cdp, sessionId, 'document.getElementById("scope-switcher").click(); true');
  await sleep(120);
  await evaluate(cdp, sessionId, '(() => { const o = document.querySelector(\'#scope-listbox [role="option"]\'); if (o) o.focus(); return true; })()');
  await evaluate(cdp, sessionId, '(() => { const o = document.activeElement; if (o) o.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); return true; })()');
  await sleep(120);
  const arrowFocusId = await evaluate(cdp, sessionId, 'document.activeElement && document.activeElement.id ? document.activeElement.id : ""');
  await evaluate(cdp, sessionId, 'document.getElementById("primary-nav").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); true');
  await sleep(100);
  const c15ok = Boolean(sw) && !sw.hidden && sw.haspopup === "listbox" && sw.controlsExists && sw.expanded === "false" &&
    open.scopeSwitcher.expanded === "true" && !open.scopeSwitcher.listHidden && options.length > 0 && selectedCount === 1 &&
    closed.scopeSwitcher.expanded === "false" && closed.scopeSwitcher.listHidden && closed.activeElementId === "scope-switcher" &&
    (options.length === 1 || arrowFocusId === "scope-option-1");
  record(
    "C15",
    "scope switcher exposes listbox semantics, one selected option, arrow navigation and Escape focus return",
    c15ok,
    { sw, open: { expanded: open.scopeSwitcher.expanded, listHidden: open.scopeSwitcher.listHidden, options, selectedCount }, closed: { expanded: closed.scopeSwitcher.expanded, activeElementId: closed.activeElementId }, arrowFocusId },
  );
} else {
  const auditNow = await audit();
  const sw = auditNow.scopeSwitcher;
  const c15ok = Boolean(sw) && sw.haspopup === "listbox" && sw.controlsExists && sw.expanded === "false" && sw.hidden === true;
  record(
    "C15",
    "scope switcher is present with listbox semantics and hidden while signed out (no credentials supplied)",
    c15ok,
    { sw },
  );
}

await setHash("#/sign-up");
await sleep(150);
const signUp = await audit();
await setHash("#/sign-in");
await sleep(150);
const signInAgain = await audit();
const signUpOk = Boolean(signUp.auth) && signUp.auth.forms === 0 && signUp.auth.enabledSubmits === 0 &&
  /Create your account/.test(signUp.auth.text) && /Sign-up is not available yet\. Ask an organisation owner or admin for an invitation\./.test(signUp.auth.text);
// While signed in the sign-in route renders the signed-in landing (also .auth-shell); C13's signed-out audit holds the form copy.
const signedOutSignIn = signInAudit.auth ? signInAudit : signInAgain;
const oidcOk = /Single sign-on is not available in this release\. Use email and password\./.test(signedOutSignIn.auth ? signedOutSignIn.auth.text : "");
const mfaOk = /MFA: not available/.test(signedOutSignIn.auth ? signedOutSignIn.auth.text : "");
const fakeControls = (signedOutSignIn.interactive || []).filter((c) => /sso|oidc|single sign|mfa|enrol|create account/i.test(c.name) && !c.disabled && c.tag === "button");
const c16ok = (signUpOk || Boolean(signUp.disabledState)) && (oidcOk || Boolean(signInAgain.disabledState)) && (mfaOk || Boolean(signInAgain.disabledState)) && fakeControls.length === 0;
record(
  "C16",
  "sign-up, OIDC and MFA entry states are honest text with no active fake controls",
  c16ok,
  { signUp: signUp.auth ? signUp.auth.text.slice(0, 160) : null, oidcOk, mfaOk, fakeControls },
);

let c17ok = false;
let c17detail = { skipped: !signedIn };
if (signedIn) {
  await setHash("#/activity?tab=overview&from=2026-12-22T00:00:00Z&model=alpha");
  await sleep(500);
  const tabState = await evaluate(cdp, sessionId, `(() => {
    const tabs = [...document.querySelectorAll('#route-view [role="tab"]')].map((t) => ({ id: t.id, text: (t.textContent || "").trim(), selected: t.getAttribute("aria-selected"), controls: t.getAttribute("aria-controls"), tabindex: t.getAttribute("tabindex") }));
    const selected = tabs.filter((t) => t.selected === "true");
    const panel = selected.length ? document.getElementById(selected[0].controls) : null;
    return { tabs, selectedCount: selected.length, panelExists: Boolean(panel), panelVisible: panel ? panel.getClientRects().length > 0 : false, hash: location.hash };
  })()`);
  await evaluate(cdp, sessionId, '(() => { const t = document.getElementById("activity-tab-overview"); if (t) { t.focus(); t.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })); } return true; })()');
  await sleep(400);
  const afterArrow = await evaluate(cdp, sessionId, `(() => ({ hash: location.hash, selected: [...document.querySelectorAll('#route-view [role="tab"][aria-selected="true"]')].map((t) => t.id), activeId: document.activeElement && document.activeElement.id }))()`);
  const fromRe = /from=2026-12-22T00(\%3A|:)00(\%3A|:)00Z/;
  c17ok = tabState.tabs.length === 3 &&
    tabState.tabs.map((t) => t.text).join(",") === "Overview,Trends,Explore" &&
    tabState.selectedCount === 1 && tabState.tabs[0].selected === "true" && tabState.tabs[0].tabindex === "0" &&
    tabState.panelExists && tabState.panelVisible &&
    tabState.hash.includes("tab=overview") && tabState.hash.includes("model=alpha") && fromRe.test(tabState.hash) &&
    afterArrow.hash.includes("tab=trends") && afterArrow.hash.includes("model=alpha") && fromRe.test(afterArrow.hash) &&
    afterArrow.selected.join(",") === "activity-tab-trends";
  c17detail = { tabs: tabState.tabs, selectedCount: tabState.selectedCount, panelExists: tabState.panelExists, panelVisible: tabState.panelVisible, hash: tabState.hash, afterArrow };
}
record(
  "C17",
  "Activity tablist exposes three tabs, arrow keys switch tab and keep the URL filters",
  c17ok,
  c17detail,
);

let c18ok = false;
let c18detail = { skipped: !signedIn };
if (signedIn) {
  await setHash("#/activity?tab=bogus&bogus=1&from=not-a-date");
  await sleep(500);
  const norm = await evaluate(cdp, sessionId, `(() => {
    const view = document.getElementById("route-view");
    const activity = view ? view.querySelector("section.activity-view") : null;
    return { hash: location.hash, routeId: view ? view.getAttribute("data-route-id") : null, selected: [...document.querySelectorAll('#route-view [role="tab"][aria-selected="true"]')].map((t) => t.id), state: activity ? activity.getAttribute("data-state") : null };
  })()`);
  c18ok = norm.hash === "#/activity?tab=overview" && norm.routeId === "activity" && norm.selected.join(",") === "activity-tab-overview" && norm.state !== "error";
  c18detail = norm;
}
record(
  "C18",
  "invalid tab, unknown keys and a bad date are ignored; the hash keeps only allowlisted keys",
  c18ok,
  c18detail,
);

let c19ok = false;
let c19detail = { skipped: !signedIn };
if (signedIn) {
  const probe = `(() => {
    const view = document.getElementById("route-view");
    const un = view ? view.querySelector('.activity-status[data-state="unavailable"]') : null;
    const exportId = Array.from(document.querySelectorAll('.export-control button')).map((b) => b.id)[0] || "";
    const btn = exportId ? document.getElementById(exportId) : null;
    const hint = btn ? document.getElementById(btn.getAttribute("aria-describedby") || "") : null;
    return {
      state: un ? un.getAttribute("data-state") : null,
      role: un ? un.getAttribute("role") : null,
      text: un ? (un.textContent || "").trim() : "",
      metricValues: [...document.querySelectorAll(".metric-value")].map((e) => (e.textContent || "").trim()),
      exportId,
      exportDisabled: btn ? Boolean(btn.disabled) : null,
      exportHint: hint ? (hint.textContent || "").trim() : "",
    };
  })()`;
  await setHash("#/overview");
  await sleep(500);
  const overviewState = await evaluate(cdp, sessionId, probe);
  await setHash("#/activity?tab=trends");
  await sleep(500);
  const activityState = await evaluate(cdp, sessionId, probe);
  const copy = "Activity analytics are not available yet. This page will show data once the analytics service is enabled for your organisation.";
  const good = (s) => s.state === "unavailable" && s.role === "status" && s.text === copy && s.metricValues.length === 0 && s.exportDisabled === true && s.exportHint === "Available when analytics are enabled";
  c19ok = good(overviewState) && good(activityState);
  c19detail = { overview: overviewState, activity: activityState };
}
record(
  "C19",
  "signed-in Overview and Activity render the honest unavailable state with no fabricated metric and a disabled export control",
  c19ok,
  c19detail,
);

let c20ok = false;
let c20detail = { skipped: !signedIn };
if (signedIn) {
  await setHash("#/activity?tab=explore");
  await sleep(500);
  const a20 = await audit();
  const announcer20 = await evaluate(cdp, sessionId, 'document.getElementById("route-announcer") ? document.getElementById("route-announcer").textContent : ""');
  const unnamed = (a20.interactive || []).filter((c) => !c.name);
  c20ok = unnamed.length === 0 && a20.missingIdrefs.length === 0 && a20.duplicateIds.length === 0 && a20.focusableHidden.length === 0 &&
    a20.h1s.length === 1 && a20.pageTitle === "Activity" && a20.routeId === "activity" &&
    String(announcer20 || "").indexOf("Activity") === 0 &&
    (a20.navCurrent || []).join(",") === "Activity";
  c20detail = { interactive: (a20.interactive || []).length, unnamed, missingIdrefs: a20.missingIdrefs, duplicateIds: a20.duplicateIds, focusableHidden: a20.focusableHidden, h1s: a20.h1s, pageTitle: a20.pageTitle, announcer: announcer20, navCurrent: a20.navCurrent };
}
record(
  "C20",
  "Activity route re-audit: all controls named, no broken IDREFs or duplicate ids, one h1, announcer and nav reflect the route",
  c20ok,
  c20detail,
);

let c21ok = false;
let c21detail = { skipped: !signedIn };
if (signedIn) {
  await setHash("#/keys?bogus=1&limit=999&offset=-5");
  await waitFor('(() => { const s = document.querySelector("#route-view section.keys-view"); return Boolean(s && /^(ready|empty|error|forbidden)$/.test(s.getAttribute("data-state") || "")); })()');
  await sleep(400);
  const listState = await evaluate(cdp, sessionId, `(() => {
    const s = document.querySelector("#route-view section.keys-view");
    const ann = document.getElementById("route-announcer");
    const create = document.getElementById("keys-create");
    return {
      hash: location.hash,
      exists: Boolean(s),
      state: s ? s.getAttribute("data-state") : null,
      rows: s ? s.querySelectorAll("tbody tr").length : -1,
      text: s ? (s.textContent || "") : "",
      navCurrent: [...document.querySelectorAll('#primary-nav a.nav-link[aria-current="page"]')].map((n) => (n.textContent || "").trim()),
      announcer: ann ? ann.textContent : "",
      createExists: Boolean(create),
      createDisabled: create ? create.disabled : null,
      createName: create ? (create.textContent || "").trim() : "",
    };
  })()`);
  const listAudit = await audit();
  const listUnnamed = (listAudit.interactive || []).filter((c) => !c.name);
  const listReq = keyRequests.filter((r) => r.path === "/admin/api-keys").pop();
  await setHash("#/keys/not!a-valid-id");
  await sleep(450);
  const badId = await evaluate(cdp, sessionId, `(() => {
    const v = document.getElementById("route-view");
    const s = v ? v.querySelector("section") : null;
    return { hash: location.hash, routeId: v ? v.getAttribute("data-route-id") : null, dataState: s ? s.getAttribute("data-state") : null, text: (s ? s.textContent : "").trim() };
  })()`);
  const badIdRequests = keyRequests.filter((r) => r.path.startsWith("/admin/api-keys/"));
  c21ok = listState.exists && listState.hash === "#/keys?limit=200" && listState.state === "empty" && listState.rows === 0 &&
    /No keys yet\./.test(listState.text) &&
    listState.navCurrent.join(",") === "Keys" && listState.announcer.indexOf("Keys") === 0 &&
    listState.createExists && listState.createDisabled === false && listState.createName === "Create key" &&
    listAudit.duplicateIds.length === 0 && listAudit.missingIdrefs.length === 0 && listAudit.focusableHidden.length === 0 && listAudit.h1s.length === 1 && listUnnamed.length === 0 &&
    listAudit.pageTitle === "Keys" &&
    Boolean(listReq) && listReq.method === "GET" && listReq.query === "?limit=200&offset=0" &&
    badId.routeId === "not-found" && badId.dataState === "not-found" && badId.text.length > 0 && badIdRequests.length === 0;
  c21detail = { listState, listAudit: { duplicateIds: listAudit.duplicateIds, missingIdrefs: listAudit.missingIdrefs, focusableHidden: listAudit.focusableHidden, h1s: listAudit.h1s, pageTitle: listAudit.pageTitle, unnamed: listUnnamed.length }, listReq, badId, badIdRequests: badIdRequests.length };
}
record(
  "C21",
  "Keys list signed in: honest empty state with no rows, Create key named and enabled, only allowlisted /admin/api-keys request, invalid key id never reaches the API",
  c21ok,
  c21detail,
);

let c22ok = false;
let c22detail = { skipped: !signedIn };
let harnessKeyId = null;
if (signedIn) {
  await setHash("#/keys");
  await sleep(450);
  await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("keys-create"); if (b && !b.disabled) b.click(); return true; })()');
  await sleep(300);
  const createOpen = await evaluate(cdp, sessionId, '(() => { const d = document.getElementById("keys-create-dialog"); return { visible: Boolean(d && d.getClientRects().length > 0), focusInside: Boolean(d && d.contains(document.activeElement)), title: document.getElementById("keys-create-title") ? document.getElementById("keys-create-title").textContent : "" }; })()');
  await evaluate(cdp, sessionId, `(() => {
    const set = (id, v) => { const el = document.getElementById(id); if (el) { el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); } };
    set("key-name", "A11y key");
    const ws = document.getElementById("key-workspace"); if (ws && ws.value) { ws.dispatchEvent(new Event("change", { bubbles: true })); }
    document.getElementById("keys-create-form").requestSubmit();
    return true;
  })()`);
  await waitFor('(() => { const d = document.getElementById("key-reveal-dialog"); return Boolean(d && !d.hidden && document.getElementById("reveal-secret") && /^sr_live_[0-9a-f]{24}_[A-Za-z0-9_-]{43}$/.test(document.getElementById("reveal-secret").textContent || "")); })()');
  await sleep(300);
  const revealOpen = await evaluate(cdp, sessionId, `(() => {
    const d = document.getElementById("key-reveal-dialog");
    const sec = document.getElementById("reveal-secret");
    const done = document.getElementById("reveal-done");
    const title = document.getElementById("reveal-title");
    const desc = document.getElementById("reveal-desc");
    return {
      visible: Boolean(d && d.getClientRects().length > 0),
      role: d ? d.getAttribute("role") : null,
      modal: d ? d.getAttribute("aria-modal") : null,
      secretFormat: Boolean(sec && /^sr_live_[0-9a-f]{24}_[A-Za-z0-9_-]{43}$/.test(sec.textContent || "")),
      doneDisabled: done ? done.disabled : null,
      focusInside: Boolean(d && d.contains(document.activeElement)),
      title: title ? (title.textContent || "").trim() : "",
      desc: desc ? (desc.textContent || "").trim() : "",
      secretInHref: location.href.indexOf("sr_live_") !== -1,
    };
  })()`);
  const revealAudit = await audit();
  const revealUnnamed = (revealAudit.interactive || []).filter((c) => !c.name);
  await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("reveal-stored"); if (c) { c.checked = true; c.dispatchEvent(new Event("change", { bubbles: true })); } return true; })()');
  await sleep(100);
  const doneEnabled = await evaluate(cdp, sessionId, '(() => { const d = document.getElementById("reveal-done"); return Boolean(d && !d.disabled); })()');
  await evaluate(cdp, sessionId, '(() => { const d = document.getElementById("reveal-done"); if (d && !d.disabled) d.click(); return true; })()');
  await sleep(700);
  const afterDone = await evaluate(cdp, sessionId, `(() => {
    const d = document.getElementById("key-reveal-dialog");
    const s = document.querySelector("#route-view section.keys-view");
    const rows = [...document.querySelectorAll("#route-view .keys-table tbody tr")];
    const storage = { ls: 0, ss: 0, cookie: document.cookie, win: 0 };
    try { storage.ls = localStorage.length; } catch (e) { storage.ls = -1; }
    try { storage.ss = sessionStorage.length; } catch (e) { storage.ss = -1; }
    try { storage.win = Object.keys(window).filter((k) => /secret|apikey|api_key/i.test(k)).length; } catch (e) { storage.win = -1; }
    const sec = document.getElementById("reveal-secret");
    const notice = document.querySelector("#route-view .keys-notice");
    return {
      dialogHidden: Boolean(d && d.hidden),
      secretNodeGone: !sec || (sec.textContent || "") === "",
      rowCount: rows.length,
      firstRowText: rows.length ? (rows[0].textContent || "") : "",
      firstRowHref: rows.length && rows[0].querySelector("a") ? rows[0].querySelector("a").getAttribute("href") : "",
      notice: notice ? (notice.textContent || "").trim() : "",
      state: s ? s.getAttribute("data-state") : null,
      storage,
      secretFormatInDom: /sr_live_[0-9a-f]{24}_[A-Za-z0-9_-]{43}/.test(document.documentElement.outerHTML),
    };
  })()`);
  const createReq = keyRequests.filter((r) => r.method === "POST" && r.path === "/admin/api-keys");
  const createResp = createReq.length ? keyRequests.filter((r) => r.id === createReq[0].id)[0] : null;
  c22ok = createOpen.visible && createOpen.focusInside && revealOpen.visible &&
    revealOpen.role === "dialog" && revealOpen.modal === "true" && revealOpen.secretFormat &&
    revealOpen.doneDisabled === true && revealOpen.focusInside &&
    revealOpen.title === "Save your new key now" &&
    revealOpen.desc === "This is the only time the secret is shown. Copy it and store it safely; it cannot be shown again." &&
    revealOpen.secretInHref === false &&
    revealAudit.duplicateIds.length === 0 && revealAudit.missingIdrefs.length === 0 && revealAudit.focusableHidden.length === 0 && revealUnnamed.length === 0 &&
    doneEnabled && afterDone.dialogHidden && afterDone.secretNodeGone && afterDone.rowCount >= 1 && afterDone.state === "ready" &&
    afterDone.firstRowText.indexOf("A11y key") !== -1 && afterDone.firstRowText.indexOf("Active") !== -1 &&
    /^#\/keys\/[A-Za-z0-9_-]{1,64}$/.test(afterDone.firstRowHref) && afterDone.secretFormatInDom === false &&
    afterDone.notice === "The key secret was shown once and is no longer available." &&
    keySecretSeen && Boolean(createResp && createResp.status === 201) &&
    afterDone.storage.ls === 0 && afterDone.storage.ss === 0 && afterDone.storage.cookie === "" && afterDone.storage.win === 0 &&
    createReq.length === 1;
  harnessKeyId = afterDone.firstRowHref.replace("#/keys/", "") || null;
  c22detail = { createOpen, reveal: revealOpen, revealAudit: { duplicateIds: revealAudit.duplicateIds, missingIdrefs: revealAudit.missingIdrefs, focusableHidden: revealAudit.focusableHidden, unnamed: revealUnnamed.length }, doneEnabled, afterDone, secretSeenInCreateResponse: keySecretSeen, createStatus: createResp ? createResp.status : null, harnessKeyId };
}
record(
  "C22",
  "Create key: one-time reveal modal (role, aria-modal, secret format, focus inside, no secret in URL), checkbox-gated Done, secret cleared and absent from document/storage, list row shows the name and Active status",
  c22ok,
  c22detail,
);

let c23ok = false;
let c23detail = { skipped: !signedIn || !harnessKeyId };
if (signedIn && harnessKeyId) {
  await setHash("#/keys/" + harnessKeyId);
  await waitFor('(() => { const s = document.querySelector("#route-view section.key-detail"); return Boolean(s && s.getAttribute("data-state") === "ready"); })()');
  await sleep(350);
  const detailState = await evaluate(cdp, sessionId, `(() => {
    const s = document.querySelector("#route-view section.key-detail");
    const meta = {};
    [...document.querySelectorAll("#route-view .key-meta dt")].forEach((dt) => { meta[(dt.textContent || "").trim()] = (dt.nextElementSibling ? dt.nextElementSibling.textContent : "").trim(); });
    const rot = document.getElementById("key-rotate");
    const rev = document.getElementById("key-revoke");
    const text = (document.getElementById("route-view") || {}).textContent || "";
    const rateInputs = ["rate-requests", "rate-burst"].map((id) => { const el = document.getElementById(id); return el ? (el.labels && el.labels.length ? (el.labels[0].textContent || "").trim() : (el.getAttribute("aria-label") || "")) : null; });
    return {
      state: s ? s.getAttribute("data-state") : null,
      keyId: s ? s.getAttribute("data-key-id") : null,
      text,
      meta,
      secretInText: /sr_live_/.test(text),
      prefixWordsInText: /key_hash|last4/i.test(text),
      rotateDisabled: rot ? rot.disabled : null,
      revokeDisabled: rev ? rev.disabled : null,
      rateInputs,
      title: document.title,
      navCurrent: [...document.querySelectorAll('#primary-nav a.nav-link[aria-current="page"]')].map((n) => (n.textContent || "").trim()).filter(Boolean),
      announcer: document.getElementById("route-announcer") ? document.getElementById("route-announcer").textContent : "",
    };
  })()`);
  const detailAudit = await audit();
  const detailUnnamed = (detailAudit.interactive || []).filter((c) => !c.name);
  await evaluate(cdp, sessionId, '(() => { const r = document.getElementById("rate-remove"); if (r && !r.disabled) r.click(); return true; })()');
  await sleep(250);
  const cancelRate = await evaluate(cdp, sessionId, '(() => { const n = document.getElementById("keys-confirm-no"); if (n) n.click(); return true; })()');
  await sleep(200);
  const afterCancel = await evaluate(cdp, sessionId, '(() => { const d = document.getElementById("keys-confirm-dialog"); return { hidden: Boolean(d && d.hidden), current: (document.getElementById("rate-current") || {}).textContent || "" }; })()');
  c23ok = detailState.state === "ready" && detailState.keyId === harnessKeyId &&
    detailState.meta["Name"] === "A11y key" && detailState.meta["Key ID"] === harnessKeyId && detailState.meta["Status"] === "Active" &&
    (detailState.text.match(/Not set/g) || []).length >= 2 &&
    detailState.secretInText === false && detailState.prefixWordsInText === false &&
    detailState.rotateDisabled === false && detailState.revokeDisabled === false &&
    detailState.rateInputs[0] === "Requests per minute" && detailState.rateInputs[1] === "Burst capacity" &&
    detailState.title === "Key detail \u2014 SabiRoute Customer Console" && detailState.navCurrent.join(",") === "Keys" &&
    detailState.announcer.indexOf("Key detail") === 0 &&
    detailAudit.duplicateIds.length === 0 && detailAudit.missingIdrefs.length === 0 && detailAudit.focusableHidden.length === 0 && detailAudit.h1s.length === 1 && detailUnnamed.length === 0 &&
    afterCancel.hidden === true && afterCancel.current === "Not set";
  c23detail = { detailState, detailAudit: { duplicateIds: detailAudit.duplicateIds, missingIdrefs: detailAudit.missingIdrefs, focusableHidden: detailAudit.focusableHidden, h1s: detailAudit.h1s, unnamed: detailUnnamed.length }, afterCancel };
}
record(
  "C23",
  "Key detail: name/status Active/rate limit and budget Not set, Rotate and Revoke enabled, rate-limit fields labelled, re-audit clean (no unnamed controls, broken IDREFs, duplicate ids), one h1, nav current Keys, announcer starts Key detail",
  c23ok,
  c23detail,
);

let c24ok = false;
let c24detail = { skipped: !signedIn || !harnessKeyId };
if (signedIn && harnessKeyId) {
  await setHash("#/keys/" + harnessKeyId);
  await waitFor('(() => { const s = document.querySelector("#route-view section.key-detail"); return Boolean(s && s.getAttribute("data-state") === "ready"); })()');
  await sleep(300);
  await evaluate(cdp, sessionId, '(() => { const r = document.getElementById("key-rotate"); if (r && !r.disabled) r.click(); return true; })()');
  await sleep(250);
  const rotateOpen = await evaluate(cdp, sessionId, `(() => { const d = document.getElementById("key-rotate-dialog"); return { visible: Boolean(d && d.getClientRects().length > 0), focusInside: Boolean(d && d.contains(document.activeElement)), activeId: document.activeElement ? document.activeElement.id : "" }; })()`);
  await evaluate(cdp, sessionId, 'document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); true');
  await sleep(250);
  const rotateClosed = await evaluate(cdp, sessionId, `(() => { const d = document.getElementById("key-rotate-dialog"); return { hidden: Boolean(d && d.hidden), activeId: document.activeElement ? document.activeElement.id : "" }; })()`);
  await evaluate(cdp, sessionId, '(() => { const r = document.getElementById("key-revoke"); if (r && !r.disabled) r.click(); return true; })()');
  await sleep(300);
  const revokeOpen = await evaluate(cdp, sessionId, `(() => { const d = document.getElementById("key-revoke-dialog"); const c = document.getElementById("revoke-confirm"); const i = document.getElementById("key-revoke-confirm"); return { visible: Boolean(d && d.getClientRects().length > 0), confirmDisabled: c ? c.disabled : null, focusOnInput: document.activeElement === i }; })()`);
  await evaluate(cdp, sessionId, `(() => { const i = document.getElementById("key-revoke-confirm"); if (i) { i.value = "a11y key"; i.dispatchEvent(new Event("input", { bubbles: true })); } return true; })()`);
  await sleep(100);
  const wrongTyped = await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("revoke-confirm"); return c ? c.disabled : null; })()');
  await evaluate(cdp, sessionId, `(() => { const i = document.getElementById("key-revoke-confirm"); if (i) { i.value = "A11y key"; i.dispatchEvent(new Event("input", { bubbles: true })); } return true; })()`);
  await sleep(100);
  const rightTyped = await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("revoke-confirm"); return c ? c.disabled : null; })()');
  await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("revoke-confirm"); if (c && !c.disabled) c.click(); return true; })()');
  await sleep(800);
  const afterRevoke = await evaluate(cdp, sessionId, `(() => { const d = document.getElementById("key-revoke-dialog"); const v = document.getElementById("route-view").textContent || ""; const rot = document.getElementById("key-rotate"); const rev = document.getElementById("key-revoke"); return { dialogHidden: Boolean(d && d.hidden), showsRevoked: /Revoked/.test(v), rotateDisabled: rot ? rot.disabled : null, rotateReason: (document.getElementById("key-rotate-reason") || {}).textContent || "", revokeDisabled: rev ? rev.disabled : null, revokeReason: (document.getElementById("key-revoke-reason") || {}).textContent || "", secretInDom: /sr_live_/.test(document.documentElement.outerHTML) }; })()`);
  await setHash("#/keys/missing_key_cwp04");
  await waitFor('(() => { const s = document.querySelector("#route-view section.key-detail"); return Boolean(s && s.getAttribute("data-state") === "not-found"); })()');
  await sleep(150);
  const nfReqNow = keyRequests.filter((r) => r.path === "/admin/api-keys/missing_key_cwp04").pop() || null;
  const notFound = await evaluate(cdp, sessionId, `(() => { const s = document.querySelector("#route-view section.key-detail"); return { state: s ? s.getAttribute("data-state") : null, text: (s ? s.textContent : "").trim() }; })()`);
  const writes = keyRequests.filter((r) => r.method !== "GET").map((r) => r.method + " " + r.path);
  await setHash("#/overview");
  await sleep(450);
  const cleanTitle = await evaluate(cdp, sessionId, '(() => ({ title: document.title, current: [...document.querySelectorAll("#primary-nav a.nav-link")].filter((x) => x.getAttribute("aria-current") === "page").map((x) => (x.textContent || "").trim()).join(",") }))()');
  const store = await evaluate(cdp, sessionId, '(() => { const out = { ls: 0, ss: 0, cookie: document.cookie }; try { out.ls = localStorage.length; } catch (e) { out.ls = -1; } try { out.ss = sessionStorage.length; } catch (e) { out.ss = -1; } return out; })()');
  const finalBad = requests.filter((url) => !url.startsWith("data:")).map((url) => { try { const u = new URL(url); if (u.origin !== baseOrigin) return url; if (u.pathname.includes("/v1") || u.pathname.startsWith("/app")) return url; if (u.pathname.startsWith("/admin")) return ALLOWED_ADMIN.some((rx) => rx.test(u.pathname)) ? null : url; return null; } catch { return url; } }).filter(Boolean);
  const forbiddenWrite = keyRequests.some((r) => r.method === "PATCH" || (r.method === "DELETE" && !/\/(rate-limit|budget)$/.test(r.path)) || /reconcile-lineage/.test(r.path));
  const keyMethods = keyRequests.map((r) => r.method);
  c24ok = rotateOpen.visible && rotateOpen.focusInside && rotateClosed.hidden && rotateClosed.activeId === "key-rotate" &&
    revokeOpen.visible && revokeOpen.confirmDisabled === true && wrongTyped === true && rightTyped === false &&
    afterRevoke.dialogHidden && afterRevoke.showsRevoked && afterRevoke.rotateDisabled === true && afterRevoke.revokeDisabled === true &&
    afterRevoke.rotateReason === "Key is already revoked" && afterRevoke.revokeReason === "Key is already revoked" && afterRevoke.secretInDom === false &&
    notFound.state === "not-found" && /Key not found\./.test(notFound.text) && Boolean(nfReqNow && nfReqNow.status === 404 && nfReqNow.method === "GET") &&
    cleanTitle.title === "Overview \u2014 SabiRoute Customer Console" && cleanTitle.current === "Overview" &&
    store.ls === 0 && store.ss === 0 && store.cookie === "" &&
    finalBad.length === 0 && forbiddenWrite === false &&
    keyMethods.every((m) => ["GET", "POST", "PUT", "DELETE"].includes(m)) &&
    writes.join("|") === "POST /admin/api-keys|POST /admin/api-keys/" + harnessKeyId + "/revoke";
  c24detail = { rotateOpen, rotateClosed, revokeOpen, wrongTyped, rightTyped, afterRevoke, notFound, nfReq: nfReqNow ? { method: nfReqNow.method, status: nfReqNow.status } : null, writes, cleanTitle, store, finalBad, forbiddenWrite };
}
record(
  "C24",
  "Revoke key: typed-name gate, revoked state disables Rotate and Revoke with the reason; Escape closes the rotate dialog and returns focus; unknown id is a 404 read shown as not found; no secret in DOM; only accepted S1 and S2 paths and verbs",
  c24ok,
  c24detail,
);

// ---- C-WP-05 Budgets (accepted S3 workspace-budget routes only) ----
let c25ok = false;
let c25detail = { skipped: !signedIn };
let budgetDefaultId = null;
if (signedIn) {
  const budgetBefore25 = budgetRequests.length;
  await setHash("#/budgets");
  await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && /^(ready|empty|error|forbidden|not-found)$/.test(s.getAttribute("data-state") || "")); })()');
  await sleep(350);
  const emptyState = await evaluate(cdp, sessionId, `(() => {
    const s = document.querySelector("#route-view section.budgets-view");
    const sel = document.getElementById("budgets-workspace");
    const lab = sel ? document.querySelector('label[for="budgets-workspace"]') : null;
    const add = document.getElementById("budgets-add");
    const ann = document.getElementById("route-announcer");
    return {
      exists: Boolean(s),
      state: s ? s.getAttribute("data-state") : null,
      text: s ? (s.textContent || "") : "",
      h1: (document.getElementById("page-title") || {}).textContent || "",
      h1s: document.querySelectorAll("h1").length,
      hash: location.hash,
      selectExists: Boolean(sel),
      selectLabel: lab ? (lab.textContent || "").trim() : "",
      selectValue: sel ? sel.value : "",
      selectedOptionText: sel && sel.selectedOptions && sel.selectedOptions[0] ? (sel.selectedOptions[0].textContent || "").trim() : "",
      addExists: Boolean(add),
      addDisabled: add ? add.disabled : null,
      addName: add ? (add.textContent || "").trim() : "",
      rows: s ? s.querySelectorAll(".budget-row").length : -1,
      navCurrent: [...document.querySelectorAll('#primary-nav a.nav-link[aria-current="page"]')].map((n) => (n.textContent || "").trim()),
      announcer: ann ? ann.textContent : "",
    };
  })()`);
  const c25reqs = budgetRequests.slice(budgetBefore25);
  budgetDefaultId = emptyState.selectValue || null;
  c25ok = emptyState.exists && emptyState.state === "empty" && emptyState.h1 === "Budgets" && emptyState.h1s === 1 &&
    emptyState.text.includes("No workspace budgets set.") && emptyState.text.includes("This workspace has no spend ceiling.") &&
    emptyState.selectExists && emptyState.selectLabel === "Workspace" && /default/i.test(emptyState.selectedOptionText) &&
    emptyState.addExists && emptyState.addDisabled === false && emptyState.addName === "Add budget" &&
    emptyState.rows === 0 && emptyState.navCurrent.join(",") === "Budgets" && emptyState.announcer.indexOf("Budgets") === 0 &&
    Boolean(budgetDefaultId) && c25reqs.length === 1 && c25reqs[0].method === "GET" &&
    c25reqs[0].path === "/admin/workspaces/" + budgetDefaultId + "/budgets";
  c25detail = { emptyState, reqs: c25reqs.map((r) => r.method + " " + r.path) };
}
record(
  "C25",
  "Budgets signed in: h1 Budgets, named workspace select showing Default, honest empty state, Add budget named and enabled, no fabricated rows, one allowlisted GET budgets request, nav current Budgets, announcer starts Budgets",
  c25ok,
  c25detail,
);

let c26ok = false;
let c26detail = { skipped: !signedIn || !budgetDefaultId };
if (signedIn && budgetDefaultId) {
  const beforePut = budgetRequests.length;
  const reqsBefore26 = requests.length;
  await setHash("#/budgets");
  await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && s.getAttribute("data-state") === "empty"); })()');
  await sleep(250);
  await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("budgets-add"); if (b && !b.disabled) b.click(); return true; })()');
  await sleep(250);
  const dlgOpen = await evaluate(cdp, sessionId, `(() => {
    const d = document.getElementById("budget-edit-dialog");
    const title = document.getElementById("budget-edit-title");
    return { visible: Boolean(d && d.getClientRects().length > 0), role: d ? d.getAttribute("role") : null, modal: d ? d.getAttribute("aria-modal") : null,
      labelledby: d ? d.getAttribute("aria-labelledby") : null, describedby: d ? d.getAttribute("aria-describedby") : null,
      title: title ? (title.textContent || "").trim() : "",
      focusInside: Boolean(d && d.contains(document.activeElement)),
      fields: ["budget-daily", "budget-weekly", "budget-monthly", "budget-lifetime"].map((id) => { const el = document.getElementById(id); const lab = el ? document.querySelector('label[for="' + id + '"]') : null; return { id, exists: Boolean(el), label: lab ? (lab.textContent || "").trim() : "", type: el ? el.getAttribute("type") : null, inputmode: el ? el.getAttribute("inputmode") : null, describedby: el ? el.getAttribute("aria-describedby") : null }; }) };
  })()`);
  await evaluate(cdp, sessionId, `(() => { const set = (id, v) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); }; set("budget-daily", "5"); set("budget-weekly", ""); set("budget-monthly", "4"); return true; })()`);
  await sleep(80);
  const invalidOrder = await evaluate(cdp, sessionId, `(() => { const err = document.getElementById("budget-edit-error"); return { error: err ? (err.textContent || "") : "", errorRole: err ? err.getAttribute("role") : null, saveDisabled: document.getElementById("budget-save").disabled }; })()`);
  const putsAfterInvalid = budgetRequests.filter((r) => r.method === "PUT").length;
  await evaluate(cdp, sessionId, `(() => { const set = (id, v) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); }; set("budget-daily", "5"); set("budget-weekly", "10"); set("budget-monthly", "20"); set("budget-lifetime", ""); return true; })()`);
  await sleep(80);
  const validDraft = await evaluate(cdp, sessionId, `(() => { const err = document.getElementById("budget-edit-error"); return { error: err ? (err.textContent || "") : "", saveDisabled: document.getElementById("budget-save").disabled }; })()`);
  await evaluate(cdp, sessionId, '(() => { document.getElementById("budget-edit-form").requestSubmit(); return true; })()');
  await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && s.getAttribute("data-state") === "ready" && s.querySelectorAll(".budget-row").length === 3); })()');
  await sleep(350);
  const added = await evaluate(cdp, sessionId, `(() => {
    const s = document.querySelector("#route-view section.budgets-view");
    const rows = [...s.querySelectorAll(".budget-row")].map((r) => {
      const bar = r.querySelector('[role="progressbar"]');
      const time = r.querySelector("time");
      const chip = r.querySelector(".budget-exceeded");
      return { interval: r.getAttribute("data-interval"), heading: (r.querySelector("h2") || {}).textContent || "",
        bar: bar ? { label: bar.getAttribute("aria-label"), min: bar.getAttribute("aria-valuemin"), max: bar.getAttribute("aria-valuemax"), now: bar.getAttribute("aria-valuenow"), text: bar.getAttribute("aria-valuetext") } : null,
        time: time ? { datetime: time.getAttribute("datetime"), title: time.getAttribute("title"), text: (time.textContent || "").trim() } : null,
        resetText: (r.querySelector(".budget-reset") || {}).textContent || "",
        chip: chip ? (chip.textContent || "").trim() : null };
    });
    const ann = document.getElementById("route-announcer");
    return { state: s.getAttribute("data-state"), rows, dialogHidden: Boolean(document.getElementById("budget-edit-dialog").hidden),
      summary: (document.getElementById("budgets-summary") || {}).textContent || "",
      addName: (document.getElementById("budgets-add") || {}).textContent || "",
      text: s.textContent || "", announcer: ann ? ann.textContent : "" };
  })()`);
  const c26reqs = budgetRequests.slice(beforePut);
  const c26puts = c26reqs.filter((r) => r.method === "PUT");
  const expectedBody = JSON.stringify({ budgets: [{ interval: "daily", limit_micro_usd: 5000000 }, { interval: "weekly", limit_micro_usd: 10000000 }, { interval: "monthly", limit_micro_usd: 20000000 }] });
  const newReqs = requests.slice(reqsBefore26);
  const forbiddenReqs = newReqs.filter((u) => /\/settings|\/budgets\/activity|\/admin\/api-keys/i.test(u));
  const headings = added.rows.map((r) => r.heading).join(",");
  const barsOk = added.rows.length === 3 && added.rows.every((r) => r.bar && r.bar.min === "0" && r.bar.now === "0" && / budget usage$/.test(r.bar.label));
  const daily = added.rows.find((r) => r.interval === "daily") || {};
  c26ok = dlgOpen.visible && dlgOpen.role === "dialog" && dlgOpen.modal === "true" && dlgOpen.labelledby === "budget-edit-title" &&
    dlgOpen.title === "Add workspace budget" && dlgOpen.focusInside &&
    dlgOpen.fields.every((f) => f.exists && f.type === "text" && f.inputmode === "decimal" && f.describedby === "budget-edit-hint") &&
    dlgOpen.fields.map((f) => f.label).join("|") === "Daily limit (USD)|Weekly limit (USD)|Monthly limit (USD)|Lifetime limit (USD)" &&
    invalidOrder.error === "Monthly limit must be greater than or equal to the daily limit." && invalidOrder.errorRole === "alert" &&
    invalidOrder.saveDisabled === true && putsAfterInvalid === 0 &&
    validDraft.error === "" && validDraft.saveDisabled === false &&
    added.state === "ready" && headings === "Monthly,Weekly,Daily" && barsOk &&
    Boolean(daily.bar) && daily.bar.max === "5000000" && daily.bar.text === "$0.00 of $5.00" &&
    added.rows.every((r) => r.time && /Z$/.test(r.time.datetime) && r.time.datetime === r.time.title && r.resetText.indexOf("Resets") === 0) &&
    added.rows.every((r) => r.chip === null) &&
    added.dialogHidden === true && added.summary === "3 budgets configured" && added.addName === "Add budget" &&
    added.announcer === "Workspace budgets saved." && added.text.includes("Include BYOK spend: Off") &&
    c26puts.length === 1 && c26puts[0].path === "/admin/workspaces/" + budgetDefaultId + "/budgets" && c26puts[0].postData === expectedBody &&
    c26reqs.every((r) => r.method === "GET" || r.method === "PUT") && forbiddenReqs.length === 0;
  c26detail = { dlgOpen, invalidOrder, putsAfterInvalid, validDraft, added, puts: c26puts.map((r) => ({ method: r.method, path: r.path, postData: r.postData })), reqs: c26reqs.map((r) => r.method + " " + r.path), forbiddenReqs };
}
record(
  "C26",
  "Add budget: full-set dialog with inline ordering validation (Save disabled), one PUT with the exact three-interval body, rows in server order with progressbar ARIA and Resets time, dialog closes, announcer confirms, no settings/activity/keys request",
  c26ok,
  c26detail,
);

let c27ok = false;
let c27detail = { skipped: !signedIn || !budgetDefaultId };
if (signedIn && budgetDefaultId) {
  const before27 = budgetRequests.length;
  await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("budget-edit-daily"); if (b && !b.disabled) b.click(); return true; })()');
  await sleep(250);
  const editOpen = await evaluate(cdp, sessionId, `(() => {
    const d = document.getElementById("budget-edit-dialog");
    const val = (id) => { const el = document.getElementById(id); return el ? el.value : null; };
    return { visible: Boolean(d && d.getClientRects().length > 0), title: (document.getElementById("budget-edit-title") || {}).textContent || "",
      values: { daily: val("budget-daily"), weekly: val("budget-weekly"), monthly: val("budget-monthly"), lifetime: val("budget-lifetime") },
      saveDisabled: document.getElementById("budget-save").disabled, focusInside: Boolean(d && d.contains(document.activeElement)) };
  })()`);
  await evaluate(cdp, sessionId, `(() => { const el = document.getElementById("budget-daily"); el.value = "8"; el.dispatchEvent(new Event("input", { bubbles: true })); return true; })()`);
  await sleep(60);
  await evaluate(cdp, sessionId, '(() => { document.getElementById("budget-edit-form").requestSubmit(); return true; })()');
  await waitFor('(() => { const r = document.querySelector(\'#route-view .budget-row[data-interval="daily"] [role="progressbar"]\'); return Boolean(r && r.getAttribute("aria-valuemax") === "8000000"); })()');
  await sleep(300);
  const editPut = budgetRequests.slice(before27).filter((r) => r.method === "PUT")[0] || null;
  const afterEdit = await evaluate(cdp, sessionId, `(() => { const r = document.querySelector('#route-view .budget-row[data-interval="daily"]'); return { max: r ? r.querySelector('[role="progressbar"]').getAttribute("aria-valuemax") : null, text: r ? r.textContent : "", announcer: document.getElementById("route-announcer").textContent }; })()`);
  await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("budget-remove-daily"); if (b && !b.disabled) b.click(); return true; })()');
  await sleep(250);
  const removeOpen = await evaluate(cdp, sessionId, `(() => {
    const d = document.getElementById("budget-remove-dialog");
    const title = document.getElementById("budget-remove-title");
    const desc = document.getElementById("budget-remove-desc");
    const confirm = document.getElementById("budget-remove-confirm");
    return { visible: Boolean(d && d.getClientRects().length > 0), role: d ? d.getAttribute("role") : null, modal: d ? d.getAttribute("aria-modal") : null,
      labelledby: d ? d.getAttribute("aria-labelledby") : null, title: title ? (title.textContent || "").trim() : "",
      desc: desc ? (desc.textContent || "").trim() : "", confirmText: confirm ? (confirm.textContent || "").trim() : "",
      focusInside: Boolean(d && d.contains(document.activeElement)) };
  })()`);
  const beforeRemovePut = budgetRequests.length;
  await evaluate(cdp, sessionId, '(() => { document.getElementById("budget-remove-confirm").click(); return true; })()');
  await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && s.getAttribute("data-state") === "ready" && !s.querySelector(\'.budget-row[data-interval="daily"]\') && s.querySelectorAll(".budget-row").length === 2); })()');
  await sleep(350);
  const afterRemove = await evaluate(cdp, sessionId, `(() => {
    const s = document.querySelector("#route-view section.budgets-view");
    return { state: s.getAttribute("data-state"), intervals: [...s.querySelectorAll(".budget-row")].map((r) => r.getAttribute("data-interval")), dialogHidden: Boolean(document.getElementById("budget-remove-dialog").hidden),
      announcer: document.getElementById("route-announcer").textContent, summary: (document.getElementById("budgets-summary") || {}).textContent || "" };
  })()`);
  const removePut = budgetRequests.slice(beforeRemovePut).filter((r) => r.method === "PUT")[0] || null;
  const afterAudit = await audit();
  const afterUnnamed = (afterAudit.interactive || []).filter((c) => !c.name);
  const editBody = JSON.stringify({ budgets: [{ interval: "daily", limit_micro_usd: 8000000 }, { interval: "weekly", limit_micro_usd: 10000000 }, { interval: "monthly", limit_micro_usd: 20000000 }] });
  const removeBody = JSON.stringify({ budgets: [{ interval: "weekly", limit_micro_usd: 10000000 }, { interval: "monthly", limit_micro_usd: 20000000 }] });
  c27ok = editOpen.visible && editOpen.title === "Edit workspace budgets" && editOpen.values.daily === "5" && editOpen.values.weekly === "10" &&
    editOpen.values.monthly === "20" && editOpen.values.lifetime === "" && editOpen.saveDisabled === true && editOpen.focusInside &&
    Boolean(editPut) && editPut.postData === editBody && editPut.path === "/admin/workspaces/" + budgetDefaultId + "/budgets" &&
    afterEdit.max === "8000000" && afterEdit.announcer === "Workspace budgets saved." &&
    removeOpen.visible && removeOpen.role === "dialog" && removeOpen.modal === "true" && removeOpen.labelledby === "budget-remove-title" &&
    removeOpen.title === "Remove workspace budget" && removeOpen.desc === "Remove the daily workspace budget ($8.00)? Requests will no longer be checked against this limit." &&
    removeOpen.confirmText === "Remove budget" && removeOpen.focusInside &&
    Boolean(removePut) && removePut.postData === removeBody &&
    afterRemove.state === "ready" && afterRemove.intervals.join(",") === "monthly,weekly" && afterRemove.dialogHidden === true &&
    afterRemove.announcer === "Workspace budget removed." && afterRemove.summary === "2 budgets configured" &&
    afterUnnamed.length === 0 && afterAudit.missingIdrefs.length === 0 && afterAudit.duplicateIds.length === 0 && afterAudit.h1s.length === 1 && afterAudit.focusableHidden.length === 0;
  c27detail = { editOpen, editPut: editPut ? { path: editPut.path, postData: editPut.postData } : null, afterEdit, removeOpen, removePut: removePut ? { path: removePut.path, postData: removePut.postData } : null, afterRemove, afterAudit: { unnamed: afterUnnamed.length, missingIdrefs: afterAudit.missingIdrefs, duplicateIds: afterAudit.duplicateIds, h1s: afterAudit.h1s, focusableHidden: afterAudit.focusableHidden } };
}
record(
  "C27",
  "Edit and remove: full-set edit prefilled and sent as one PUT, remove confirmation dialog sends the remaining set only, Daily row gone, re-audit clean",
  c27ok,
  c27detail,
);

let c28ok = false;
let c28detail = { skipped: !signedIn || !budgetDefaultId };
if (signedIn && budgetDefaultId) {
  const opts = await evaluate(cdp, sessionId, `(() => { const sel = document.getElementById("budgets-workspace"); return sel ? [...sel.options].map((o) => ({ value: o.value, text: (o.textContent || "").trim() })) : []; })()`);
  const second = opts.find((o) => /Second/.test(o.text)) || null;
  const beforeSwitch = budgetRequests.length;
  if (second) {
    await evaluate(cdp, sessionId, `(() => { const sel = document.getElementById("budgets-workspace"); sel.value = ${JSON.stringify(second.value)}; sel.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
  }
  await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && s.getAttribute("data-state") === "empty"); })()');
  await sleep(350);
  const switched = await evaluate(cdp, sessionId, `(() => { const s = document.querySelector("#route-view section.budgets-view"); const sel = document.getElementById("budgets-workspace"); return { hash: location.hash, state: s ? s.getAttribute("data-state") : null, value: sel ? sel.value : "", text: s ? (s.textContent || "") : "", announcer: document.getElementById("route-announcer").textContent }; })()`);
  const switchReqs = budgetRequests.slice(beforeSwitch);
  await setHash("#/budgets?workspace=missing_ws_cwp05");
  await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && s.getAttribute("data-state") === "not-found"); })()');
  await sleep(350);
  const notFound = await evaluate(cdp, sessionId, `(() => { const s = document.querySelector("#route-view section.budgets-view"); const a = s ? s.querySelector("a") : null; return { state: s ? s.getAttribute("data-state") : null, text: s ? (s.textContent || "") : "", linkHref: a ? a.getAttribute("href") : null, linkText: a ? (a.textContent || "").trim() : "", hash: location.hash }; })()`);
  const nfReq = budgetRequests.filter((r) => /missing_ws_cwp05/.test(r.path) || (r.method === "GET" && r.status === 404)).pop() || null;
  await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("signout-button"); if (b && !b.hidden) b.click(); return true; })()');
  const signedOutNow = Boolean(await waitFor('(() => window.Compass && window.Compass.state.status === "signed_out")()'));
  await sleep(300);
  const budgetAtSignout = budgetRequests.length;
  await setHash("#/budgets");
  await sleep(350);
  const signedOutView = await evaluate(cdp, sessionId, `(() => { const v = document.getElementById("route-view"); const s = v ? v.querySelector("section") : null; return { state: s ? s.getAttribute("data-state") : null, text: s ? (s.textContent || "") : "", routeId: v ? v.getAttribute("data-route-id") : null }; })()`);
  const afterSignoutReqs = budgetRequests.length - budgetAtSignout;
  // Restore the signed-in session so the later screenshot loop sees every page.
  await setHash("#/sign-in");
  await sleep(450);
  await evaluate(cdp, sessionId, `(() => { const e = document.getElementById("sign-in-email"); const p = document.getElementById("sign-in-password"); if (e && p) { e.value = ${JSON.stringify(loginEmail)}; p.value = ${JSON.stringify(loginPassword)}; const b = document.querySelector('#route-view button[type="submit"]'); if (b) b.click(); } return true; })()`);
  const backIn = Boolean(await waitFor('(() => window.Compass && window.Compass.state.status === "signed_in" && window.Compass.state.scopeLoaded)()'));
  await sleep(200);
  const allBudgetReqs = budgetRequests.slice();
  const badPaths = allBudgetReqs.filter((r) => !/^\/admin\/workspaces\/[A-Za-z0-9_-]{1,64}\/budgets$/.test(r.path));
  const badMethods = allBudgetReqs.filter((r) => r.method !== "GET" && r.method !== "PUT");
  const forbiddenRun = requests.filter((u) => /\/settings|\/budgets\/activity|\/admin\/usage|\/v1\//i.test(u));
  c28ok = Boolean(second) && switched.hash === "#/budgets?workspace=" + second.value && switched.state === "empty" && switched.value === second.value &&
    switched.text.includes("No workspace budgets set.") && switched.announcer.indexOf("Budgets") === 0 &&
    switchReqs.length === 1 && switchReqs[0].method === "GET" && switchReqs[0].path === "/admin/workspaces/" + second.value + "/budgets" &&
    notFound.state === "not-found" && notFound.text.includes("Workspace not found.") && notFound.linkHref === "#/budgets" && notFound.linkText === "Back to budgets" &&
    Boolean(nfReq && nfReq.method === "GET" && nfReq.status === 404) &&
    signedOutNow && signedOutView.state === "signed-out" && /Sign in to view this page\./.test(signedOutView.text) && afterSignoutReqs === 0 &&
    backIn && badPaths.length === 0 && badMethods.length === 0 && forbiddenRun.length === 0;
  c28detail = { options: opts, switched, switchReqs: switchReqs.map((r) => r.method + " " + r.path), notFound, nfReq: nfReq ? { method: nfReq.method, path: nfReq.path, status: nfReq.status } : null, signedOutNow, signedOutView, afterSignoutReqs, backIn, badPaths, badMethods, forbiddenRun, budgetReqs: allBudgetReqs.map((r) => r.method + " " + r.path) };
}
record(
  "C28",
  "Workspace switch updates the hash and reads the second workspace, unknown workspace id is a neutral 404 not-found state with a Back to budgets link, signed-out #/budgets makes no request and shows the sign-in prompt, only GET/PUT budgets paths in the whole run",
  c28ok,
  c28detail,
);

const EXPECTED_CHECKS = 28;

    if (results.length !== EXPECTED_CHECKS) {
      results.push({
        id: "Z0",
        title: "declared check census",
        ok: false,
        detail: `executed ${results.length} checks but EXPECTED_CHECKS is ${EXPECTED_CHECKS}`,
      });
    }

    if (args.shotsDir) {
      mkdirSync(args.shotsDir, { recursive: true });
      const shotTargets = [
        { name: "overview", url: base + "#/overview" },
        { name: "signin", url: base + "#/sign-in" },
        { name: "signup", url: base + "#/sign-up" },
        { name: "invitations", url: base + "#/invitations/accept" },
        { name: "design-system", url: new URL("design-system.html", base).href },
        { name: "keys-empty", url: base + "#/keys" },
      ];
      const capture = async (file) => {
        const shot = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false }, sessionId);
        writeFileSync(file, Buffer.from(shot.data, "base64"));
        console.log("SHOT " + file);
      };
      for (const theme of ["dark", "light"]) {
        for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
          await cdp.send("Emulation.setDeviceMetricsOverride", { width: viewport.width, height: viewport.height, deviceScaleFactor: 1, mobile: viewport.width < 600 }, sessionId);
          await cdp.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: theme }] }, sessionId);
          for (const target of shotTargets) {
            await cdp.send("Page.navigate", { url: target.url }, sessionId);
            await sleep(500);
            await capture(join(args.shotsDir, `portal-${target.name}-${theme}-${viewport.width}.png`));
          }
          if (signedIn) {
            await cdp.send("Page.navigate", { url: base + "#/overview" }, sessionId);
            await sleep(500);
            await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("scope-switcher"); if (b && !b.hidden) b.click(); return true; })()').catch(() => null);
            await sleep(150);
            await capture(join(args.shotsDir, `portal-scope-open-${theme}-${viewport.width}.png`));
            await evaluate(cdp, sessionId, 'document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); true').catch(() => null);
            for (const act of [{ name: "activity-overview", hash: "#/overview" }, { name: "activity-trends", hash: "#/activity?tab=trends" }, { name: "activity-explore", hash: "#/activity?tab=explore" }]) {
              await cdp.send("Page.navigate", { url: base + act.hash }, sessionId);
              await sleep(500);
              await capture(join(args.shotsDir, `portal-${act.name}-${theme}-${viewport.width}.png`));
            }
            // C-WP-04 keys states: reveal modal, detail, revoked (secret is cleared before any navigation; nothing secret is logged).
            await cdp.send("Page.navigate", { url: base + "#/keys" }, sessionId);
            await sleep(700);
            await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("keys-create"); if (b && !b.disabled) b.click(); return true; })()').catch(() => null);
            await sleep(250);
            await evaluate(cdp, sessionId, `(() => { const n = document.getElementById("key-name"); if (n) { n.value = "Screenshot " + Date.now(); n.dispatchEvent(new Event("input", { bubbles: true })); } const f = document.getElementById("keys-create-form"); if (f) f.requestSubmit(); return true; })()`).catch(() => null);
            await waitFor('(() => { const d = document.getElementById("key-reveal-dialog"); return Boolean(d && !d.hidden && document.getElementById("reveal-secret") && document.getElementById("reveal-secret").textContent); })()');
            await sleep(200);
            await capture(join(args.shotsDir, `portal-key-reveal-${theme}-${viewport.width}.png`));
            await evaluate(cdp, sessionId, `(() => { const el = document.getElementById("reveal-secret"); if (el) el.textContent = ""; const c = document.getElementById("reveal-stored"); const d = document.getElementById("reveal-done"); if (c && !c.checked) { c.checked = true; c.dispatchEvent(new Event("change", { bubbles: true })); } if (d && !d.disabled) d.click(); return true; })()`).catch(() => null);
            await sleep(700);
            const shotHref = await evaluate(cdp, sessionId, `(() => { const a = document.querySelector("#route-view .keys-table tbody tr a"); return a ? a.getAttribute("href") : ""; })()`).catch(() => "");
            if (shotHref && /^#\/keys\/[A-Za-z0-9_-]{1,64}$/.test(shotHref)) {
              await cdp.send("Page.navigate", { url: base + shotHref }, sessionId);
              await sleep(700);
              await capture(join(args.shotsDir, `portal-key-detail-${theme}-${viewport.width}.png`));
              await evaluate(cdp, sessionId, '(() => { const r = document.getElementById("key-revoke"); if (r && !r.disabled) r.click(); return true; })()').catch(() => null);
              await sleep(250);
              await evaluate(cdp, sessionId, `(() => { const i = document.getElementById("key-revoke-confirm"); const name = [...document.querySelectorAll("#route-view .key-meta dt")].find((dt) => (dt.textContent || "").trim() === "Name"); const val = name && name.nextElementSibling ? name.nextElementSibling.textContent : ""; if (i && val) { i.value = val; i.dispatchEvent(new Event("input", { bubbles: true })); } return val; })()`).catch(() => null);
              await sleep(150);
              await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("revoke-confirm"); if (c && !c.disabled) c.click(); return true; })()').catch(() => null);
              await sleep(800);
              await capture(join(args.shotsDir, `portal-key-revoked-${theme}-${viewport.width}.png`));
            }
            // C-WP-05 budgets states: empty (a workspace with no budgets), configured rows, edit dialog, remove confirmation.
            await cdp.send("Page.navigate", { url: base + "#/budgets" }, sessionId);
            await sleep(700);
            const budgetOpts = await evaluate(cdp, sessionId, `(() => { const s = document.querySelector("#route-view section.budgets-view"); const sel = document.getElementById("budgets-workspace"); return { state: s ? s.getAttribute("data-state") : null, value: sel ? sel.value : "", options: sel ? [...sel.options].map((o) => ({ value: o.value, text: (o.textContent || "").trim() })) : [] }; })()`).catch(() => null);
            const setBudgetWs = async (id) => {
              await evaluate(cdp, sessionId, `(() => { const sel = document.getElementById("budgets-workspace"); if (!sel) return false; sel.value = ${JSON.stringify(id)}; sel.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`).catch(() => null);
              await waitFor('(() => { const s = document.querySelector("#route-view section.budgets-view"); return Boolean(s && /^(ready|empty)$/.test(s.getAttribute("data-state") || "")); })()', 3000);
              await sleep(350);
            };
            if (budgetOpts && budgetOpts.options && budgetOpts.options.length > 1) {
              const emptyOpt = budgetOpts.options.find((o) => o.value !== budgetOpts.value) || null;
              if (emptyOpt) {
                await setBudgetWs(emptyOpt.value);
                await capture(join(args.shotsDir, `portal-budgets-empty-${theme}-${viewport.width}.png`));
                await setBudgetWs(budgetOpts.value);
              }
              await capture(join(args.shotsDir, `portal-budgets-configured-${theme}-${viewport.width}.png`));
              await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("budgets-add"); if (b && !b.disabled) b.click(); return true; })()').catch(() => null);
              await sleep(300);
              await capture(join(args.shotsDir, `portal-budgets-edit-${theme}-${viewport.width}.png`));
              await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("budget-edit-cancel"); if (c) c.click(); return true; })()').catch(() => null);
              await sleep(200);
              const removeShotId = await evaluate(cdp, sessionId, `(() => { const b = document.querySelector('#route-view .budget-actions button[id^="budget-remove-"]'); return b ? b.id : ""; })()`).catch(() => "");
              if (removeShotId) {
                await evaluate(cdp, sessionId, `(() => { const b = document.getElementById(${JSON.stringify(removeShotId)}); if (b && !b.disabled) b.click(); return true; })()`).catch(() => null);
                await sleep(300);
                await capture(join(args.shotsDir, `portal-budgets-remove-${theme}-${viewport.width}.png`));
                await evaluate(cdp, sessionId, '(() => { const c = document.getElementById("budget-remove-cancel"); if (c) c.click(); return true; })()').catch(() => null);
                await sleep(200);
              }
            }
          }
        }
        await cdp.send("Emulation.setEmulatedMedia", { features: [] }, sessionId);
        await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }, sessionId);
      }
    }

    const summary = {
      generatedAt: new Date().toISOString(),
      url: args.url,
      chrome: version.Browser,
      expectedChecks: EXPECTED_CHECKS,
      checks: results,
      passed: results.filter((r) => r.ok).length,
      failed: results.filter((r) => !r.ok).length,
      scope:
"Automated customer shell accessibility-tree inspection only. Not a human screen-reader pass; " +
"C-WP-02 auth/session/scope states, C-WP-03 Overview/Activity shell states, C-WP-04 Keys states against the accepted S2 tenant key routes (no live analytics: S5 absent, so C19 proves only the honest unavailable path) and C-WP-05 Budgets states against the accepted S3 workspace-budget GET/PUT routes only; no secret is retained in this output.",
    };
    if (args.outPath) {
      mkdirSync(dirname(args.outPath), { recursive: true });
      writeFileSync(args.outPath, JSON.stringify(summary, null, 2) + "\n");
      console.log("\nevidence written to " + args.outPath);
    }
    console.log(`\n${summary.passed}/${results.length} checks passed` + (summary.failed ? `, ${summary.failed} failed` : ""));
    return summary.failed ? 1 : 0;
  } finally {
    if (cdp) {
      try { await cdp.send("Browser.close"); } catch { /* socket may already be gone */ }
    }
    chrome.kill("SIGKILL");
    try { rmSync(profile, { recursive: true, force: true }); } catch { /* best effort */ }
  }
}

main()
  .then((code) => process.exit(code))
  .catch((err) => {
    console.error("setup error: " + (err && err.stack ? err.stack : String(err)));
    process.exit(2);
  });
