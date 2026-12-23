#!/usr/bin/env node
// TBR-19 Wave 2 evidence capture: every console view (22 declared, 21
// reachable at default flags, including Models) at 1440px and 390px, in dark
// and light theme, plus the open request drawer on Traces (deep link) and
// the Models detail on its second logical model. Read-only headless Chrome
// via CDP.
// Usage: node capture-wave2.mjs --url http://127.0.0.1:8099/admin/dashboard/ --key <admin key> --out <dir>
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
const VIEWS = ["overview", "routing", "latency", "errors", "tokens", "chains", "traces", "spend", "cooldowns", "protocol", "webhooks", "keys", "endpoints", "compare", "radar", "providers", "models", "flags", "tools", "playground", "seats", "plugins"];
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

const profile = mkdtempSync(join(tmpdir(), "p15-w1-shot-"));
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

const report = { url: URL0, capturedAt: new Date().toISOString(), combos: {}, consoleErrors: [], failedRequests: [] };
cdp.on("Runtime.exceptionThrown", (p) => report.consoleErrors.push(p.exceptionDetails.text + " " + ((p.exceptionDetails.exception && p.exceptionDetails.exception.description) || "")));
cdp.on("Network.responseReceived", (p) => {
  const u = p.response && p.response.url ? p.response.url : "";
  if (p.response && p.response.status >= 400 && u.includes("/admin/")) {
    report.failedRequests.push({ url: u, status: p.response.status });
  }
});

const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); return r.result ? r.result.value : null; };
const shot = async (file, fullPage = false) => { const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: fullPage }); writeFileSync(join(OUT, file), Buffer.from(r.data, "base64")); };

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

for (const combo of COMBOS) {
  const key = `${combo.theme}-${combo.width}`;
  report.combos[key] = {};
  await send("Emulation.setDeviceMetricsOverride", { width: combo.width, height: combo.height, deviceScaleFactor: combo.width === 390 ? 2 : 1, mobile: combo.mobile });
  await ev(`try{localStorage.setItem("sabiroute.theme", ${JSON.stringify(combo.theme)})}catch(e){}`);
  await send("Page.navigate", { url: URL0 });
  await sleep(3500);
  for (const v of VIEWS) {
    await ev(`location.hash = "#${v}"`);
    await sleep(800);
    await ev("window.scrollTo(0,0)");
    await sleep(150);
    const info = await ev(`(() => {
      const stage = document.getElementById("stage");
      const title = (stage.querySelector(".page-title") || {}).textContent || "";
      const verdict = (stage.querySelector(".verdict-line") || {}).textContent || "";
      const tables = [...stage.querySelectorAll("table")].length;
      const rows = [...stage.querySelectorAll("tbody tr")].length;
      const buttons = [...stage.querySelectorAll("button")].map(b => b.textContent.trim()).filter(Boolean);
      const dataTheme = document.documentElement.getAttribute("data-theme");
      const toggle = document.getElementById("rail-toggle");
      const toggleShown = !!toggle && getComputedStyle(toggle).display !== "none";
      const stageTop = Math.round(stage.getBoundingClientRect().top);
      const h1 = stage.querySelector(".page-title");
      const titleTop = h1 ? Math.round(h1.getBoundingClientRect().top) : null;
      return { title, verdict, dataTheme, toggleShown, stageTop, titleTop, tables, rows, buttons: buttons.slice(0, 24) };
    })()`);
    report.combos[key][v] = info;
    await shot(`${combo.theme}-${combo.width}-${v}.png`);
    if (v === "traces") {
      // WP-04 drawer open on the seeded fallback row (deep link), then close.
      await ev(`location.hash = "#requests/trc-fallback-002"`);
      await sleep(700);
      const dr = await ev(`(() => {
        const d = document.querySelector("#drawer-root .drawer[role=dialog]");
        const t = d ? document.getElementById(d.getAttribute("aria-labelledby")) : null;
        return t ? (t.textContent || "") : null;
      })()`);
      report.combos[key]["drawer"] = dr;
      await shot(`${combo.theme}-${combo.width}-traces-drawer.png`);
      await ev(`location.hash = "#traces"`);
      await sleep(300);
    }
    if (v === "models") {
      // WP-03: select the second logical model (coding) and capture detail.
      await ev(`(() => {
        const tabs = document.querySelectorAll('[role=tab]');
        if (tabs[1]) tabs[1].click();
        return true;
      })()`);
      await sleep(400);
      await shot(`${combo.theme}-${combo.width}-models-coding.png`);
    }
    if (combo.theme === "dark" && combo.width === 390 && NAV_OPEN_VIEWS.includes(v)) {
      await ev(`(() => { document.getElementById("rail-toggle").click(); return true; })()`);
      await sleep(450);
      await shot(`${combo.theme}-${combo.width}-${v}-nav-open.png`);
      await ev(`(() => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); return true; })()`);
      await sleep(300);
    }
  }
}

writeFileSync(join(OUT, "live-report.json"), JSON.stringify(report, null, 2));
console.log("captured", Object.keys(report.combos).length, "combos x", VIEWS.length, "views; consoleErrors:", report.consoleErrors.length, "failedAdminRequests:", report.failedRequests.length);
chrome.kill("SIGKILL");
