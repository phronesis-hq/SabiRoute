// Computed-layout audit for the Phase 15 dashboard against a seeded harness.
// Usage: node measure.mjs --url http://127.0.0.1:8098/admin/dashboard/ --key <admin key> --out <dir>
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const args = Object.fromEntries(process.argv.slice(2).reduce((a, v, i, arr) => {
  if (v.startsWith("--")) a.push([v.slice(2), arr[i + 1]]);
  return a;
}, []));
const URL0 = args.url || "http://127.0.0.1:8098/admin/dashboard/";
const KEY = args.key || "lantern-review-throwaway-key";
const OUT = resolve(args.out || ".");
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const profile = mkdtempSync(join(tmpdir(), "lantern-measure-"));
const child = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile,
  "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const portFile = join(profile, "DevToolsActivePort");
for (let i = 0; i < 100 && !existsSync(portFile); i++) await new Promise(r => setTimeout(r, 100));
const port = readFileSync(portFile, "utf8").split("\n")[0].trim();
const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener("open", r));
let seq = 0; const pending = new Map();
ws.addEventListener("message", ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((res, rej) => { const id = ++seq; pending.set(id, m => m.error ? rej(new Error(method + ": " + JSON.stringify(m.error))) : res(m.result)); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.text); return r.result.value; };
const wait = ms => new Promise(r => setTimeout(r, ms));
const shot = async (name, full) => { const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: !!full, ...(full ? await (async () => { const m = await send("Page.getLayoutMetrics"); return { clip: { x: 0, y: 0, width: m.cssContentSize.width, height: Math.min(m.cssContentSize.height, 6000), scale: 1 } }; })() : {}) }); writeFileSync(join(OUT, name), Buffer.from(r.data, "base64")); };

await send("Page.enable"); await send("Network.enable"); await send("Runtime.enable");
const combos = [["dark", 1440, 1], ["light", 1440, 1], ["dark", 390, 2], ["light", 390, 2]];
const report = { url: URL0, checks: {}, shots: [] };

const MEASURE = `(() => {
  const vw = window.innerWidth;
  const r = (sel) => { const n = document.querySelector(sel); if (!n) return null; const b = n.getBoundingClientRect(); return { x: +b.x.toFixed(1), y: +b.y.toFixed(1), w: +b.width.toFixed(1), h: +b.height.toFixed(1), right: +b.right.toFixed(1), bottom: +b.bottom.toFixed(1) }; };
  const overlap = (a, b) => { if (!a || !b) return false; return a.x < b.right && b.x < a.right && a.y < b.bottom && b.y < a.bottom; };
  const pre = document.querySelector(".qs-snippet");
  const btn = [...document.querySelectorAll(".panel-head .btn")].find(n => /Open table/.test(n.textContent));
  const title = btn ? btn.closest(".panel-head").querySelector(".panel-title") : null;
  const headOfBtn = btn ? btn.closest(".panel-head") : null;
  const preTitle = headOfBtn ? headOfBtn.querySelector(".panel-title") : null;
  const copyBtn = document.querySelector(".qs-copy-row .copy");
  const qsPanel = copyBtn ? copyBtn.closest(".panel") : null;
  const overflowEls = [...document.querySelectorAll("body *")].filter(n => { const b = n.getBoundingClientRect(); return b.width > 0 && b.right > vw + 1 && getComputedStyle(n).position !== "fixed"; }).slice(0, 6).map(n => (n.className && n.className.baseVal !== undefined ? n.tagName + "." + n.className.baseVal : n.tagName + "." + (typeof n.className === "string" ? n.className : "")) + "@" + Math.round(n.getBoundingClientRect().right));
  const mf = [...document.querySelectorAll(".map-filter label")];
  const mfBox = r(".map-filter");
  const legend = r(".topo-legend");
  const svg = r(".topo-svg");
  const spineNames = [...document.querySelectorAll(".spine-name")].map(n => { const b = n.getBoundingClientRect(); return { t: n.textContent, right: +b.right.toFixed(1) }; });
  const latTable = [...document.querySelectorAll(".panel")].find(p => /Latency/.test(p.querySelector(".panel-title")?.textContent || ""));
  const latBadges = latTable ? latTable.querySelectorAll(".badge.unknown").length : null;
  const latDash = latTable ? [...latTable.querySelectorAll("tbody td:nth-child(2)")].filter(td => td.textContent.trim() === "—").length : null;
  return {
    vw: vw, docScrollW: document.documentElement.scrollWidth, bodyScrollW: document.body.scrollWidth,
    topbar: r(".topbar"), topbarRight: r(".topbar-right"),
    qsSnippet: pre ? { clientW: pre.clientWidth, scrollW: pre.scrollWidth, rect: r(".qs-snippet"), inHead: !!(qsPanel && copyBtn.closest(".panel-head")) } : null,
    routesBtn: btn ? { rect: r(".panel-head .btn"), overlapTitle: overlap(r(".panel-head .btn"), preTitle && preTitle.getBoundingClientRect ? (() => { const b = preTitle.getBoundingClientRect(); return { x: b.x, y: b.y, right: b.right, bottom: b.bottom }; })() : null), sameRow: preTitle ? Math.abs(preTitle.getBoundingClientRect().y - btn.getBoundingClientRect().y) < 30 : null } : null,
    mapFilter: mfBox ? { rect: mfBox, labels: mf.length, labelH: mf.map(l => +l.getBoundingClientRect().height.toFixed(1)), checkedBg: (() => { const c = mf.find(l => l.querySelector("input:checked")); return c ? getComputedStyle(c).backgroundColor : null; })(), radiosVisible: mf.filter(l => { const i = l.querySelector("input"); const b = i.getBoundingClientRect(); return b.width > 4 && getComputedStyle(i).opacity !== "0"; }).length, overflowsPanel: mf.some(l => l.getBoundingClientRect().right > (mfBox.right + 1)) } : null,
    legend: legend, svg: svg, legendOverlapsSvg: overlap(legend, svg), spineMaxRight: spineNames.length ? Math.max(...spineNames.map(s => s.right)) : null,
    epChips: document.querySelectorAll(".ep-chip").length, epText: (document.querySelector(".ep-chips")?.textContent || "").slice(0, 120),
    latencyBadgesUnknown: latBadges, latencyDashCells: latDash,
    homeTwo: [...document.querySelectorAll(".home-row.two > .panel")].map(p => +p.getBoundingClientRect().height.toFixed(1)),
    nodeLabelFill: (() => { const n = document.querySelector(".node-label"); return n ? getComputedStyle(n).fill : null; })(),
    nodeEdge: (() => { const n = document.querySelector(".node.up rect"); return n ? getComputedStyle(n).stroke : null; })(),
    overflowEls
  };
})()`;

for (const [theme, w, dpr] of combos) {
  await send("Emulation.setDeviceMetricsOverride", { width: w, height: 900, deviceScaleFactor: dpr, mobile: w < 500 });
  await send("Page.navigate", { url: URL0 + "#overview" });
  await wait(1800);
  await evaluate(`(() => { sessionStorage.setItem("sabiroute.console.admincredential", ${JSON.stringify(KEY)}); localStorage.setItem("sabiroute.theme", ${JSON.stringify(theme)}); localStorage.setItem("sabiroute.mapFilter", "all"); return true; })()`);
  await send("Page.reload", { ignoreCache: true });
  await wait(2600);
  for (const view of ["overview", "latency", "routes"]) {
    await evaluate(`(() => { window.location.hash = "#${view}"; return true; })()`);
    await wait(view === "overview" ? 400 : 900);
    const m = await evaluate(MEASURE);
    report.checks[`${theme}-${w}-${view}`] = m;
    const name = `${theme}-${w}-${view}.png`;
    await shot(name, view === "overview" || view === "latency" || view === "routes");
    report.shots.push(name);
  }
}

// Error state: block several admin reads so the topbar shows the unavailable state.
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send("Network.setCacheDisabled", { cacheDisabled: true });
await send("Network.setBlockedURLs", { urls: ["*/admin/costs*", "*/admin/usage*", "*/admin/api-keys*", "*/admin/errors*", "*/admin/pricing*"] });
await send("Page.reload", { ignoreCache: true });
await wait(3200);
const errM = await evaluate(MEASURE);
report.checks["dark-1440-errorstate"] = errM;
await shot("dark-1440-errorstate.png", false);
report.shots.push("dark-1440-errorstate.png");
await send("Network.setBlockedURLs", { urls: [] });

// Panel crops for visual review (viewport-independent element clips).
const crop = async (name, sel) => {
  const b = await evaluate(`(() => { const n = document.querySelector(${JSON.stringify(sel)}); if (!n) return null; n.scrollIntoView({ block: "start" }); const r = n.getBoundingClientRect(); return { x: Math.max(0, r.x + window.scrollX), y: r.y + window.scrollY, width: r.width, height: r.height }; })()`);
  if (!b) { return; }
  const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { x: b.x, y: b.y, width: b.width, height: Math.min(b.height, 1200), scale: 1 } });
  writeFileSync(join(OUT, name), Buffer.from(r.data, "base64"));
  report.shots.push(name);
};
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await evaluate(`(() => { window.location.hash = "#overview"; return true; })()`);
await wait(900);
await crop("crop-1440-topology.png", ".panel");
await crop("crop-1440-quickstart.png", ".home-row.two .panel:nth-child(2)");
await crop("crop-1440-routestop.png", ".home-row.two + .panel, .panel:has(.btn[href='#routing'])");
await evaluate(`(() => { window.location.hash = "#latency"; return true; })()`);
await wait(900);
await crop("crop-1440-latency.png", ".stage .panel");
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 2, mobile: true });
await evaluate(`(() => { window.location.hash = "#overview"; return true; })()`);
await wait(900);
await crop("crop-390-topology.png", ".panel");
await crop("crop-390-quickstart.png", ".home-row.two .panel:nth-child(2)");

writeFileSync(join(OUT, "measure-report.json"), JSON.stringify(report, null, 2));
console.log(JSON.stringify(Object.fromEntries(Object.entries(report.checks).map(([k, v]) => [k, {
  overflow: v.docScrollW - v.vw, topbarH: v.topbar && v.topbar.h, qsScroll: v.qsSnippet && [v.qsSnippet.clientW, v.qsSnippet.scrollW, v.qsSnippet.inHead],
  btn: v.routesBtn && [v.routesBtn.overlapTitle, v.routesBtn.sameRow, v.routesBtn.rect && v.routesBtn.rect.x, v.routesBtn.rect && v.routesBtn.rect.right],
  mf: v.mapFilter && [v.mapFilter.labels, v.mapFilter.radiosVisible, v.mapFilter.overflowsPanel, v.mapFilter.checkedBg],
  legendSvgOverlap: v.legendOverlapsSvg, spineMaxRight: v.spineMaxRight, epChips: v.epChips, epText: v.epText,
  latUnknown: v.latencyBadgesUnknown, latDash: v.latencyDashCells, overflowEls: v.overflowEls
}])), null, 1));
ws.close(); child.kill();
