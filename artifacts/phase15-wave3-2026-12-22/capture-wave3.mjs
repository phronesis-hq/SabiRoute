#!/usr/bin/env node
// TBR-19 Wave 3 evidence capture: the 17 destinations and the 6 Routes tabs
// at 1440px and 390px, in dark and light theme — (17 + 6) x 4 = 92 images.
// Read-only headless Chrome via CDP against the live UI harness.
// Usage: node capture-wave3.mjs --url http://127.0.0.1:8099/admin/dashboard/ --key <admin key> --out <dir>
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const argv = process.argv.slice(2);
const arg = (n, d) => { const i = argv.indexOf("--" + n); return i >= 0 ? argv[i + 1] : d; };
const URL0 = arg("url", "http://127.0.0.1:8099/admin/dashboard/");
const KEY = arg("key", "");
const OUT = arg("out", ".");
const CHROME = process.env.PHASE15_CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const VIEWS = ["overview", "traces", "errors", "latency", "routes", "models", "tokens", "spend", "keys", "endpoints", "flags", "playground", "seats", "plugins", "protocol", "webhooks", "compare"];
const NAV_OPEN_VIEWS = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
mkdirSync(OUT, { recursive: true });

class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map(); this.handlers = new Map();
    ws.addEventListener("message", (ev) => {
      const m = JSON.parse(ev.data);
      if (m.id !== undefined) {
        const p = this.pending.get(m.id);
        if (p) { this.pending.delete(m.id); m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result); }
      } else { for (const h of this.handlers.get(m.method) || []) h(m.params); }
    });
  }
  send(method, params = {}, sessionId) {
    const id = ++this.id; const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    this.ws.send(JSON.stringify(payload));
    return new Promise((res, rej) => {
      this.pending.set(id, { resolve: res, reject: rej });
      setTimeout(() => { if (this.pending.delete(id)) rej(new Error("timeout " + method)); }, 30000);
    });
  }
  on(m, fn) { const l = this.handlers.get(m) || []; l.push(fn); this.handlers.set(m, l); }
}

const profile = mkdtempSync(join(tmpdir(), "p15-w3-shot-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "--window-size=1440,1000", "about:blank"], { stdio: "ignore" });
const portFile = join(profile, "DevToolsActivePort");
const dl = Date.now() + 15000; while (!existsSync(portFile) && Date.now() < dl) await sleep(100);
const port = readFileSync(portFile, "utf8").split("\n")[0].trim();
const ver = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
const ws = new WebSocket(ver.webSocketDebuggerUrl);
await new Promise((r, j) => { ws.addEventListener("open", r, { once: true }); ws.addEventListener("error", j, { once: true }); });
const cdp = new CDP(ws);
const tgt = await cdp.send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await cdp.send("Target.attachToTarget", { targetId: tgt.targetId, flatten: true });
const S = sessionId;
const send = (m, p = {}) => cdp.send(m, p, S);
await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable");


const TABS = ["deployments", "radar", "providers", "cooldowns", "chains", "capabilities"];
const report = { url: URL0, capturedAt: new Date().toISOString(), matrix: { destinations: VIEWS.length, tabs: TABS.length, combos: 4 }, combos: {}, consoleErrors: [], failedRequests: [] };
cdp.on("Runtime.exceptionThrown", (p) => report.consoleErrors.push(p.exceptionDetails.text + " " + ((p.exceptionDetails.exception && p.exceptionDetails.exception.description) || "")));
cdp.on("Network.responseReceived", (p) => {
  const u = p.response && p.response.url ? p.response.url : "";
  if (p.response && p.response.status >= 400 && u.includes("/admin/")) {
    report.failedRequests.push({ url: u, status: p.response.status });
  }
});

const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); return r.result ? r.result.value : null; };
const shot = async (file) => { const r = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(join(OUT, file), Buffer.from(r.data, "base64")); };

await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
await send("Page.navigate", { url: URL0 });
await sleep(2500);
await ev(`sessionStorage.setItem("sabiroute.console.admincredential", ${JSON.stringify(KEY)})`);
// The first unauthenticated page load (before the key is in sessionStorage)
// legitimately 401s every admin read; the recorded report starts after auth.
report.failedRequests.length = 0;
report.consoleErrors.length = 0;

const COMBOS = [
  { theme: "dark", width: 1440, height: 1000, mobile: false },
  { theme: "light", width: 1440, height: 1000, mobile: false },
  { theme: "dark", width: 390, height: 844, mobile: true },
  { theme: "light", width: 390, height: 844, mobile: true },
];

const INFO = `(() => {
  const stage = document.getElementById("stage");
  const title = (stage.querySelector(".page-title") || {}).textContent || "";
  const verdict = (stage.querySelector(".verdict-line") || {}).textContent || "";
  const tables = stage.querySelectorAll("table").length;
  const rows = stage.querySelectorAll("tbody tr").length;
  const panels = Array.from(stage.querySelectorAll("section.panel h2.panel-title")).map((h) => (h.textContent || "").trim());
  const sel = document.querySelector('[role="tablist"][aria-label="Routes sections"] [role="tab"][aria-selected="true"]');
  const nav = document.querySelector(".nav-item[aria-current=\\"page\\"]");
  const dataTheme = document.documentElement.getAttribute("data-theme");
  const text3 = getComputedStyle(document.documentElement).getPropertyValue("--text-3").trim();
  return {
    title, verdict, dataTheme, text3, panels, tables, rows,
    routesTab: sel ? sel.id : null,
    activeNav: nav ? nav.getAttribute("data-a11y-key") : null,
    hash: window.location.hash,
  };
})()`;

const count = { shots: 0 };
for (const combo of COMBOS) {
  const key = `${combo.theme}-${combo.width}`;
  report.combos[key] = { views: {}, tabs: {} };
  await send("Emulation.setDeviceMetricsOverride", { width: combo.width, height: combo.height, deviceScaleFactor: combo.width === 390 ? 2 : 1, mobile: combo.mobile });
  await ev(`try{localStorage.setItem("sabiroute.theme", ${JSON.stringify(combo.theme)})}catch(e){}`);
  await send("Page.navigate", { url: URL0 });
  await sleep(3500);
  for (const v of VIEWS) {
    await ev(`location.hash = "#${v}"`);
    await sleep(800);
    await ev("window.scrollTo(0,0)");
    await sleep(150);
    report.combos[key].views[v] = await ev(INFO);
    await shot(`${combo.theme}-${combo.width}-${v}.png`); count.shots += 1;
  }
  for (const t of TABS) {
    await ev(`location.hash = "#routes?tab=${t}"`);
    await sleep(800);
    await ev("window.scrollTo(0,0)");
    await sleep(150);
    report.combos[key].tabs[t] = await ev(INFO);
    await shot(`${combo.theme}-${combo.width}-routes-${t}.png`); count.shots += 1;
  }
}

report.shots = count.shots;
writeFileSync(join(OUT, "live-report.json"), JSON.stringify(report, null, 2));
console.log("captured", count.shots, "shots:", Object.keys(report.combos).length, "combos x", VIEWS.length, "destinations +", TABS.length, "tabs; consoleErrors:", report.consoleErrors.length, "failedAdminRequests:", report.failedRequests.length);
chrome.kill("SIGKILL");
