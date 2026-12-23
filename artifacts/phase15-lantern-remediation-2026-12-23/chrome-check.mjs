// Live Chrome verification of the Phase 15 dashboard against the seeded harness.
// Usage: node chrome-check.mjs --url http://127.0.0.1:8098/admin/dashboard/ --key <admin key> --out <dir>
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const args = Object.fromEntries(process.argv.slice(2).reduce((a, v, i, arr) => {
  if (v.startsWith("--")) a.push([v.slice(2), arr[i + 1]]);
  return a;
}, []));
const URL0 = args.url || "http://127.0.0.1:8098/admin/dashboard/";
const KEY = args.key || "lantern-review-throwaway-key";
const OUT = resolve(args.out || "chrome-check");
const REPO = resolve(import.meta.dirname, "../..");
const SHOTS = join(OUT, "shots"), MOTION = join(OUT, "motion");
for (const d of [OUT, SHOTS, MOTION]) mkdirSync(d, { recursive: true });

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const profile = mkdtempSync(join(tmpdir(), "lantern-check-"));
const child = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile,
  "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const portFile = join(profile, "DevToolsActivePort");
for (let i = 0; i < 100 && !existsSync(portFile); i++) await new Promise(r => setTimeout(r, 100));
const port = readFileSync(portFile, "utf8").split("\n")[0].trim();
const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener("open", r));
let seq = 0; const pending = new Map(); const events = [];
ws.addEventListener("message", ev => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); return; }
  if (m.method === "Runtime.consoleAPICalled" && ["error", "warning", "assert"].includes(m.params.type))
    events.push({ kind: "console." + m.params.type, text: m.params.args.map(a => a.value ?? a.description ?? "").join(" ").slice(0, 400) });
  if (m.method === "Runtime.exceptionThrown")
    events.push({ kind: "exception", text: (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text || "").slice(0, 400) });
  if (m.method === "Log.entryAdded" && ["error", "warning"].includes(m.params.entry.level))
    events.push({ kind: "log." + m.params.entry.level, text: (m.params.entry.text + " " + (m.params.entry.url || "")).slice(0, 400) });
  if (m.method === "Page.screencastFrame") { screencast.push({ data: m.params.data, ts: m.params.metadata.timestamp }); if (screencastCap && screencast.length > screencastCap) screencast.shift(); const id = ++seq; ws.send(JSON.stringify({ id, method: "Page.screencastFrameAck", params: { sessionId: m.params.sessionId } })); }
if (m.method === "Fetch.requestPaused" && fetchListener) { fetchListener(m.params); }
});
const screencast = [];
let screencastCap = 0; let fetchListener = null;
const send = (method, params = {}) => Promise.race([new Promise((res, rej) => { const id = ++seq; pending.set(id, m => m.error ? rej(new Error(method + ": " + JSON.stringify(m.error))) : res(m.result)); ws.send(JSON.stringify({ id, method, params })); }), new Promise((_, rej) => setTimeout(() => rej(new Error("TIMEOUT " + method + " " + JSON.stringify(params).slice(0, 80))), 25000))]);
const evaluate = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + " " + (r.exceptionDetails.exception?.description || "")); return r.result.value; };
const wait = ms => new Promise(r => setTimeout(r, ms));
const sha = (s) => createHash("sha256").update(s).digest("hex").slice(0, 16);
const fullShot = async (name) => {
  const m = await send("Page.getLayoutMetrics");
  const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { x: 0, y: 0, width: m.cssContentSize.width, height: Math.min(m.cssContentSize.height, 14000), scale: 1 } });
  writeFileSync(join(SHOTS, name), Buffer.from(r.data, "base64"));
};
const viewShot = async (name) => {
  const r = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(SHOTS, name), Buffer.from(r.data, "base64"));
};

await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable"); await send("Network.enable"); await send("Network.setCacheDisabled", { cacheDisabled: true });
await send("Browser.grantPermissions", { origin: new URL(URL0).origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] }).catch(() => {});
await send("Page.addScriptToEvaluateOnNewDocument", { source: `try { sessionStorage.setItem("sabiroute.console.admincredential", ${JSON.stringify(KEY)}); } catch (e) {}` });
const INLINE = `(() => { const s = [...document.querySelectorAll("script")]; return { srcs: s.map(n => n.getAttribute("src") || "(inline)"), inline: s.filter(n => !n.getAttribute("src")).length }; })()`;

const report = { url: URL0, startedAt: new Date().toISOString(), freshness: {}, checks: {}, events: [], shots: [], motion: {}, focus: {}, reducedMotion: {}, aria: {}, delta: {} };

const PROBE = `(() => {
  const vw = window.innerWidth;
  const box = (n) => { if (!n) return null; const b = n.getBoundingClientRect(); return { x: +b.x.toFixed(1), y: +b.y.toFixed(1), w: +b.width.toFixed(1), h: +b.height.toFixed(1), right: +b.right.toFixed(1), bottom: +b.bottom.toFixed(1) }; };
  const overlap = (a, b) => !!a && !!b && a.x < b.right && b.x < a.right && a.y < b.bottom && b.y < a.bottom;
  const q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const pre = q(".qs-snippet");
  const openBtn = qa(".panel-head .btn").find(n => /Open table/.test(n.textContent));
  const openTitle = openBtn ? openBtn.closest(".panel-head").querySelector(".panel-title") : null;
  const copyBtn = q(".qs-copy-row .copy");
  const mf = qa(".map-filter label");
  const mfBox = box(q(".map-filter")), legend = box(q(".topo-legend")), svg = box(q(".topo-svg"));
  const spines = qa(".spine-name").map(n => ({ t: n.textContent, right: +n.getBoundingClientRect().right.toFixed(1), left: +n.getBoundingClientRect().left.toFixed(1) }));
  const nodeFills = {}; qa(".topo-svg .node").forEach(n => { const cls = [...n.classList].find(c => c !== "node" && c !== "spine-row") || "plain"; const t = n.querySelector(".node-label") || n.querySelector(".spine-name"); if (t && !nodeFills[cls]) nodeFills[cls] = { fill: getComputedStyle(t).fill, weight: getComputedStyle(t).fontWeight }; });
  const edges = {}; qa(".topo-svg .spoke").forEach(s => { const cls = [...s.classList].find(c => c !== "spoke") || "plain"; if (!edges[cls]) edges[cls] = { stroke: getComputedStyle(s).stroke, opacity: getComputedStyle(s).strokeOpacity }; });
  const latPanel = qa(".panel").find(p => /Latency/.test(p.querySelector(".panel-title")?.textContent || ""));
  const reqWrap = q(".req-table") ? q(".req-table").closest(".table-wrap") : null;
  const reqThs = qa(".req-table th").map(th => ({ t: th.textContent.trim(), x: +th.getBoundingClientRect().x.toFixed(1), right: +th.getBoundingClientRect().right.toFixed(1) }));
  const reqGaps = reqThs.slice(1).map((th, i) => +(th.x - reqThs[i].right).toFixed(1));
  const reqTable = box(q(".req-table"));
  const anims = document.getAnimations().map(a => { const t = a.effect && a.effect.target; const nm = t ? (t.className && t.className.baseVal !== undefined ? t.className.baseVal : t.className) : ""; const cs = a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming() : {}; return { name: a.animationName || a.transitionProperty, target: String(nm).slice(0, 60), iterations: cs.iterations === Infinity ? "Infinity" : cs.iterations, duration: cs.duration, state: a.playState }; });
  const infinite = anims.filter(a => a.iterations === "Infinity");
  const liveDot = q(".live .dot");
  return {
    vw, docScrollW: document.documentElement.scrollWidth, pageOverflow: document.documentElement.scrollWidth - vw,
    title: document.title,
    scriptSrc: q("script[src]") ? q("script[src]").getAttribute("src") : null,
inlineScripts: qa("script").filter(s => !s.getAttribute("src")).length,
scriptSrcs: qa("script").map(s => s.getAttribute("src") || "(inline)"),
favicon: q("link[rel=icon]") ? q("link[rel=icon]").getAttribute("href") : null,
    cssHrefs: qa("link[rel=stylesheet]").map(l => l.getAttribute("href")),
    resources: performance.getEntriesByType("resource").filter(r => /dashboard\.(js|css)/.test(r.name)).map(r => ({ name: r.name, transferSize: Math.round(r.transferSize), decoded: Math.round(r.decodedBodySize) })),
    epChips: qa(".ep-chip").length, epText: (q(".ep-chips")?.textContent || "").slice(0, 140),
    topbarH: box(q(".topbar"))?.h,
    nodeFills, edges,
    legendSvgOverlap: overlap(legend, svg), legend: legend, svg: svg, spineMaxRight: spines.length ? Math.max(...spines.map(s => s.right)) : null,
    homeTwo: qa(".home-row.two > .panel").map(p => +p.getBoundingClientRect().height.toFixed(1)),
    usageCard: box(qa(".home-row.two > .panel")[0]), quickCard: box(qa(".home-row.two > .panel")[1]),
    qs: pre ? { clientW: pre.clientWidth, scrollW: pre.scrollWidth, bodyH: pre.scrollHeight, clientH: pre.clientHeight } : null,
    copyBtn: copyBtn ? { text: copyBtn.textContent.trim(), visible: !!copyBtn.getClientRects().length } : null,
    openTable: openBtn ? { overlapTitle: overlap(box(openBtn), box(openTitle)), sameRow: Math.abs(box(openBtn).y - box(openTitle).y) < 6, rect: box(openBtn) } : null,
    mapFilter: mfBox ? { labels: mf.length, minH: Math.min(...mf.map(l => l.getBoundingClientRect().height)), radiosVisible: qa(".map-filter input").filter(i => i.getClientRects().length && getComputedStyle(i).visibility !== "hidden" && +getComputedStyle(i).opacity !== 0 && i.getBoundingClientRect().width > 2).length, checked: (() => { const c = mf.find(l => l.querySelector("input:checked")); return c ? { text: c.textContent.trim(), bg: getComputedStyle(c).backgroundColor, color: getComputedStyle(c).color } : null; })(), legend: q(".map-filter legend")?.textContent || q(".map-filter")?.textContent.slice(0, 60), fieldset: q(".map-filter")?.tagName, groupRole: q(".map-filter")?.getAttribute("role") } : null,
    latency: latPanel ? { unknownBadges: latPanel.querySelectorAll(".badge.unknown").length, dashCells: [...latPanel.querySelectorAll("tbody td:nth-child(2)")].filter(td => td.textContent.trim() === "—").length, rows: latPanel.querySelectorAll("tbody tr").length } : null,
    req: reqWrap ? { inWrap: true, wrapClientW: reqWrap.clientWidth, wrapScrollW: reqWrap.scrollWidth, scrolls: reqWrap.scrollWidth > reqWrap.clientWidth + 1, ths: reqThs, gaps: reqGaps, tableW: reqTable && reqTable.w, rows: qa(".req-table tbody tr").length } : { inWrap: false },
    animations: anims, infiniteCount: infinite.length, infinite: infinite.map(a => a.name + "@" + a.target),
    liveDot: liveDot ? { anim: getComputedStyle(liveDot).animationName, dur: getComputedStyle(liveDot).animationDuration, iter: getComputedStyle(liveDot).animationIterationCount } : null,
    reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches,
    activeEl: document.activeElement ? document.activeElement.tagName + "." + String(document.activeElement.className || "") : null
  };
})()`;

async function load(theme, w, hash, opts = {}) {
  await send("Emulation.setDeviceMetricsOverride", { width: w, height: 900, deviceScaleFactor: opts.dpr || (w < 500 ? 2 : 1), mobile: w < 500 });
  await send("Page.navigate", { url: URL0 + "#" + (hash || "overview") });
  await wait(1500);
  await evaluate(`(() => { sessionStorage.setItem("sabiroute.console.admincredential", ${JSON.stringify(KEY)}); localStorage.setItem("sabiroute.theme", ${JSON.stringify(theme)}); localStorage.setItem("sabiroute.mapFilter", "all"); return true; })()`);
  await send("Page.reload", { ignoreCache: true });
  await wait(opts.settle || 2600);
}

// 1. Freshness: fetched bundle text vs the file on disk.
await load("dark", 1440, "overview");
const fetched = await evaluate(`(async () => { const out = {}; for (const u of ["/admin/dashboard/dashboard.css", "/admin/dashboard/dashboard.js", "/admin/dashboard/theme-boot.js"]) { try { const r = await fetch(u + "?fresh=" + Date.now(), { cache: "reload" }); const t = await r.text(); out[u] = { status: r.status, cc: r.headers.get("cache-control"), len: t.length, text: t }; } catch (e) { out[u] = { error: String(e) }; return out; } } return out; })()`);
for (const [u, v] of Object.entries(fetched)) {
  const diskFile = u.endsWith(".css") ? join(REPO, "web/dashboard/dashboard.css") : u.endsWith("theme-boot.js") ? join(REPO, "web/dashboard/theme-boot.js") : join(REPO, "web/dashboard/dashboard.js");
  const disk = readFileSync(diskFile, "utf8");
  report.freshness[u] = { status: v.status, cacheControl: v.cc, servedLen: v.len, diskLen: disk.length, servedSha: v.text && sha(v.text), diskSha: sha(disk), identical: v.text === disk };
}

console.error("stage freshness done", JSON.stringify(report.freshness));
// 2. Per theme/viewport shots + probe.
const combos = [["dark", 1440], ["light", 1440], ["dark", 390], ["light", 390]];
for (const [theme, w] of combos) {
  await load(theme, w, "overview");
  for (const view of ["overview", "latency", "routes"]) {
    await evaluate(`(() => { window.location.hash = "#${view}"; return true; })()`);
    await wait(view === "overview" ? 700 : 900);
    const m = await evaluate(PROBE);
    const key = `${theme}-${w}-${view}`;
    report.checks[key] = m;
    const name = `${key}.png`;
    if (view === "overview") await fullShot(name); else await viewShot(name);
    report.shots.push("shots/" + name);
  }
}

console.error("stage shots done");
// 3. Copy button click (1440 dark overview) + keyboard focus walk.
await load("dark", 1440, "overview");
const copyBefore = await evaluate(`(() => { const b = document.querySelector(".qs-copy-row .copy"); return b ? b.textContent.trim() : null; })()`);
const cb = await evaluate(`(() => { const b = document.querySelector(".qs-copy-row .copy"); b.scrollIntoView({ block: "center" }); const r = b.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
await wait(200);
await send("Input.dispatchMouseEvent", { type: "mousePressed", x: cb.x, y: cb.y, button: "left", clickCount: 1 });
await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: cb.x, y: cb.y, button: "left", clickCount: 1 });
await wait(180);
const copyAfter = await evaluate(`(async () => { const b = document.querySelector(".qs-copy-row .copy"); let clip = null; try { clip = await navigator.clipboard.readText(); } catch (e) { clip = "ERR:" + e.name; } return { btn: b ? b.textContent.trim() : null, clip: clip && clip.slice(0, 60) }; })()`);
report.copy = { before: copyBefore, after: copyAfter };
await viewShot("dark-1440-overview-copied.png"); report.shots.push("shots/dark-1440-overview-copied.png");

console.error("stage copy done", JSON.stringify(report.copy));
await evaluate(`(() => { if (document.activeElement) document.activeElement.blur(); return true; })()`);
const focusSeq = [];
for (let i = 0; i < 44; i++) {
  await send("Input.dispatchKeyEvent", { type: "rawKeyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  await wait(90);
  const f = await evaluate(`(() => { const a = document.activeElement; if (!a) return null; const cs = getComputedStyle(a); const r = a.getBoundingClientRect(); const ring = a.matches(":focus-visible"); const lbl = a.closest("label"); const lblShadow = lbl ? getComputedStyle(lbl).boxShadow : null; const nodeRects = (a.classList && a.classList.contains("node")) ? [...a.querySelectorAll("rect")].map(rc => { const c = getComputedStyle(rc); return { cls: rc.getAttribute("class") || "", stroke: c.stroke, width: c.strokeWidth, ve: c.vectorEffect }; }) : null; return { tag: a.tagName, cls: String(a.className && a.className.baseVal !== undefined ? a.className.baseVal : a.className || "").slice(0, 50), text: (a.getAttribute("aria-label") || a.textContent || "").trim().slice(0, 40), outline: cs.outlineStyle + " " + cs.outlineWidth + " " + cs.outlineColor, shadow: cs.boxShadow.slice(0, 60), labelShadow: lblShadow ? lblShadow.slice(0, 70) : null, nodeRects, focusVisible: ring, visible: r.width > 0 && r.height > 0, x: Math.round(r.x), y: Math.round(r.y) }; })()`);
  focusSeq.push(f);
 if (f && f.nodeRects && f.focusVisible && !report.focus._shot) { report.focus._shot = true; await viewShot("dark-1440-node-focus.png"); report.shots.push("shots/dark-1440-node-focus.png"); report.focus.nodeRing = { index: i, ...f }; }
}
let nodeFocus = null;
for (let i = 0; i < focusSeq.length; i++) {
 const f = focusSeq[i];
 if (f && f.nodeRects && f.focusVisible) { nodeFocus = { index: i, ...f }; break; }
}
report.focus = { sequence: focusSeq, nodeRing: nodeFocus };
console.error("stage focus done", focusSeq.length);

// 4. ARIA audit on overview.
report.aria = await evaluate(`(() => {
  const name = (n) => (n.getAttribute("aria-label") || n.textContent || n.getAttribute("title") || "").trim();
  const badBtns = [...document.querySelectorAll("button, a[href], [role=button]")].filter(n => !name(n) && !n.getAttribute("aria-labelledby")).map(n => n.outerHTML.slice(0, 80));
  const imgsNoAlt = [...document.querySelectorAll("img")].filter(n => !n.hasAttribute("alt")).length;
  const svgRole = [...document.querySelectorAll("svg")].map(s => ({ role: s.getAttribute("role"), label: s.getAttribute("aria-label") ? s.getAttribute("aria-label").slice(0, 40) : null, hidden: s.getAttribute("aria-hidden") }));
  const inputs = [...document.querySelectorAll("input")].map(i => ({ type: i.type, label: (i.labels && i.labels[0] ? i.labels[0].textContent : "").trim().slice(0, 30), aria: i.getAttribute("aria-label") }));
  const landmarks = [...document.querySelectorAll("header, nav, main, footer, [role=main], [role=navigation], [role=banner], [role=contentinfo]")].map(n => n.tagName + (n.getAttribute("role") ? ":" + n.getAttribute("role") : ""));
  const headings = [...document.querySelectorAll("h1,h2,h3,h4")].map(h => h.tagName + ":" + h.textContent.trim().slice(0, 36));
  const liveRegions = [...document.querySelectorAll("[aria-live]")].map(n => n.getAttribute("aria-live") + ":" + String(n.className).slice(0, 30));
  return { badBtns, imgsNoAlt, svgRole, inputs, landmarks, headings, liveRegions, lang: document.documentElement.lang, title: document.title };
})()`);

console.error("stage aria done");
// 5. Motion: frame sequence right after a cache-bypassed reload, plus animation snapshots.
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
screencast.length = 0;
await send("Page.startScreencast", { format: "png", maxWidth: 960, maxHeight: 600, everyNthFrame: 1 });
await send("Page.reload", { ignoreCache: true });
await wait(3200);
await send("Page.stopScreencast", {});
const frames = [];
for (let i = 0; i < screencast.length && i < 40; i++) {
  const f = `frame-${String(i).padStart(2, "0")}.png`;
  writeFileSync(join(MOTION, f), Buffer.from(screencast[i].data, "base64"));
  frames.push({ f, tMs: Math.round((screencast[i].ts - screencast[0].ts) * 1000) });
}
await wait(0);
await wait(2400);
console.error("stage frames done", frames.length);
const late = await evaluate(PROBE);
report.motion = { frames, frameSpanMs: frames[frames.length - 1].tMs, afterSettle: { infiniteCount: late.infiniteCount, infinite: late.infinite, total: late.animations.length, liveDot: late.liveDot } };
try {
  execFileSync("ffmpeg", ["-y", "-framerate", "12.5", "-i", join(MOTION, "frame-%02d.png"), "-vf", "split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse", "-loop", "0", join(MOTION, "motion-overview-1440-dark.gif")], { stdio: "pipe" });
  report.motion.gif = "motion/motion-overview-1440-dark.gif";
} catch (e) { report.motion.gifError = String(e.message).slice(0, 200); }
try {
  execFileSync("ffmpeg", ["-y", "-framerate", "12.5", "-i", join(MOTION, "frame-%02d.png"), "-vf", "scale=960:-2:flags=lanczos", "-pix_fmt", "yuv420p", "-movflags", "+faststart", join(MOTION, "motion-overview-1440-dark.mp4")], { stdio: "pipe" });
  report.motion.mp4 = "motion/motion-overview-1440-dark.mp4";
} catch (e) { report.motion.mp4Error = String(e.message).slice(0, 200); }

console.error("stage motion done");

// 5b. Controlled positive-delta capture. CDP Fetch intercepts the next
// /admin/health poll and adds +2 total_successes to one observed healthy route,
// so the dashboard sees a real positive delta through its normal poll path.
async function captureDelta(theme, w, label, reduced) {
 await send("Emulation.setEmulatedMedia", { features: reduced ? [{ name: "prefers-reduced-motion", value: "reduce" }] : [] });
 await load(theme, w, "overview", { settle: 2600 });
 const base = await evaluate(`(() => ({ glow: document.querySelectorAll(".spoke-glow").length, pulse: document.querySelectorAll(".pulse-travel").length, plDash: document.querySelectorAll(".pl-dash").length, anims: document.getAnimations().length, upNodes: document.querySelectorAll(".topo-svg .node.up").length }))()`);
 screencast.length = 0;
 screencastCap = 160;
 const dir = join(MOTION, "delta-" + label);
 mkdirSync(dir, { recursive: true });
 let fulfilled = false, targetRoute = null, bumped = 0, deltaDone;
 const done = new Promise(r => { deltaDone = r; });
 fetchListener = async (p) => {
  if (fulfilled || p.responseStatusCode === undefined) { try { await send("Fetch.continueRequest", { requestId: p.requestId }); } catch (e) {} return; }
  fulfilled = true;
  try {
   const rb = await send("Fetch.getResponseBody", { requestId: p.requestId });
   const text = rb.base64Encoded ? Buffer.from(rb.body, "base64").toString("utf8") : rb.body;
   const data = JSON.parse(text);
   for (const route of Object.keys(data)) {
    const row = data[route];
    if (row && row.observed === true && row.healthy === true && typeof row.total_successes === "number") {
     row.total_successes += 2; targetRoute = route; bumped = 2; break;
    }
   }
   const out = JSON.stringify(data);
   const headers = (p.responseHeaders || []).filter(h => !["content-length", "content-encoding"].includes(h.name.toLowerCase()))
    .concat([{ name: "content-length", value: String(Buffer.byteLength(out)) }]);
   await send("Fetch.fulfillRequest", { requestId: p.requestId, responseCode: p.responseStatusCode, responseHeaders: headers, body: Buffer.from(out, "utf8").toString("base64") });
  } catch (e) {
   try { await send("Fetch.continueRequest", { requestId: p.requestId }); } catch (_) {}
  }
  deltaDone(true);
 };
 await send("Fetch.enable", { patterns: [{ urlPattern: "*admin/health*", requestStage: "Response" }] });
 if (!reduced) await send("Page.startScreencast", { format: "png", maxWidth: 960, maxHeight: 600, everyNthFrame: 1 });
 await wait(300);
 const beforePoll = await evaluate(`(() => ({ glow: document.querySelectorAll(".spoke-glow").length, pulse: document.querySelectorAll(".pulse-travel").length }))()`);
 await Promise.race([done, wait(22000)]);
 let appeared = false;
 for (let i = 0; i < 40 && !appeared; i++) {
  if (!fulfilled) { await wait(100); continue; }
  await wait(60);
  appeared = await evaluate(`!!document.querySelector(".spoke-glow")`);
 }
 await wait(120);
 const probe = await evaluate(`(() => {
  const anims = document.getAnimations().map(a => { const t = a.effect && a.effect.target; const cs = a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming() : {}; return { name: a.animationName || a.transitionProperty || "anim", target: String(t && (t.className.baseVal !== undefined ? t.className.baseVal : t.className)).slice(0, 50), iterations: cs.iterations === Infinity ? "Infinity" : cs.iterations }; });
  return {
   glow: [...document.querySelectorAll(".spoke-glow")].map(n => n.id),
   pulses: document.querySelectorAll(".pulse-travel").length,
   ghosts: document.querySelectorAll(".pulse-ghost").length,
   echoes: document.querySelectorAll(".hub-echo").length,
   plLinks: document.querySelectorAll(".pl-link.live").length,
   plDash: document.querySelectorAll(".pl-dash").length,
   travelSmil: document.querySelectorAll(".travel animate").length,
   anims, infinite: anims.filter(a => a.iterations === "Infinity").length, animationsTotal: anims.length
  };
 })()`);
 await wait(1200);
 if (!reduced) await send("Page.stopScreencast", {});
 screencastCap = 0;
 try { await send("Fetch.disable"); } catch (e) {}
 fetchListener = null;
 const frames = [];
 if (!reduced && screencast.length) {
  for (let i = 0; i < screencast.length && i < 60; i++) {
   const f = `frame-${String(i).padStart(2, "0")}.png`;
   writeFileSync(join(dir, f), Buffer.from(screencast[i].data, "base64"));
   frames.push({ f, tMs: Math.round((screencast[i].ts - screencast[0].ts) * 1000) });
  }
 }
 const entry = { theme, width: w, reduced, targetRoute, bumped, before: base, beforePoll, appeared, probe, frames: frames.length, frameDir: frames.length ? "motion/delta-" + label : null };
 if (frames.length >= 2) {
  try { execFileSync("ffmpeg", ["-y", "-framerate", "12.5", "-i", join(dir, "frame-%02d.png"), "-vf", "split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse", "-loop", "0", join(MOTION, "delta-" + label + ".gif")], { stdio: "pipe" }); entry.gif = "motion/delta-" + label + ".gif"; } catch (e) { entry.gifError = String(e.message).slice(0, 160); }
  try { execFileSync("ffmpeg", ["-y", "-framerate", "12.5", "-i", join(dir, "frame-%02d.png"), "-vf", "scale=960:-2:flags=lanczos", "-pix_fmt", "yuv420p", "-movflags", "+faststart", join(MOTION, "delta-" + label + ".mp4")], { stdio: "pipe" }); entry.mp4 = "motion/delta-" + label + ".mp4"; } catch (e) { entry.mp4Error = String(e.message).slice(0, 160); }
 }
 report.delta[label] = entry;
 console.error("stage delta", label, JSON.stringify({ targetRoute, appeared, pulses: probe.pulses, ghosts: probe.ghosts, echoes: probe.echoes, plDash: probe.plDash, glow: probe.glow, anims: probe.animationsTotal, infinite: probe.infinite, frames: frames.length }));
}
await captureDelta("dark", 1440, "dark-1440", false);
await captureDelta("light", 1440, "light-1440-reduced", true);
await send("Emulation.setEmulatedMedia", { features: [] });

// 6. Reduced motion.
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
await load("light", 1440, "overview", { settle: 1800 });
const rm = await evaluate(PROBE);
const rmAnim = await evaluate(`(() => document.getAnimations().map(a => { const cs = a.effect.getComputedTiming(); return { name: a.animationName || a.transitionProperty, dur: cs.duration, iterations: cs.iterations === Infinity ? "Infinity" : cs.iterations, target: String(a.effect.target.className.baseVal ?? a.effect.target.className).slice(0, 50) }; }))()`);
report.reducedMotion = { matched: rm.reducedMotion, infiniteCount: rm.infiniteCount, infinite: rm.infinite, animations: rmAnim, liveDot: rm.liveDot, edgeGlow: await evaluate(`(() => { const n = document.querySelector(".edge-glow"); return n ? getComputedStyle(n).animationName : null; })()`), spokeOpacity: await evaluate(`(() => { const n = document.querySelector(".spoke.up, .spoke.unknown"); return n ? getComputedStyle(n).animationName + " op=" + getComputedStyle(n).strokeOpacity : null; })()`) };
await fullShot("light-1440-overview-reduced-motion.png"); report.shots.push("shots/light-1440-overview-reduced-motion.png");
await send("Emulation.setEmulatedMedia", { features: [] });

console.error("stage reduced-motion done");
report.events = events;
report.finishedAt = new Date().toISOString();
writeFileSync(join(OUT, "report.json"), JSON.stringify(report, null, 2));
console.log(JSON.stringify({
  freshness: report.freshness,
  epChips: Object.fromEntries(Object.entries(report.checks).map(([k, v]) => [k, [v.epChips, v.epText]])),
  infinite: Object.fromEntries(Object.entries(report.checks).map(([k, v]) => [k, v.infinite])),
  liveDot: report.checks["dark-1440-overview"].liveDot,
  reducedMotion: { matched: report.reducedMotion.matched, infinite: report.reducedMotion.infinite, liveDot: report.reducedMotion.liveDot, spoke: report.reducedMotion.spokeOpacity },
  motion: { frames: report.motion.frames.length, gif: report.motion.gif, mp4: report.motion.mp4, afterSettle: report.motion.afterSettle },
  copy: report.copy,
  delta: Object.fromEntries(Object.entries(report.delta).map(([k, v]) => [k, { targetRoute: v.targetRoute, bumped: v.bumped, appeared: v.appeared, glow: v.probe.glow, pulses: v.probe.pulses, ghosts: v.probe.ghosts, echoes: v.probe.echoes, plDash: v.probe.plDash, plLinks: v.probe.plLinks, animationsTotal: v.probe.animationsTotal, infinite: v.probe.infinite, frames: v.frames, gif: v.gif, mp4: v.mp4 }])),
events: events.length, eventSample: events.slice(0, 6),
  focus: focusSeq.map(f => f && (f.tag + "." + f.cls + " fv=" + f.focusVisible + " [" + f.text + "] " + f.outline.slice(0, 30))),
  aria: { badBtns: report.aria.badBtns.length, imgsNoAlt: report.aria.imgsNoAlt, landmarks: report.aria.landmarks, headings: report.aria.headings.length, inputs: report.aria.inputs }
}, null, 1));
ws.close(); child.kill();
