#!/usr/bin/env node
// Read-only live capture of the Phase 15 admin console (headless Chrome via CDP).
// Usage: node live-capture.mjs --url http://127.0.0.1:8099/admin/dashboard/ --key <admin key> --out <dir>
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const argv = process.argv.slice(2);
const arg = (n, d) => { const i = argv.indexOf("--" + n); return i >= 0 ? argv[i + 1] : d; };
const URL0 = arg("url", "http://127.0.0.1:8099/admin/dashboard/");
const KEY = arg("key", "");
const OUT = arg("out", ".");
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const VIEWS = ["overview","routing","latency","errors","tokens","chains","traces","spend","cooldowns","protocol","webhooks","keys","endpoints","compare","radar","providers","flags","tools","playground","seats","plugins"];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.pending = new Map(); this.handlers = new Map();
    ws.addEventListener("message", (ev) => { const m = JSON.parse(ev.data);
      if (m.id !== undefined) { const p = this.pending.get(m.id); if (p) { this.pending.delete(m.id); m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result); } }
      else { for (const h of this.handlers.get(m.method) || []) h(m.params); } }); }
  send(method, params = {}, sessionId) { const id = ++this.id; const payload = { id, method, params }; if (sessionId) payload.sessionId = sessionId;
    this.ws.send(JSON.stringify(payload)); return new Promise((res, rej) => { this.pending.set(id, { resolve: res, reject: rej }); setTimeout(() => { if (this.pending.delete(id)) rej(new Error("timeout " + method)); }, 30000); }); }
  on(m, fn) { const l = this.handlers.get(m) || []; l.push(fn); this.handlers.set(m, l); }
}
const profile = mkdtempSync(join(tmpdir(), "p15-shot-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile, "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars", "--window-size=1440,1000", "about:blank"], { stdio: "ignore" });
const portFile = join(profile, "DevToolsActivePort");
const dl = Date.now() + 15000; while (!existsSync(portFile) && Date.now() < dl) await sleep(100);
const port = readFileSync(portFile, "utf8").split("\n")[0].trim();
const ver = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
const ws = new WebSocket(ver.webSocketDebuggerUrl); await new Promise((r, j) => { ws.addEventListener("open", r, { once: true }); ws.addEventListener("error", j, { once: true }); });
const cdp = new CDP(ws);
const tgt = await cdp.send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await cdp.send("Target.attachToTarget", { targetId: tgt.targetId, flatten: true });
const S = sessionId;
const send = (m, p = {}) => cdp.send(m, p, S);
await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
await send("Page.navigate", { url: URL0 });
await sleep(2500);
await send("Runtime.evaluate", { expression: `sessionStorage.setItem("sabiroute.console.admincredential", ${JSON.stringify(KEY)})` });
await send("Page.navigate", { url: URL0 });
await sleep(4000);

const ev = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); return r.result ? r.result.value : null; };
const shot = async (file, fullPage = false) => { const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: fullPage }); writeFileSync(join(OUT, file), Buffer.from(r.data, "base64")); };

const report = { url: URL0, capturedAt: new Date().toISOString(), views: {}, consoleErrors: [], failedRequests: [] };
cdp.on("Runtime.exceptionThrown", (p) => report.consoleErrors.push(p.exceptionDetails.text + " " + (p.exceptionDetails.exception && p.exceptionDetails.exception.description || "")));

for (const v of VIEWS) {
  await ev(`location.hash = "#${v}"`);
  await sleep(900);
  // scroll top for a consistent frame
  await ev("window.scrollTo(0,0)");
  await sleep(200);
  const info = await ev(`(() => {
    const stage = document.getElementById("stage");
    const view = (window.VIEWS||[]).filter(x => x.id === ${JSON.stringify(v)})[0] || null;
    const panels = [...stage.querySelectorAll("section, .panel, [data-freshness]")].map(n => (n.getAttribute("aria-label") || (n.querySelector(".panel-title") && n.querySelector(".panel-title").textContent) || n.className || n.tagName).trim()).filter(Boolean);
    const heads = [...stage.querySelectorAll("h1,h2,h3")].map(h => h.tagName + ":" + h.textContent.trim()).slice(0, 30);
    const chips = [...stage.querySelectorAll(".ep-chip")].map(c => c.textContent.trim());
    const title = (stage.querySelector(".page-title") || {}).textContent || "";
    const sub = (stage.querySelector(".page-sub") || {}).textContent || "";
    const verdict = (stage.querySelector(".verdict-line") || {}).textContent || "";
    const status = (stage.querySelector(".statusline-sentence") || {}).textContent || "";
    const tables = [...stage.querySelectorAll("table")].length;
    const rows = [...stage.querySelectorAll("tbody tr")].length;
    const buttons = [...stage.querySelectorAll("button")].map(b => b.textContent.trim()).filter(Boolean).slice(0,20);
    const hiddenNote = (stage.innerText.match(/requires|off|disabled|not enabled|flag/gi) || []).slice(0,6);
    return { title, sub, verdict, status, panels, heads, epChips: chips, tables, rows, buttons, hiddenNote, textLen: stage.innerText.length, text: stage.innerText.slice(0, 1800) };
  })()`);
  report.views[v] = info;
  await shot(`view-${v}.png`);
  if (v === "overview") await shot("view-overview-full.png", true);
}
// light theme snapshot of overview
await ev(`location.hash = "#overview"`); await sleep(700);
await ev(`try{localStorage.setItem("sabiroute.theme","light")}catch(e){}`); await send("Page.navigate", { url: URL0 }); await sleep(3500);
await shot("view-overview-light.png");
// narrow 390px
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await sleep(1500); await shot("view-overview-narrow.png");
writeFileSync(join(OUT, "live-report.json"), JSON.stringify(report, null, 2));
console.log("captured", Object.keys(report.views).length, "views; errors:", report.consoleErrors.length);
chrome.kill("SIGKILL");
