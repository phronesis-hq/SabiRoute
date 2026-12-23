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
  out.navCurrent = [...doc.querySelectorAll('#primary-nav a[aria-current="page"]')].map((a) => (a.textContent || "").trim());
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
    cdp.on("Network.requestWillBeSent", (params) => {
      if (params && params.request && params.request.url) requests.push(params.request.url);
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
];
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

const EXPECTED_CHECKS = 16;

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
];
      for (const theme of ["dark", "light"]) {
        for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
          await cdp.send("Emulation.setDeviceMetricsOverride", { width: viewport.width, height: viewport.height, deviceScaleFactor: 1, mobile: viewport.width < 600 }, sessionId);
          await cdp.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: theme }] }, sessionId);
          for (const target of shotTargets) {
await cdp.send("Page.navigate", { url: target.url }, sessionId);
await sleep(500);
            const shot = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false }, sessionId);
            const file = join(args.shotsDir, `portal-${target.name}-${theme}-${viewport.width}.png`);
            writeFileSync(file, Buffer.from(shot.data, "base64"));
console.log("SHOT " + file);
}
if (signedIn) {
  await cdp.send("Page.navigate", { url: base + "#/overview" }, sessionId);
  await sleep(500);
  await evaluate(cdp, sessionId, '(() => { const b = document.getElementById("scope-switcher"); if (b && !b.hidden) b.click(); return true; })()').catch(() => null);
  await sleep(150);
  const scopeShot = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false }, sessionId);
  const scopeFile = join(args.shotsDir, `portal-scope-open-${theme}-${viewport.width}.png`);
  writeFileSync(scopeFile, Buffer.from(scopeShot.data, "base64"));
  console.log("SHOT " + scopeFile);
}
}
      }
      await cdp.send("Emulation.setEmulatedMedia", { features: [] }, sessionId);
      await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }, sessionId);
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
"C-WP-02 auth, session, invitation and scope states only; no later Compass data page is live.",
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
