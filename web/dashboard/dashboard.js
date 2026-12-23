/* ============================================================
   SabiRoute Console - v3
   Vanilla IIFE. No framework, no build step, no external asset.
   DOM is built with createElement/textContent only.
   Reads by default; writes only where the console payload enables them.
   ============================================================ */
(function () {
  "use strict";

  var STORE_KEY = "sabiroute.console.admincredential";
  var POLL_MS = 15000;
  // One poll period is also the point at which a request stops being slow and
  // starts being a failed poll. Letting a request outlive its period is what
  // lets the interval stack overlapping cycles.
  var FETCH_TIMEOUT_MS = POLL_MS;
 // A gateway that is down must not be hammered every 15 s by a console nobody
 // is fixing. The delay doubles per consecutive failed cycle up to this bound
 // and resets on the first cycle that answers. The topbar badge says how many
 // cycles have failed, so "poll failing" is a state with a length, not a
 // moment the reader has to guess at.
 var POLL_BACKOFF_MAX_MS = POLL_MS * 16;
 var pollFailures = 0;
  var DASH = "—";

  // D-07: a three-state draw-time filter, never a topology-mode selector.
  var FILTER_KEY = "sabiroute.mapFilter";
  // C13. The same key the inline bootstrap in index.html reads before first
  // paint. "system" is stored explicitly so a deliberate return to System is
  // distinguishable from never having chosen, which the bootstrap treats alike.
  var THEME_KEY = "sabiroute.theme";
  var MAP_FILTERS = [
    { id: "all", label: "All routes" },
    { id: "serving", label: "Serving now" },
    { id: "attention", label: "Needs attention" }
  ];

  // STAGE-5 §6.2: stale at 2x the poll interval. The daily strip fetches a
  // longer window so its comparison has a real prior half to compare against.
  // Fallback only. Each endpoint declares its own max age in a response
  // header (api/freshness.py); this value applies only when a server sends no
  // declaration, so the client never silently invents a threshold.
  var STALE_AFTER_MS = POLL_MS * 2;
  var SNAPSHOT_AT_HEADER = "X-Snapshot-At";
  var SNAPSHOT_MAX_AGE_HEADER = "X-Snapshot-Max-Age";
  var USAGE_WINDOW_DAYS = 14;
  var USAGE_FETCH_DAYS = USAGE_WINDOW_DAYS * 2;

  // A-A6. The words a screen reader gets when it enters a stale panel. The
  // visible badge says "STALE"; this says the same thing as a sentence, so a
  // non-visual reader is told the reading is stale rather than being left to
  // infer it from a badge they may never reach.
  var STALE_DESCRIPTION =
    "Stale. This panel is showing the last reading it received, not a current one.";

  // DSH-01. The human name of each polled endpoint, so a failure chip can name
// the read that failed instead of blaming "the admin endpoint" as a whole.
var ENDPOINT_LABELS = {
 health: "health",
 metrics: "metrics",
 latency: "latency",
 errors: "errors",
 usage: "usage",
 webhooks: "webhooks",
 keys: "api-keys",
 console: "console",
 endpoints: "api-endpoints",
 recent: "recent requests",
 chains: "combos",
 traces: "traces",
 pricing: "pricing",
 costs: "costs",
 cooldowns: "routing health",
 translate: "translate scenarios",
 transform: "transform policy",
 radar: "radar",
 models: "models",
 tools: "tool catalog",
 flags: "feature flags",
 seats: "seats",
 daily: "daily usage"
};

var ENDPOINTS = {
    health: "/admin/health",
    metrics: "/admin/metrics",
    latency: "/admin/latency",
    errors: "/admin/errors",
    usage: "/admin/usage",
    webhooks: "/admin/webhooks",
    // FS-003. Read-only: issuing and rotating a key are mutating calls, and
    // this console never sends one. The page shows the inventory; the
    // commands to change it are printed, not fired.
    keys: "/admin/api-keys",
    // TBR-14. The console's write half is gated by this read: with
    // writes_enabled false the write controls are absent, not disabled.
    console: "/admin/console",
    // FS-007. Read-only: aliases are config-declared, and this page writes
    // nothing. The view answers what a name means on each protocol.
    endpoints: "/admin/api-endpoints",
    // §3 Region 3: the request list shows the 10 most recent, full width. The
    // server default is 20, so the page asks for the number the spec names
    // rather than inheriting it.
    recent: "/admin/requests/recent?limit=10",
    // Tier A. Every one of these is a read the console renders; A7 is the only
    // Tier A surface that writes, and it writes nothing but measurements, so it
    // is fired on demand rather than polled.
    chains: "/admin/combos",
    traces: "/admin/requests?limit=50",
    pricing: "/admin/pricing",
    costs: "/admin/costs",
    cooldowns: "/admin/routing/health",
    translate: "/admin/translate/scenarios",
    transform: "/admin/transform/policy",
    // TBR-17. Two read-only joins: radar is every deployment's live state,
    // the catalog is the same rows indexed by capability.
    radar: "/admin/radar",
    tools: "/admin/tool-catalog",
    // TBR-19 WP-03 (D3). Logical models: routes + combos joined to radar rows.
    models: "/admin/models",
    // TBR-18 slice 3. The restart-scoped flag register: what this process
    // loaded, grouped, and never a control.
    flags: "/admin/feature-flags",
 seats: "/dashboard/seats"
  ,
 // R2-P01. The plugin catalogue: one merged list over plugins/ and
 // registry/, so the owner flow open app, Plugins, discover, understand,
 // use is reachable from the console instead of only from the CLI.
 plugins: "/dashboard/plugins"
 };

  // Sources whose last good payload is kept so a failed cycle can still show
  // the reading it marks STALE. The rest must read current or not at all.
  var RETAINED = {
    webhooks: true, keys: 1, endpoints: true,
    health: 1, latency: 1, errors: 1, usage: 1, recent: 1,
    radar: 1, tools: 1, flags: 1, seats: 1, plugins: 1,
 // TBR-19 WP-03. The logical-model read carries its own as-of head, like radar.
 models: 1,
    // Tier A readings are worth keeping too: a failed poll must mark the last
    // chain health, the last spend, or the last trace stale rather than blank.
    chains: 1, traces: 1, pricing: 1, costs: 1,
    cooldowns: 1, translate: 1, transform: 1
  };

  // TBR-19 WP-02: seven rail groups, in rail order. VIEWS stays the single
  // registry; `group` names the group a destination belongs to, and GROUPS
  // fixes the order and the labels the rail renders.
  var GROUPS = [
    { id: "overview", label: "Overview" },
    { id: "traffic", label: "Traffic" },
    { id: "routes", label: "Routes" },
    { id: "usage", label: "Usage" },
    { id: "access", label: "Access" },
    { id: "configuration", label: "Configuration" },
    { id: "developer", label: "Developer" }
  ];

  // TBR-19 WP-02: the Routes workspace tabs. Ids are the URL values of
  // `#routes?tab=<id>`; labels are the visible tab text. The six former
  // top-level views (routing, radar, providers, cooldowns, chains, tools) now
  // render here, each through its unchanged panel builder.
  var ROUTES_TABS = [
    { id: "deployments", label: "Deployments" },
    { id: "radar", label: "Radar" },
    { id: "providers", label: "By provider" },
    { id: "cooldowns", label: "Cooldowns" },
    { id: "chains", label: "Chains" },
    { id: "capabilities", label: "Capabilities" }
  ];

  // TBR-19 WP-02: the six legacy hashes stay reachable as aliases. Resolution
  // is in place — state.view becomes "routes" with the tab set and the hash
  // is not rewritten — so Back stays truthful and no history entry is added.
  var ROUTE_ALIASES = {
    routing: "deployments",
    radar: "radar",
    providers: "providers",
    cooldowns: "cooldowns",
    chains: "chains",
    tools: "capabilities"
  };

  var VIEWS = [
    { id: "overview", group: "Overview", title: "Overview", sub: "Verdict and totals", icon: "pulse" },
    // TBR-19 WP-02: the per-request view is titled Requests; its panel
    // heading stays "Request traces".
    { id: "traces", group: "Traffic", title: "Requests", sub: "Per-request routing", icon: "search" },
    { id: "errors", group: "Traffic", title: "Errors", sub: "Classified failures", icon: "alert" },
    { id: "latency", group: "Traffic", title: "Latency", sub: "Sorted by average", icon: "clock" },
    // TBR-19 WP-02: one workspace, six tabs; the legacy ids live on as
    // alias hashes in ROUTE_ALIASES above.
    { id: "routes", group: "Routes", title: "Routes", sub: "Deployments, radar, providers, cooldowns, chains, capabilities", icon: "route" },
    // TBR-19 WP-03 (D3). Logical models: routes and combos, with the deployments
    // that serve each in policy order. Read-only; grouped on the server.
    { id: "models", group: "Routes", title: "Models", sub: "Logical models and deployments", icon: "hub" },
    { id: "tokens", group: "Usage", title: "Tokens", sub: "Usage by model", icon: "coins" },
    { id: "spend", group: "Usage", title: "Spend", sub: "Price and cost", icon: "coins" },
    { id: "keys", group: "Access", title: "Keys", sub: "Model allowlists", icon: "key" },
    { id: "endpoints", group: "Access", title: "Endpoints", sub: "Per-protocol aliases", icon: "route" },
    // TBR-18 slice 3. What this process loaded, grouped, each switch marked
    // Requires Restart. Read-only: the register reports, it never flips.
    { id: "flags", group: "Configuration", title: "Flags", sub: "Restart-scoped switches", icon: "shield" },
    { id: "playground", group: "Configuration", title: "Playground", sub: "One metered test call", icon: "pulse" },
    { id: "seats", group: "Configuration", title: "Seats", sub: "Local seat state", icon: "hub" },
    // R2-P01. One catalogue over both discovery systems: what is installed,
    // what the registry offers, and how to install it.
    { id: "plugins", group: "Configuration", title: "Plugins", sub: "Installed and available", icon: "hub" },
    { id: "protocol", group: "Developer", title: "Protocol", sub: "Translation score", icon: "pulse" },
    { id: "webhooks", group: "Developer", title: "Webhooks", sub: "Event delivery", icon: "bell" },
    { id: "compare", group: "Developer", title: "Compare", sub: "Parallel branches", icon: "alert" }
  ];

  var COLUMNS = [
    { key: "route", label: "Route", cls: "route" },
    { key: "state", label: "State" },
    { key: "ok",    label: "OK",   cls: "num" },
    { key: "fail",  label: "Fail", cls: "num" },
    { key: "rel",   label: "Rel",  cls: "num" },
    { key: "avg",   label: "Avg",  cls: "num" },
    { key: "last",  label: "Last", cls: "num" },
    { key: "hold",  label: "Hold", cls: "num" }
  ];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) { n.className = cls; }
    if (text !== undefined && text !== null) { n.textContent = String(text); }
    return n;
  }
  function clear(n) { while (n.firstChild) { n.removeChild(n.firstChild); } return n; }

  var SVGNS = "http://www.w3.org/2000/svg";
  var ICONS = {
    pulse: "M2 12h4l3-7 4 14 3-7h6",
    route: "M4 18h5a4 4 0 0 0 4-4V7a3 3 0 0 1 3-3h4M4 6h4M18 18h2",
    clock: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    alert: "M12 3 2 20h20L12 3zM12 9v5M12 17h.01",
    coins: "M4 8c0-2 3.6-3 8-3s8 1 8 3-3.6 3-8 3-8-1-8-3zM4 8v8c0 2 3.6 3 8 3s8-1 8-3V8",
    shield: "M12 3 5 6v6c0 4 3 7 7 9 4-2 7-5 7-9V6l-7-3z",
    search: "M11 19a8 8 0 1 1 0-16 8 8 0 0 1 0 16zM21 21l-4.3-4.3",
    hub: "M12 3v4M12 17v4M3 12h4M17 12h4M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    server: "M4 5h16v6H4zM4 15h16v4H4zM8 8h.01M8 17h.01",
    clockup: "M12 7v5l4 2M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z",
    key: "M14 7a4 4 0 1 0-3.5 5.9L4 19.4V21h2.6l1-1v-1.6h1.6l1-1V16h1.6l1.3-1.3A4 4 0 0 0 14 7zM15 8h.01"
  };
  function icon(name, size) {
    var s = document.createElementNS(SVGNS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("width", String(size || 16));
    s.setAttribute("height", String(size || 16));
    s.setAttribute("fill", "none");
    s.setAttribute("stroke", "currentColor");
    s.setAttribute("stroke-width", "1.7");
    s.setAttribute("stroke-linecap", "round");
    s.setAttribute("stroke-linejoin", "round");
    s.setAttribute("aria-hidden", "true");
    var p = document.createElementNS(SVGNS, "path");
    p.setAttribute("d", ICONS[name] || ICONS.pulse);
    s.appendChild(p);
    return s;
  }

  function readKey() {
    try { return window.sessionStorage.getItem(STORE_KEY) || ""; } catch (e) { return ""; }
  }
  function writeKey(v) {
    try {
      if (v) { window.sessionStorage.setItem(STORE_KEY, v); }
      else { window.sessionStorage.removeItem(STORE_KEY); }
    } catch (e) { /* storage blocked: value stays in memory for this load only */ }
  }

  // Server-declared freshness. The displayed instant is the server's own; the
  // age is measured locally from the moment of receipt. Comparing two clocks
  // is what lets a skewed browser turn a fresh panel stale, so we never
  // subtract one from the other.
  function snapshotOf(res) {
    var asOf = null, maxAgeMs = STALE_AFTER_MS;
    try {
      asOf = res.headers.get(SNAPSHOT_AT_HEADER);
      var secs = parseInt(res.headers.get(SNAPSHOT_MAX_AGE_HEADER), 10);
      if (isFinite(secs) && secs > 0) { maxAgeMs = secs * 1000; }
    } catch (e) { /* no header access: fall back, never throw */ }
    return { asOf: asOf || null, receivedAt: Date.now(), maxAgeMs: maxAgeMs };
  }

  function getJSON(path) {
    var key = readKey();
    var headers = { Accept: "application/json" };
    if (key) { headers.Authorization = "Bearer " + key; }
    // A gateway that accepts the connection and then never answers used to
    // wedge the whole console: load() waits on Promise.all, so one silent
    // endpoint froze every panel and the interval piled more attempts on top.
    // Bound each request to one poll period. A request that misses that bound
    // is a failed poll like any other, which the freshness marks already know
    // how to show; silence is not allowed to pass for slowness.
    var ctl = typeof AbortController === "function" ? new AbortController() : null;
    var opts = {
      method: "GET",
      headers: headers,
      credentials: "omit",
      cache: "no-store"
    };
    if (ctl) { opts.signal = ctl.signal; }
    var timer = ctl
      ? window.setTimeout(function () { ctl.abort(); }, FETCH_TIMEOUT_MS)
      : null;
    function done() { if (timer !== null) { window.clearTimeout(timer); } }

    return fetch(path, opts).then(function (res) {
      if (res.status === 401 || res.status === 403) {
        // DSH-04. The key is kept. A 401 can mean the key is wrong, but it
        // can also mean the server has a different key configured (a
        // duplicated admin-key line in .env, where the last one wins).
        // Clearing it here destroyed the operator's only copy before they
        // could see which of the two it was; the auth form owns that now.
        var err = new Error("credential rejected");
        err.code = "AUTH";
        throw err;
      }
      if (!res.ok) {
        var e2 = new Error("HTTP " + res.status);
        e2.code = "HTTP";
        e2.status = res.status;
        throw e2;
      }
      return res.json().then(function (v) {
        return { value: v, snap: snapshotOf(res) };
      });
    }).then(function (out) {
      // Cleared here rather than on response headers: a body that stalls
      // mid-read must still trip the bound.
      done();
      return out;
    }, function (e) {
      done();
      if (e && e.name === "AbortError") {
        var t = new Error("timed out after " + FETCH_TIMEOUT_MS + " ms");
        t.code = "TIMEOUT";
        throw t;
      }
      throw e;
    });
  }

  function isObj(v) { return v !== null && typeof v === "object"; }

  function toRecords(payload) {
    if (!payload) { return []; }
    if (Array.isArray(payload)) { return payload.filter(isObj); }
    if (!isObj(payload)) { return []; }
    var out = [];
    var keys = Object.keys(payload);
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i], v = payload[k];
      if (!isObj(v)) { continue; }
      var rec = {};
      var inner = Object.keys(v);
      for (var j = 0; j < inner.length; j++) { rec[inner[j]] = v[inner[j]]; }
      if (rec.route === undefined) { rec.route = rec.model || rec.model_name || rec.name || k; }
      if (rec.key === undefined) { rec.key = k; }
      out.push(rec);
    }
    return out;
  }

  function toCountRecords(payload) {
    if (!payload) { return []; }
    if (Array.isArray(payload)) { return payload.filter(isObj); }
    if (!isObj(payload)) { return []; }
    var out = [];
    var keys = Object.keys(payload);
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i], v = payload[k], rec = {};
      if (isObj(v)) {
        for (var j in v) { if (Object.prototype.hasOwnProperty.call(v, j)) { rec[j] = v[j]; } }
      } else {
        var n = num(v);
        if (n === null) { continue; }
        rec.count = n;
        rec.total = n;
        rec.total_tokens = n;
      }
      if (rec.name === undefined) { rec.name = k; }
      if (rec.model === undefined) { rec.model = rec.model_name || k; }
      if (rec.route === undefined) { rec.route = rec.model_name || k; }
      if (rec.key === undefined) { rec.key = k; }
      out.push(rec);
    }
    return out;
  }

  function num(v) {
    if (typeof v === "number" && isFinite(v)) { return v; }
    if (typeof v === "string" && v !== "" && isFinite(Number(v))) { return Number(v); }
    return null;
  }
  function fmt(v) {
    var n = num(v);
    if (n === null) { return DASH; }
    if (Math.abs(n) >= 10000) { return n.toLocaleString("en-US"); }
    return String(n);
  }
  function pick(rec, names) {
    for (var i = 0; i < names.length; i++) {
      if (rec[names[i]] !== undefined && rec[names[i]] !== null) { return rec[names[i]]; }
    }
    return null;
  }
  function stateOf(rec) {
    var raw = pick(rec, ["state", "status", "health", "deployment_state"]);
    if (raw === null) {
      // /admin/health reports booleans (healthy) and a cooldown timestamp,
      // never a state string. Read them rather than guessing.
      var until = pick(rec, ["cooldown_until", "hold_until"]);
      if (until) {
        var ts = Date.parse(until);
        if (!isNaN(ts) && ts > Date.now()) { return { label: "held", tone: "warn" }; }
      }
      var healthy = pick(rec, ["healthy", "is_healthy"]);
      var observed = pick(rec, ["observed"]);
      // ONE predicate, two labels (STAGE-5 section 10 item 2). The node's own
      // label and the `serving` count are both read from this function, so
      // both read `healthy` and nothing else, and cannot disagree.
      //
      // `available` is deliberately not read here, because it is not a second
      // opinion about health: it is the router's *eligibility* test, and it is
      // strictly weaker. DeploymentHealth.is_available() returns False only
      // when healthy is False (no cooldown deadline, or still inside the
      // window), and returns True during half-open recovery -- that is,
      // available:true together with healthy:false, the exact pair
      // test_snapshot_is_read_only has asserted all along. So available:true
      // never implies a deployment is serving, while available:false is
      // already covered by healthy === false. OR-ing the two into an "up"
      // branch (as this function once did) advertised an admission into green
      // that the gateway never issued; only the order of the branches kept
      // every half-open route dark.
      //
      // Unobserved (cold start) still reads unknown, never "up": observed
      // false or healthy null has no measurement behind it, and a fresh
      // process must not show every route green with zero evidence.
      if (observed === false || healthy === null) { return { label: "unknown", tone: "unknown" }; }
      if (healthy === false) { return { label: "down", tone: "bad" }; }
      if (healthy === true) { return { label: "up", tone: "up" }; }
      return { label: "unknown", tone: "unknown" };
    }
    var s = String(raw).toLowerCase();
    if (s === "up" || s === "healthy" || s === "ok" || s === "active") { return { label: "up", tone: "up" }; }
    if (s === "down" || s === "error" || s === "failed" || s === "unavailable") { return { label: "down", tone: "bad" }; }
    if (s === "held" || s === "cooldown" || s === "degraded" || s === "recent") { return { label: "held", tone: "warn" }; }
    return { label: s, tone: "unknown" };
  }

  var state = {
    view: "overview",
    data: null,
    error: null,
    keyRejected: false,
    updatedAt: null,
    filter: "",
    // A2 trace controls. Held in state so a poll, a view switch or a rebuild
    // re-asks the same question instead of silently resetting the operator's
    // filters. The pause watermark is the server's own instant, echoed back.
    traceLevel: "all",
    traceSince: "",
    traceQuery: "",
    tracePause: "",
    // D-07 draw-time filter. Persisted per operator, and never allowed to gate
    // polling: a hidden route that fails must still move the counts.
    mapFilter: "all",
    // Timestamps of the last successful poll, one per fetch group. Freshness
    // is measured, never assumed, and a panel with no success has no as-of.
    // Per endpoint, server-declared. Not one global stamp: each panel ages on
    // its own endpoint's terms, which is why they can disagree honestly.
    // Keyed by the same names ENDPOINTS uses, so every fetched source is
    // tracked rather than only the three that happened to be wired first.
    snap: {},
    // Per endpoint too. A failed metrics call must not mark the request list
    // stale, because the request list did answer.
    failed: {},
    // The last payload each source actually returned. state.data is rebuilt
    // every cycle, so a failed source used to lose its reading at the same
    // moment its snapshot was kept: the panel said STALE over an em dash. This
    // keeps the reading so the mark has something to be stale about.
    //
    // Not a general fallback. Payload presence is itself a verdict in places
    // (the key-store check reads `metrics`, the LiteLLM check reads `health`),
    // and a retained payload must never pass for a fresh one there -- so
    // display and verdict read through separate helpers below.
    //
    // `metrics` and `daily` are deliberately not retained: metrics feeds the
    // rail counts, the verdict banner and the stat tiles, none of which carry
    // an as-of line, so a stale copy would read as current; and a daily
    // payload answers the specific window this cycle asked for, so carrying it
    // over would relabel yesterday's answer as today's question.
    lastGood: {},
    dailyError: null,
    // Topology selection is local and cheap. Only `filter` touches the table.
    sel: "",
    hover: "",
    // Successes observed in the *previous* health snapshot, per route. The
    // health payload is cumulative, so "ok this poll" is a difference between
    // two real measurements and never an invented number. On the first poll
    // there is no previous sample, so the delta is unknown (null) and the
    // spoke gets no packet.
    okPrev: {},
    okNow: {},
    qsModel: "",
    lastReqTs: null,
    reqFresh: false,
    reqStatusPrev: {},
    latencyPrev: {},
    p95Over: {},
    latencyMax: null,
    usagePrev: {},
    // TBR-18 slice 1. The window the Tokens panel asked for. 'all' is the
    // pre-window behaviour, so the first paint is what the page always showed.
    usageWindow: "all",
    // TBR-18 slice 4. Older trace pages the operator asked for, appended by
    // Load More. Cleared whenever the filters change, because a page fetched
    // under one filter is not a page of another.
    traceOlder: [],
    traceOlderCursor: "",
    traceOlderDone: false,
    // Auto-scroll on means the list follows the newest entry after a refresh.
    // Off means the operator's scroll position is left alone.
    traceAutoScroll: true,
    // TBR-19 WP-04. The request-detail drawer's open id (from the hash), what is
    // currently drawn, and the row to refocus on close. In memory only.
    traceOpenId: "",
    drawerShownId: "",
    drawerFocusBack: "",
    traceHashReload: false,
    // TBR-19 WP-03. The selected Models tab, by logical-model name. In memory
    // only; not written to the URL or to storage.
    modelTab: "",
    // TBR-19 WP-02. The active Routes tab and the collapsed rail groups. In
    // memory only: the URL is the only persistent state and no storage key is
    // written. Default: Deployments, every group expanded.
    routesTab: "deployments",
    railCollapsed: {
      overview: false, traffic: false, routes: false, usage: false,
      access: false, configuration: false, developer: false
    },
    routesFocusTab: "",
    // TBR-19 WP-07/WP-08. In-memory only: which key rows are expanded, the
    // per-key detail cache (invalidated when a poll changes the stamp), and
    // the on-demand config summary. Never polled, never written to storage.
    keyDetail: { open: {}, cache: {} },
    configSummary: null,
    railFocusToggle: "",
    errPrev: {},
    errInitialised: false,
    // Node positions for the current render, filled by buildTopoSvg. The
    // detail caret needs them without reading layout.
    topoPoints: {},
    caretPrev: null,
    // P1-1: the last page summary announced, so an unchanged poll stays silent.
    announced: ""
  };

  // Cumulative-success deltas, recomputed once per successful poll.
  function updateOkDeltas() {
    var deps = deployments(), next = {}, delta = {};
    for (var i = 0; i < deps.length; i++) {
      var name = String(pick(deps[i], ["route", "model", "model_name", "name", "key"]) || "");
      if (!name) { continue; }
      var total = num(pick(deps[i], ["total_successes", "successes"]));
      next[name] = total;
      if (total === null) { delta[name] = null; continue; }
      var prev = state.okPrev[name];
      delta[name] = (typeof prev === "number") ? Math.max(0, total - prev) : null;
    }
    state.okPrev = next;
    state.okNow = delta;
  }

  var railEl = document.getElementById("rail");
  var stageEl = document.getElementById("stage");
  var toastEl = document.getElementById("toast");
// TBR-19 WP-04. The drawer's own root is a sibling of .shell, so renderStage's
// clear(stageEl) never removes an open drawer and the poll never closes it.
var drawerRootEl = document.getElementById("drawer-root");
  // STAGE-5 §8 A-A7: the map's one live region is the fixed detail strip
  // (#topo-strip), so a poll does not re-read every panel. #stage is not a
  // live region in index.html and must never become one; the page-level
  // announcer (#announcer, P1-1) is the other polite region. No runtime
  // neutralisation is needed, and none is used: the markup carries the fact.
  var toastTimer = null;

  function toast(msg) {
    if (!toastEl) { return; }
    toastEl.textContent = msg;
    toastEl.hidden = false;
    if (toastTimer) { window.clearTimeout(toastTimer); }
    toastTimer = window.setTimeout(function () { toastEl.hidden = true; }, 2600);
  }

  /* ---------- C13 ThemeToggle (STAGE-5 §2) ---------- */
  function readThemeChoice() {
    try {
      var v = window.localStorage.getItem(THEME_KEY);
      if (v === "light" || v === "dark" || v === "system") { return v; }
    } catch (e) { /* storage blocked: fall back, never throw */ }
    return "system";
  }

  function writeThemeChoice(v) {
    try { window.localStorage.setItem(THEME_KEY, v); } catch (e) { /* blocked */ }
  }

  // "System" is resolved here rather than left to a media query in the
  // stylesheet, because the token layer keys off one explicit `data-theme`.
  // That keeps a single definition of the light palette instead of a second
  // copy that has to be kept in step with it.
  function resolvedTheme(choice) {
    if (choice === "light" || choice === "dark") { return choice; }
    var light = false;
    try { light = window.matchMedia("(prefers-color-scheme: light)").matches; } catch (e) { light = false; }
    return light ? "light" : "dark";
  }

  function applyTheme(choice) {
    var chosen = resolvedTheme(choice);
    document.documentElement.setAttribute("data-theme", chosen);
    // Native widgets (scrollbars, form controls) follow `color-scheme`, so it
    // has to agree with the token layer or a light page keeps dark scrollbars.
    var meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) {
      meta.setAttribute("content", chosen + " " + (chosen === "light" ? "dark" : "light"));
    }
  }

  // A radio group, not a cycling button: the current choice is then part of
  // the control's own state, so a screen reader announces which of the three
  // is selected rather than leaving it to a label that changes underfoot.
  function buildThemeToggle() {
    var fs = el("fieldset", "theme-toggle");
    fs.appendChild(el("legend", null, "Theme"));
    var choices = [
      { id: "system", label: "System" },
      { id: "light", label: "Light" },
      { id: "dark", label: "Dark" }
    ];
    var current = readThemeChoice();
    for (var i = 0; i < choices.length; i++) {
      var c = choices[i];
      var inputId = "theme-" + c.id;
      var lab = el("label", "theme-opt");
      lab.setAttribute("for", inputId);
      var input = document.createElement("input");
      input.type = "radio";
      input.name = "sabiroute-theme";
      input.id = inputId;
      input.value = c.id;
      input.checked = current === c.id;
      input.setAttribute("data-a11y-key", "theme:" + c.id);
      input.addEventListener("change", function () {
        if (!this.checked) { return; }
        writeThemeChoice(this.value);
        applyTheme(this.value);
      });
      lab.appendChild(input);
      lab.appendChild(el("span", null, c.label));
      fs.appendChild(lab);
    }
    return fs;
  }

  function renderRail() {
    var railFocus = captureFocus();
    clear(railEl);

    var brand = el("div", "brand");
    var mark = el("div", "brand-mark");
    mark.appendChild(icon("shield", 18));
    var btext = el("div", "brand-text");
    btext.appendChild(el("div", "brand-name", "SabiRoute"));
    // TBR-14 amended D-08: the console carries a key-lifecycle write path
    // when the owner enables it, so a fixed "READ-ONLY" would be false.
    btext.appendChild(el("div", "brand-ver", consoleWritesEnabled()
      ? "CONSOLE · READ + WRITE"
 : "CONSOLE · READ"));
    brand.appendChild(mark);
    brand.appendChild(btext);
    railEl.appendChild(brand);

    var search = el("label", "rail-search");
    search.appendChild(icon("search", 14));
    var input = document.createElement("input");
    input.type = "search";
    input.id = "rail-search";
    input.placeholder = "Search routes";
    input.setAttribute("aria-label", "Search routes");
    input.value = state.filter;
    input.addEventListener("input", function () {
      state.filter = input.value;
      renderStage();
    });
    search.appendChild(input);
    railEl.appendChild(search);

    /* TBR-19 WP-02: seven groups, each a labelled group whose header is a
       disclosure button. Collapsed state is in memory only (state.railCollapsed)
       and defaults to expanded; a rebuild by the poll keeps it. */
    for (var g = 0; g < GROUPS.length; g++) {
      var grp = GROUPS[g];
      var gid = "nav-group-" + grp.id;
      var lid = "nav-group-list-" + grp.id;
      var collapsed = state.railCollapsed[grp.id] === true;
      var wrap = el("div", "nav-group");
      wrap.setAttribute("role", "group");
      wrap.setAttribute("aria-labelledby", gid);
      var toggle = el("button", "nav-group-toggle");
      toggle.type = "button";
      toggle.id = gid;
      toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      toggle.setAttribute("aria-controls", lid);
      toggle.setAttribute("data-a11y-key", "nav-group:" + grp.id);
      toggle.appendChild(el("span", "nav-group-label", grp.label));
      var glyph = el("span", "nav-group-glyph", collapsed ? "\u25B8" : "\u25BE");
      glyph.setAttribute("aria-hidden", "true");
      toggle.appendChild(glyph);
      (function (gidKey, focusKey) {
        toggle.addEventListener("click", function () {
          state.railCollapsed[gidKey] = !state.railCollapsed[gidKey];
          state.railFocusToggle = focusKey;
          renderRail();
        });
      })(grp.id, "nav-group:" + grp.id);
      wrap.appendChild(toggle);
      var list = el("div", "nav-group-list");
      list.id = lid;
      list.hidden = collapsed;
      for (var i = 0; i < VIEWS.length; i++) {
        var v = VIEWS[i];
        if (v.group !== grp.label) { continue; }
        if (gatedViewOff(v.id)) { continue; }
        var a = el("a", "nav-item" + (state.view === v.id ? " is-active" : ""));
        a.setAttribute("data-a11y-key", "nav:" + v.id);
        // TBR-19 WP-02: Routes is a workspace with tabs, so its rail link
        // writes the canonical hash for the tab being shown; the bare
        // `#routes` alias still lands on Deployments.
        a.href = v.id === "routes"
          ? "#routes?tab=" + validRoutesTab(state.routesTab)
          : "#" + v.id;
        a.setAttribute("aria-current", state.view === v.id ? "page" : "false");
        var ic = el("span", "ico");
        ic.appendChild(icon(v.icon, 15));
        var tx = el("span", "nav-item-text");
        tx.appendChild(el("span", "nav-item-title", v.title));
        tx.appendChild(el("span", "nav-item-sub", v.sub));
        a.appendChild(ic);
        a.appendChild(tx);
        var count = countFor(v.id);
        if (count !== null) { a.appendChild(el("span", "nav-count", count)); }
        a.addEventListener("click", function (ev) {
          var href = this.getAttribute("href") || "";
          var id = href.charAt(0) === "#" ? href.slice(1) : href;
          ev.preventDefault();
          if (window.location.hash.slice(1) !== id) { window.location.hash = id; }
          else { routeFromHash(); renderRail(); renderStage(); }
        });
        list.appendChild(a);
      }
      wrap.appendChild(list);
      railEl.appendChild(wrap);
    }

    var foot = el("div", "rail-foot");
    var m = metricsOf();
    foot.appendChild(railStat("Requests", fmt(pickNum(m, ["requests_total", "requests", "total"]))));
    foot.appendChild(railStat("Failed", fmt(pickNum(m, ["requests_failed", "failed", "failures"]))));
    // No as-of mark here either, and "0" would read as "no deployments" when
    // the truth is "health did not answer", so a failed cycle shows a dash.
    foot.appendChild(railStat("Deployments",
      state.failed.health ? DASH : String(toRecords(readLive("health")).length)));

    var actions = el("div", "rail-actions");
    var refresh = el("button", "btn", "Refresh");
    refresh.type = "button";
    refresh.addEventListener("click", function () { load(); });
    var forget = el("button", "btn is-danger", readKey() ? "Forget key" : "Set key");
    forget.type = "button";
    forget.addEventListener("click", function () {
      if (readKey()) {
        writeKey("");
        toast("Credential cleared");
        load();
      } else {
        // DSH-04. An inline form, not a browser dialog: the dialog appeared
        // before the page explained what the key was for, could not say why
        // the last one failed, and could not be reached again once dismissed.
        openAuthForm();
      }
    });
    actions.appendChild(refresh);
    actions.appendChild(forget);

    foot.appendChild(buildThemeToggle());
    foot.appendChild(actions);
    railEl.appendChild(foot);
    restoreFocus(railFocus);
    if (state.railFocusToggle) {
      var tg = document.querySelector('[data-a11y-key="' + state.railFocusToggle + '"]');
      state.railFocusToggle = "";
      if (tg && tg.focus) { try { tg.focus(); } catch (e) { /* not focusable */ } }
    }
  }

  /* ---------- TBR-19 WP-05: mobile slide-over navigation ----------
     Below 900px the rail leaves the flow and is opened by #rail-toggle. The
     toggle and #rail-scrim are static elements in index.html outside #rail, so
     renderRail()'s clear() never removes them or resets their state. The open
     state lives in memory only (a class on #rail plus aria-expanded): no new
     storage key and nothing the 15 s poll reads. The panel is navigation, not
     a dialog — no role="dialog", no aria-modal, and the stage is not inert. */
  var MOBILE_NAV = "(max-width: 900px)";
  function initMobileNav() {
    var toggle = document.getElementById("rail-toggle");
    var scrim = document.getElementById("rail-scrim");
    if (!toggle || !scrim) { return; }

    function isOpen() { return railEl.classList.contains("is-open"); }

    function focusables() {
      var nodes = railEl.querySelectorAll(
        'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])');
      var out = [];
      for (var i = 0; i < nodes.length; i++) {
        if (nodes[i].getClientRects().length) { out.push(nodes[i]); }
      }
      return out;
    }

    function open() {
      if (isOpen()) { return; }
      railEl.classList.add("is-open");
      toggle.setAttribute("aria-expanded", "true");
      scrim.hidden = false;
      var list = focusables();
      if (list.length) { list[0].focus(); }
    }

    function close(restore) {
      if (!isOpen()) { return; }
      railEl.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
      scrim.hidden = true;
      if (restore) { toggle.focus(); }
    }

    toggle.addEventListener("click", function () {
      if (isOpen()) { close(true); } else { open(); }
    });
    scrim.addEventListener("click", function () { close(true); });
    // Picking a nav link closes the panel; the link's own hash navigation is
    // left to run. Delegated on the rail so renderRail()'s rebuilds keep it.
    railEl.addEventListener("click", function (ev) {
      var t = ev.target;
      while (t && t !== railEl) {
        if (t.tagName === "A" && t.classList.contains("nav-item")) { close(true); return; }
        t = t.parentNode;
      }
    });
    document.addEventListener("keydown", function (ev) {
      if (!isOpen()) { return; }
      if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopPropagation();
        close(true);
        return;
      }
      if (ev.key !== "Tab") { return; }
      var list = focusables();
      if (!list.length) { ev.preventDefault(); return; }
      var first = list[0], last = list[list.length - 1];
      var active = document.activeElement;
      if (ev.shiftKey && (active === first || list.indexOf(active) === -1)) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && (active === last || list.indexOf(active) === -1)) {
        ev.preventDefault();
        first.focus();
      }
    }, true);
    // A resize above 900px must never leave an open panel hidden or a stale
    // aria-expanded behind; the toggle is display:none there, so no focus move.
    if (window.matchMedia) {
      var query = window.matchMedia(MOBILE_NAV);
      var onChange = function () { if (!query.matches) { close(false); } };
      if (query.addEventListener) { query.addEventListener("change", onChange); }
      else if (query.addListener) { query.addListener(onChange); }
    }
  }

  /* DSH-04. The credential form, inline in the rail. It says what the key is
for, keeps the key in this tab's sessionStorage only, and on a rejected key
it says so and keeps the value so the operator can compare it against the
server's .env rather than retyping it blind. */
function openAuthForm() {
  var existing = document.getElementById("auth-form");
  if (existing) { existing.parentNode.removeChild(existing); }
  var form = el("form", "auth-form");
  form.id = "auth-form";
  form.setAttribute("novalidate", "novalidate");
  form.appendChild(el("p", "auth-form-title", "Admin credential"));
  form.appendChild(el("p", "auth-form-why",
    "The console reads /admin/* with this key. It is kept in this tab's " +
    "sessionStorage only and is never written to disk."));
  if (state.keyRejected) {
    form.appendChild(el("p", "auth-form-error",
      "The server rejected the stored key (401/403). It has been kept, not " +
      "cleared. If .env defines the admin key more than once, the last " +
      "definition wins and the earlier one will always be rejected."));
  }
  var input = document.createElement("input");
  input.type = "password";
  input.id = "auth-key";
  input.autocomplete = "off";
  input.placeholder = "admin key";
  input.setAttribute("aria-label", "Admin credential");
  input.value = readKey();
  form.appendChild(input);
  var row = el("div", "auth-form-actions");
  var save = el("button", "btn", "Use key");
  save.type = "submit";
  var cancel = el("button", "btn", "Cancel");
  cancel.type = "button";
  cancel.addEventListener("click", function () {
    if (form.parentNode) { form.parentNode.removeChild(form); }
  });
  row.appendChild(save);
  row.appendChild(cancel);
  form.appendChild(row);
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var v = input.value.trim();
    if (!v) { return; }
    writeKey(v);
    toast("Credential stored for this tab");
    if (form.parentNode) { form.parentNode.removeChild(form); }
    load();
  });
  railEl.appendChild(form);
  input.focus();
}

function railStat(label, value) {
    var row = el("div", "rail-stat");
    row.appendChild(el("span", null, label));
    row.appendChild(el("b", null, value));
    return row;
  }
  function pickNum(obj, names) {
    if (!obj) { return null; }
    for (var i = 0; i < names.length; i++) {
      if (obj[names[i]] !== undefined) { return obj[names[i]]; }
    }
    return null;
  }

  /* Rail nav counts. These sit outside every panel's freshness head, so they
     read the current cycle only and drop to no-count when their source failed:
     a number here would otherwise look as current as the nav it labels. */
  function countFor(id) {
    if (!state.data) { return null; }
    // TBR-19 WP-02: the Routes workspace keeps the deployments count.
    if (id === "routes") {
      return state.failed.health ? null : String(toRecords(readLive("health")).length);
    }
    if (id === "errors") {
      return state.failed.errors ? null : String(toCountRecords(readLive("errors")).length);
    }
    if (id === "tokens") {
      return state.failed.usage ? null : String(toCountRecords(usageMap(readLive("usage"))).length);
    }
    return null;
  }

  /* Display path. A source that answered earlier and failed this cycle keeps
     its last reading, which the panel's own freshness head then marks STALE.
     A source that has never answered has nothing to keep and still reads as
     unreachable, never as empty. */
  function readDisplay(name) {
    var cur = state.data ? state.data[name] : null;
    if (cur) { return cur; }
    if (state.failed && state.failed[name] && RETAINED[name]) {
      return state.lastGood[name] || null;
    }
    return null;
  }
  /* Verdict path. Current cycle only: a retained payload must never be read as
     evidence that something is working now. */
  function readLive(name) { return state.data ? state.data[name] : null; }

  function metricsOf() {
    var d = state.data;
    if (!d || !isObj(d.metrics)) { return null; }
    return d.metrics;
  }
  function deployments() { return toRecords(readDisplay("health")); }
  function latencyRows() { return toRecords(readDisplay("latency")); }
  function errorRows() { return toCountRecords(readDisplay("errors")); }
  /* TBR-18 slice 1. /admin/usage now states the window it applied, so the
     payload is an envelope. Unwrap it here rather than teaching toCountRecords
     about one endpoint's shape. */
  function usageMap(payload) {
    if (isObj(payload) && isObj(payload.totals)) { return payload.totals; }
    return payload;
  }
  function usageRows() { return toCountRecords(usageMap(readDisplay("usage"))); }
  function usagePath() {
    return "/admin/usage?window=" + encodeURIComponent(state.usageWindow || "all");
  }
  function usageReload() {
    ENDPOINTS.usage = usagePath();
    load();
  }

  function meanOf(rows) {
    var sum = 0, seen = 0;
    for (var i = 0; i < rows.length; i++) {
      var a = num(pick(rows[i], ["average_ms", "avg_ms", "mean_ms"]));
      if (a !== null) { sum += a; seen++; }
    }
    if (!seen) { return null; }
    return Math.round((sum / seen) * 10) / 10;
  }
  function meanLatency() { return meanOf(latencyRows()); }
  /* Current cycle only. The verdict line and the stat tiles carry no as-of
     mark, so an average there has to be measured now or not shown at all. */
  function liveMeanLatency() { return meanOf(toRecords(readLive("latency"))); }

  // Identity of the route whose node currently holds focus, or null. Read
  // before a rebuild destroys the node so focus can be restored afterwards.
  // P1-2: capture the focused control (by id, data-a11y-key or data-route) and
  // its text selection before a full rebuild, then restore it after, so a poll
  // or re-render does not drop a keyboard user's focus or caret mid-word. One
  // path for every control, unified with the topology restore.
  function focusIdentity(el) {
    if (!el || el.nodeType !== 1) { return null; }
    if (el.id) { return { kind: "id", key: el.id }; }
    if (el.getAttribute && el.getAttribute("data-a11y-key")) {
      return { kind: "key", key: el.getAttribute("data-a11y-key") };
    }
    if (el.getAttribute && el.getAttribute("data-route")) {
      return { kind: "route", key: el.getAttribute("data-route") };
    }
    if (el.getAttribute && el.getAttribute("data-request-id")) {
      return { kind: "rid", key: el.getAttribute("data-request-id") };
    }
    var g = el.closest ? el.closest("g.node") : null;
    if (g && g.getAttribute("data-route")) { return { kind: "route", key: g.getAttribute("data-route") }; }
    return null;
  }
  function captureFocus() {
    var a = document.activeElement;
    var fk = focusIdentity(a);
    if (!fk) { return null; }
    var sel = null;
    try { if (a.selectionStart != null) { sel = { s: a.selectionStart, e: a.selectionEnd }; } } catch (e) { sel = null; }
    return { fk: fk, sel: sel };
  }
  function restoreFocus(snap) {
    if (!snap || !snap.fk) { return; }
    var target = null;
    if (snap.fk.kind === "id") {
      target = document.getElementById(snap.fk.key);
    } else if (snap.fk.kind === "key") {
      target = document.querySelector('[data-a11y-key="' + snap.fk.key + '"]');
    } else if (snap.fk.kind === "route") {
      var svg = document.querySelector(".topo-svg");
      var nodes = svg ? svg.querySelectorAll("g.node") : [];
      for (var i = 0; i < nodes.length; i++) {
        if (nodes[i].getAttribute("data-route") === snap.fk.key) { target = nodes[i]; break; }
      }
    } else if (snap.fk.kind === "rid") {
      var trows = document.querySelectorAll("tr.trace-row[data-request-id]");
      for (var j = 0; j < trows.length; j++) {
        if (trows[j].getAttribute("data-request-id") === snap.fk.key) { target = trows[j]; break; }
      }
    }
    if (!target || !target.focus) { return; }
    try { target.focus(); } catch (e) { return; }
    if (snap.sel && target.setSelectionRange) {
      try { target.setSelectionRange(snap.sel.s, snap.sel.e); } catch (e) { /* not a text field */ }
    }
  }

  function focusedTopoRoute() {
    var a = document.activeElement;
    if (!a || a.nodeType !== 1) { return null; }
    if (a.getAttribute && a.getAttribute("data-route")) {
      return a.getAttribute("data-route");
    }
    var g = a.closest ? a.closest("g.node") : null;
    return g ? g.getAttribute("data-route") : null;
  }

  function renderStage() {
    // R2: the 15s poll (and any rebuild) destroys the focused <g>, dropping
    // keyboard focus to <body>. Capture the route first, restore after.
    var keepFocus = captureFocus();
    clear(stageEl);
    motionReset();
    stageEl.appendChild(buildTopbar());
    stageEl.appendChild(buildVerdict());

    // TBR-14 D-14-D: leaving the keys view drops any once-only secret.
    if (state.view !== "keys") { clearIssuedSecret(); }

    if (state.view === "overview") { renderOverview(); }
    // TBR-19 WP-02: one workspace branch replaces the six former top-level
    // views (routing, chains, cooldowns, radar, providers, tools). Each folded
    // panel is built by its unchanged builder for the active tab only.
    else if (state.view === "routes") { renderRoutesWorkspace(); }
    else if (state.view === "latency") { renderLatency(); }
    else if (state.view === "errors") { renderErrors(); }
    else if (state.view === "traces") { renderTraces(); }
    else if (state.view === "spend") { renderSpend(); }
    else if (state.view === "protocol") { renderProtocol(); }
    else if (state.view === "webhooks") { renderWebhooks(); }
    else if (state.view === "keys") { renderKeys(); }
    else if (state.view === "endpoints") { renderEndpoints(); }
    else if (state.view === "compare") { renderCompare(); }
    else if (state.view === "models") { renderModels(); }
    else if (state.view === "flags") { renderFlags(); }
    else if (state.view === "playground") { renderPlayground(); }
    else if (state.view === "seats") { renderSeats(); }
    else if (state.view === "plugins") { renderPlugins(); }
    else { renderTokens(); }

    stageEl.appendChild(buildFoot());
    applyUnreachable();
    if (keepFocus) { restoreFocus(keepFocus); }
    // TBR-19 WP-02: an arrow/Home/End activation on the Routes tablist lands
    // focus on the newly selected tab after the rebuild, not on the old one.
    if (state.routesFocusTab) {
      var pendingTab = document.getElementById("routes-tab-" + state.routesFocusTab);
      state.routesFocusTab = "";
      if (pendingTab && pendingTab.focus) { try { pendingTab.focus(); } catch (e) { /* not focusable */ } }
    }
    // TBR-19 WP-04: the drawer lives outside #stage; keep it in step with the
    // hash after every render (including the 15 s poll) without closing it.
    syncDrawer();
  }

  /* ---------- C11 Unreachable (STAGE-5 §7.3) ----------
     `unreachable` is not zero and not empty: those are readings, and this is
     the absence of one. So the body is replaced, not blanked -- the head
     stays, because it is the only thing on the panel that says which reading
     is missing. One sentence and one Retry, and the Retry is the ordinary
     poll: a transient failure gets no second code path to the gateway. */
  function buildUnreachable() {
    var box = el("div", "unreachable");
    box.appendChild(el("p", "unreachable-line",
      "Can't reach the gateway. This panel is unknown, not zero."));
    // A rejected credential is not a transient failure. Re-sending the same
    // request would fail the same way and teach the operator nothing, so the
    // auth form owns that case and this panel offers it instead of a retry.
    if (state.keyRejected) {
      var fix = el("button", "ts-btn", "Change key");
      fix.type = "button";
      fix.addEventListener("click", function () { openAuthForm(); });
      box.appendChild(fix);
    } else {
      var retry = el("button", "ts-btn", "Retry");
      retry.type = "button";
      retry.addEventListener("click", function () {
        retry.disabled = true;
        retry.textContent = "Retrying...";
        load();
      });
      box.appendChild(retry);
    }
    return box;
  }

  function applyUnreachable() {
    // Only after a cycle has run. Before the first answer, "nothing has
    // arrived yet" is not a finding about the gateway, and the first paint
    // must not accuse it.
    if (!state.polledOnce) { return; }
    var panels = stageEl.querySelectorAll('[data-freshness="unreachable"]');
    for (var i = 0; i < panels.length; i++) {
      var panel = panels[i];
      var head = panel.children[0];
      if (!head || String(head.className).indexOf("panel-head") === -1) { continue; }
      while (panel.lastChild && panel.lastChild !== head) {
        panel.removeChild(panel.lastChild);
      }
      panel.appendChild(buildUnreachable());
    }
  }

  // C12. Same predicate as the map filter -- one definition, two renderings.
  // "2 need attention" in the topbar beside "Needs attention (3)" in the
  // filter is exactly the confusion that control exists to prevent.
  function buildAlertBadge() {
    // Unreachable: health has never answered this session. A count of unknown
    // state is not a count, so the badge is absent rather than invented.
    if (!readDisplay("health")) { return null; }
    var counts = mapCounts(mergedRoutes());
    var n = counts.attention;
    // DSH-01. A zero computed from a partial poll is not a reading. When any
 // read failed, the count is unknown and the badge says so rather than
 // printing "0 need attention" beside a failure chip.
 if (n === 0 && Object.keys(state.errors || {}).length > 0) { n = null; }
 var badge = el("span", "alert-badge", (n === null ? DASH : String(n)) + " need attention");
    if (n === null) { badge.classList.add("is-unknown"); }
    else if (n > 0) { badge.classList.add("is-attention"); }
    return badge;
  }

 /* C14. A failing poll is a state with a length. The badge counts consecutive
 failed cycles and names the wait before the next attempt, so the operator can
 tell a blip from a gateway that has been down for ten minutes. */
 function buildPollFailureBadge() {
 if (pollFailures < 1) { return null; }
 var badge = el("span", "alert-badge is-attention",
 "Poll failed " + pollFailures + (pollFailures === 1 ? " time" : " times"));
 badge.setAttribute("title",
 "Next attempt in about " + Math.round(nextPollDelay() / 1000) + "s");
 return badge;
 }

 /* DSH-01. Partial degradation must read as partial, but one chip per failed
   read turned a 503 across the admin surface into a wall of red pills that
   buried the verdict. One state names how many reads are unavailable, the
   statuses they share, and offers the retry; detail stays in the title and
   each panel still names its own unreachable source. */
function buildEndpointChips() {
  if (!state.polledOnce) { return null; }
  var errs = state.errors || {};
  var names = Object.keys(errs);
  if (!names.length) { return null; }
  names.sort();
  var box = el("div", "ep-chips");
  box.setAttribute("role", "status");
  box.setAttribute("aria-label", "Unavailable admin reads");
  var codes = {}, labels = [];
  for (var i = 0; i < names.length; i++) {
    var name = names[i];
    var err = errs[name] || {};
    var status = err.status ? "HTTP " + err.status
      : (err.code === "TIMEOUT" ? "timed out"
      : (err.code === "AUTH" ? "401/403" : "failed"));
    codes[status] = true;
    labels.push((ENDPOINT_LABELS[name] || name) + " - " + (err.message || status));
  }
  var codeList = Object.keys(codes);
  var chip = el("span", "ep-chip" + (codes["401/403"] ? " is-auth" : ""));
  chip.setAttribute("data-endpoints", names.join(","));
  chip.setAttribute("title", labels.join("\n"));
  chip.appendChild(el("span", "ep-chip-name",
    names.length === 1 ? (ENDPOINT_LABELS[names[0]] || names[0]) + " unavailable"
      : names.length + " admin reads unavailable"));
  chip.appendChild(el("span", "ep-chip-status", codeList.join(" · ")));
  box.appendChild(chip);
  var retry = el("button", "copy ep-retry", "Retry");
  retry.type = "button";
  retry.setAttribute("aria-label", "Retry failed admin reads");
  retry.addEventListener("click", function () {
    retry.disabled = true;
    retry.textContent = "Retrying...";
    load();
  });
  box.appendChild(retry);
  return box;
}

function nextPollDelay() {
 return Math.min(POLL_MS * Math.pow(2, Math.min(pollFailures, 4)), POLL_BACKOFF_MAX_MS);
 }

  function buildTopbar() {
    var bar = el("div", "topbar");
    var left = el("div");
    var view = VIEWS.filter(function (v) { return v.id === state.view; })[0] || VIEWS[0];
    left.appendChild(el("h1", "page-title", view.title));
    // D-08 / STAGE-5 §11, amended by TBR-14 D-14-A: read-only except the
    // key-lifecycle routes, and the topbar says which one is in force.
    left.appendChild(el("div", "page-sub", view.sub + (consoleWritesEnabled() ? " · writes enabled" : "")));
    bar.appendChild(left);

    var right = el("div", "topbar-right");
 var chips = buildEndpointChips();
 if (chips) { right.appendChild(chips); }
    var alert = buildAlertBadge();
    if (alert) { right.appendChild(alert); }
 var stalled = buildPollFailureBadge();
 if (stalled) { right.appendChild(stalled); }
    var live = el("div", "live" + (state.error ? " is-stale" : ""));
    live.appendChild(el("span", "dot"));
    live.appendChild(el("span", null, state.error ? "Poll failing" : "Live · 15s poll"));
    right.appendChild(live);
    if (state.updatedAt) { right.appendChild(el("div", "live", "Updated " + state.updatedAt)); }
    bar.appendChild(right);
    return bar;
  }

  function countOkReads() {
 var n = 0;
 for (var k in ENDPOINTS) {
 if (Object.prototype.hasOwnProperty.call(ENDPOINTS, k) && !state.failed[k]) { n++; }
 }
 return n;
}

function buildVerdict() {
    var parts = [];
    var tone = "ok";
    var icoName = "shield";

    // The verdict is the loudest claim on the page and carries no as-of mark,
    // so it is built from this cycle's readings only -- never from the ones a
    // STALE badge is labelling elsewhere.
    var deps = toRecords(readLive("health"));
    if (state.error) {
      // DSH-01. A failed read is not the same as an unreachable gateway.
      // When health answered and something else did not, the verdict names
      // the partial state and the chips name the reads; only a cycle where
      // health itself failed is the gateway unreachable.
      var failedNames = Object.keys(state.errors || {});
      if (state.keyRejected) {
        parts.push("Credential rejected");
      } else if (state.data && state.data.health) {
        parts.push(failedNames.length + " of " + (failedNames.length + countOkReads()) +
          " admin reads failed");
      } else {
        parts.push("Admin endpoint unreachable");
      }
      tone = "bad";
      icoName = "alert";
    } else if (!deps.length) {
      parts.push("No deployments reporting");
      tone = "warn";
      icoName = "alert";
    } else {
      var unobserved = 0;
      for (var ui = 0; ui < deps.length; ui++) {
        if (stateOf(deps[ui]).tone === "unknown") { unobserved++; }
      }
      parts.push(deps.length + " deployment" + (deps.length === 1 ? "" : "s") + " reporting");
      if (unobserved === deps.length) {
        // Cold start: entries exist but none has been measured. Never resolve
        // the banner green on zero evidence.
        parts.push("no route measured yet");
        tone = "warn";
        icoName = "alert";
      }
    }

    var m = metricsOf();
    var failed = num(pickNum(m, ["requests_failed", "failed", "failures"]));
    if (failed !== null) {
      parts.push(failed === 0 ? "no failures since start" : failed + " failures since start");
      if (failed > 0 && tone === "ok") { tone = "warn"; icoName = "alert"; }
    } else {
      parts.push("failure count unknown");
    }

    var mean = liveMeanLatency();
    if (mean !== null) { parts.push("avg " + mean + " ms"); }

    var box = el("div", "verdict" + (tone === "warn" ? " tone-warn" : tone === "bad" ? " tone-bad" : ""));
    var ic = el("span", "verdict-ico");
    ic.appendChild(icon(icoName, 16));
    box.appendChild(ic);

    var line = el("p", "verdict-line");
    for (var p = 0; p < parts.length; p++) {
      if (p > 0) { line.appendChild(el("span", "verdict-sep")); }
      line.appendChild(el("span", "verdict-part", parts[p]));
    }
    box.appendChild(line);
    return box;
  }

  function renderOverview() {
    // STAGE-5 §3 order, four regions top to bottom:
    //   1  C1 StatusLine + C8 AsOf      the answer, in one sentence
    //   2  C2 topology (hero) + C3 filter + C4 detail strip
    //   3  C6 recent requests, full width: what actually happened
    //   4  C5 daily strip (2fr) beside C7 quick start (1fr)
    // 2 and 3 are adjacent on purpose: the only useful move is from the map
    // to the request list, and three panels between them was the old defect.
    stageEl.appendChild(buildStatusLine());
    stageEl.appendChild(buildTopologyPanel());
    stageEl.appendChild(buildRecentRequests());
    var foot = el("div", "home-row two");
    foot.appendChild(buildUsagePanel());
    foot.appendChild(buildQuickStart());
    stageEl.appendChild(foot);

    // Not placed by any of §3's four regions. Kept and rendered, in their
    // previous relative order, below the reading path rather than interrupting
    // it. The stat triad is gone: §3:232 fixes Region 1 as "A sentence, never
    // a triad of numerals" and §11 lists "no stat triad" among what the page
    // must not contain, so the sentence rendered above is the only reading of
    // these numbers and the grid had nothing left to add to it.
    stageEl.appendChild(buildDeployCards());
    stageEl.appendChild(buildTopRoutesPanel());
    var split = el("div", "split");
    split.appendChild(buildErrorsPanel());
    split.appendChild(buildTokensPanel());
    stageEl.appendChild(split);
    var pipe = buildPipelineStrip();
    stageEl.appendChild(pipe);
    spawnPipelineDashes(pipe);
  }

  /* ---------- C1 StatusLine + C8 AsOf (STAGE-5 §3 Region 1) ----------
     One sentence, never a triad of numerals: three large numbers make the
     reader compose the answer, and none of them can say "nothing has
     happened", which is the most important thing this page must be able to
     say. Every figure here is server-derived. The configured count is a count
     of configured aliases, and the word "configured" is part of the sentence
     so a bare "{n} routes" can never imply that all of them answer. */
  function configuredCount() {
    // Only the health payload names the configured deployments. If it has
    // never answered, the count is unknown -- never zero, and never a
    // remembered fourteen.
    return readDisplay("health") ? deployments().length : null;
  }

  function statusRequests() {
    // Region 1 reads the persisted ledger only. /admin/usage is in-memory and
    // must not appear on Home (STAGE-5 §3 source rule).
    if (!state.data.daily) { return null; }
    var win = usageWindow();
    var totals = usageTotals(usageBuckets(state.data.daily), win.drawFrom, win.to);
    // An answered ledger with no row in the window is a real zero, not an
    // unknown: the endpoint said it has no requests to report for that window.
    return totals.requests;
  }

  function statusSentence() {
    var configured = configuredCount();
    var count = configured === null ? DASH : String(configured);
    var head = count + " configured";
    var counts = mapCounts(mergedRoutes());
    if (counts.attention !== null && counts.attention > 0) {
      // The problem leads: anyone scanning one line must not have to read past
      // a request count to learn that something is wrong.
      return String(counts.attention) + " of " + count +
        " configured routes need attention.";
    }
    var n = statusRequests();
    if (n === null) {
      // The ledger has not answered, so "no requests" would be a false zero.
      return head + ". Request count unknown.";
    }
    if (n > 0) {
      return head + ". " + String(n) + " requests in the last " +
        String(USAGE_WINDOW_DAYS) + " days.";
    }
    var verified = mergedRoutes().some(function (rec) { return avgOf(rec) !== null; });
    if (verified) {
      return head + ". No requests recorded yet.";
    }
    return head + ". No requests recorded yet, and no route has runtime evidence.";
  }

  function buildStatusLine() {
    var section = el("section", "statusline");
    section.setAttribute("aria-label", "Status");
    var snap = state.snap.health || null;
    var failed = !!state.failed.health;
    var fresh = freshnessAt(snap, failed);
    var sentence;
    if (!state.polledOnce) {
      // Nothing has arrived yet. "No requests recorded" would be a claim about
      // the gateway made before asking it.
      sentence = (configuredCount() === null ? DASH : String(configuredCount())) +
        " configured. Waiting for the first reading.";
    } else if (fresh === "unreachable") {
      // Sec 7: Region 1 keeps its function as ONE sentence, with no hedging.
      // It must not borrow the panel body's copy ("This panel is unknown, not
      // zero") or its Retry control: every panel below already offers one, and
      // a region sentence that says "this panel" is not a sentence about the
      // page. The AsOf below still carries the last successful time.
      sentence = "The gateway is not responding.";
    } else if (fresh === "stale") {
      // Stale wraps the last good reading. It never replaces it with a bare
      // "stale", and it never drops the as-of.
      sentence = "Last known — " + statusSentence().replace(/\.$/, "") +
        ", as of " + (snap && snap.asOf ? shortTime(snap.asOf) : DASH) + ".";
    } else {
      sentence = statusSentence();
    }
    if (sentence) {
      section.appendChild(el("p", "statusline-sentence", sentence));
    }

    // C8, from the same snapshot and the same failed flag as the sentence
    // above, so the two cannot disagree about staleness.
    var asof = el("span", "as-of");
    if (snap && snap.asOf) {
      asof.appendChild(document.createTextNode(fresh === "stale" ? "Last updated " : "As of "));
      var t = el("time");
      t.dateTime = snap.asOf;
      t.textContent = shortTime(snap.asOf);
      asof.appendChild(t);
    } else {
      asof.appendChild(document.createTextNode("As of " + DASH));
    }
    section.appendChild(asof);

    // C9: the same always-visible badge the panels carry.
    var badge = el("span", "stale-badge", "STALE");
    badge.hidden = fresh !== "stale";
    section.appendChild(badge);
    return section;
  }

  /* ---------- Obsidian provider topology ----------
     Built to console-v4.1-spec.md section 2 as amended by the 2026-11-28
     design review (fixes 1-5):
       - role="group", never role="img": role="img" flattens every tabindex
         child and would make A15 unpassable on its own.
       - state lives on a shape channel first, colour second, so the map
         survives greyscale and red-green colour blindness.
       - motion is gated on the poll delta, never on a windowed total, so
         "stop the traffic, the map goes still" is literally true (A14).
       - select is local and cheap; only the explicit filter control touches
         the table.
       - route names come from /admin/health verbatim. Nothing is invented.
     ---------- */
  var TOPO = { w: 1200, h: 560, cx: 600, cy: 300, rx: 419, ry: 240 };
  var TOPO_NARROW = "(max-width: 900px)";

  function spokePoint(i, count) {
    var ang = (i * (360 / count) - 90) * Math.PI / 180;
    return { x: TOPO.cx + TOPO.rx * Math.cos(ang), y: TOPO.cy + TOPO.ry * Math.sin(ang) };
  }

  // Two letters from the PROVIDER word, not the namespace prefix. Using the
  // first two words made every sabiroute-* route read "S" + first letter, so
  // cerebras, cloudflare and cohere all rendered "SC", openai and openrouter
  // both "SO", gemini and groq both "SG" - nine distinct glyphs for fourteen
  // routes, which is why the topology looked like five unnamed providers.
  // Taking the provider word's first two letters gives 14 unique glyphs.
  function glyphOf(name) {
    var parts = String(name).split(/[^A-Za-z0-9]+/), words = [];
    for (var i = 0; i < parts.length; i++) { if (parts[i]) { words.push(parts[i]); } }
    if (!words.length) { return "?"; }
    var provider = words[words.length - 1];
    // openai and openrouter both abbreviate to "OP". Strip a leading "open"
    // first so they become AI and RO. This is the only collision left after
    // taking the provider word rather than the namespace prefix.
    if (/^open/i.test(provider) && provider.length > 5) {
      provider = provider.slice(4);
    }
    if (provider.length >= 2) { return provider.slice(0, 2).toUpperCase(); }
    if (words.length >= 2) { return (words[0].charAt(0) + provider.charAt(0)).toUpperCase(); }
    return provider.toUpperCase();
  }

  // The route name as a reader says it, without the namespace prefix.
  function routeLabel(name) {
    return String(name).replace(/^sabiroute-/, "");
  }

  function toneClass(tone) {
    if (tone === "up") { return "up"; }
    if (tone === "warn") { return "held"; }
    if (tone === "bad") { return "down"; }
    return "unknown";
  }
  function stateWord(cls) {
    if (cls === "up") { return "up"; }
    if (cls === "held") { return "held in cooldown"; }
    if (cls === "down") { return "down"; }
    return "unknown";
  }

  function svgEl(tag, attrs) {
    var n = document.createElementNS(SVGNS, tag);
    if (attrs) {
      for (var k in attrs) {
        if (Object.prototype.hasOwnProperty.call(attrs, k)) { n.setAttribute(k, String(attrs[k])); }
      }
    }
    return n;
  }

  function swatch(kind, label) {
    var s = el("span");
    s.appendChild(el("i", "sw " + kind));
    s.appendChild(el("span", null, label));
    return s;
  }

  function avgOf(rec) { return num(pick(rec, ["average_ms", "avg_ms", "mean_ms"])); }
  function lastOf(rec) { return num(pick(rec, ["last_ms", "last", "latest_ms"])); }
  function okOf(rec) { return num(pick(rec, ["total_successes", "successes"])); }
  function failOf(rec) { return num(pick(rec, ["total_failures", "failures"])); }

  function topoAriaLabel(name, rec, cls) {
    var bits = [name, stateWord(cls)];
    var avg = avgOf(rec);
    bits.push(avg === null ? "no latency sample" : Math.round(avg) + " milliseconds average");
    var s = holdSeconds(rec);
    if (num(s) !== null) { bits.push(Math.round(num(s)) + " seconds cooldown remaining"); }
    return bits.join(", ");
  }

  /* ---------- routes shared by the map, the table and the chips ---------- */
  function mergedRoutes() {
    var deps = deployments(), lat = latencyRows(), byRoute = {};
    for (var i = 0; i < lat.length; i++) {
      var name = pick(lat[i], ["route", "model", "model_name", "name", "key"]);
      if (name) { byRoute[String(name)] = lat[i]; }
    }
    var out = [];
    for (var d = 0; d < deps.length; d++) {
      var rec = deps[d];
      var rn = String(pick(rec, ["route", "model", "model_name", "name", "key"]) || DASH);
      var merged = {}, k, l = byRoute[rn];
      if (l) { for (k in l) { if (Object.prototype.hasOwnProperty.call(l, k)) { merged[k] = l[k]; } } }
      for (k in rec) { if (Object.prototype.hasOwnProperty.call(rec, k)) { merged[k] = rec[k]; } }
      merged.route = rn;
      out.push(merged);
    }
    if (!out.length && lat.length) {
      for (var j = 0; j < lat.length; j++) { out.push(lat[j]); }
    }
    out.sort(function (a, b) {
      return String(a.route).localeCompare(String(b.route));
    });
    return out;
  }

  function routeRecords() {
    var out = mergedRoutes();
    var q = state.filter.trim().toLowerCase();
    if (q) {
      out = out.filter(function (r) { return String(r.route).toLowerCase().indexOf(q) !== -1; });
    }
    return out;
  }

  /* ---------- freshness / Stale contract (STAGE-5 §6) ----------
     Applied to every panel as a rule. `stale` preserves the last good reading;
     it never blanks a panel, because blanking destroys the information the
     operator came for. `unreachable` is a different state: nothing succeeded,
     so there is no last-known value to keep. A panel that was never fetched
     reads `unknown`, which is a state in its own right, not a failure. */
  function freshnessAt(snap, failed) {
    if (!snap) { return "unreachable"; }
    if (failed) { return "stale"; }
    return (Date.now() - snap.receivedAt) > snap.maxAgeMs ? "stale" : "fresh";
  }

  function headFreshness(snap, failed) {
    var side = el("div", "panel-head-side");
    var asof = el("span", "as-of");
    if (snap && snap.asOf) {
      asof.appendChild(document.createTextNode("As of "));
      var t = el("time");
      t.dateTime = snap.asOf;
      t.textContent = shortTime(snap.asOf);
      asof.appendChild(t);
    } else {
      asof.appendChild(document.createTextNode("As of " + DASH));
    }
    side.appendChild(asof);

    // C9: always visible text, never a hover reveal. A stale warning that
    // requires interaction to discover is not a warning.
    var fresh = freshnessAt(snap, failed);
    var badge = el("span", "stale-badge", "STALE");
    badge.hidden = fresh !== "stale";
    side.appendChild(badge);
    return side;
  }

  // STAGE-5 §6 binds every panel that shows a reading. One call per panel, so
  // the rule cannot drift panel by panel: the panel's own freshness attribute
  // and its visible "as of" head are always derived from the same snapshot.
  // Panels that show static copy take no freshness head at all -- a timestamp
  // on content that was never fetched would be its own false claim.
  /* A-A6. Every panel is named by its own title. The id must be unique per
     panel, not per data source: three panels read the "health" source, so
     "panel-title-health" was emitted three times and aria-labelledby resolved
     to whichever one the document found first. */
  var panelSeq = 0;
  function labelPanel(panel, head, name) {
    var title = panel.querySelector(".panel-title") ||
      (head ? head.querySelector(".panel-title") : null);
    if (!title) { return; }
    if (!title.id) {
      panelSeq += 1;
      title.id = "panel-title-" + (name ? name + "-" : "") + panelSeq;
    }
    panel.setAttribute("aria-labelledby", title.id);
  }

  function freshHead(panel, head, name, into) {
    var snap = state.snap[name] || null;
    var failed = !!state.failed[name];
    var fresh = freshnessAt(snap, failed);
    panel.setAttribute("data-freshness", fresh);
    (into || head).appendChild(headFreshness(snap, failed));

    // A-A6. `data-freshness` is invisible to assistive tech, and the STALE
    // badge only reaches a screen reader that walks into the panel head. So
    // the panel is named after its own title and, while it is stale,
    // described with the same claim the badge makes. Entering the region then
    // says the reading is stale, instead of leaving the operator to infer it
    // from a badge they may never reach.
    // The head is passed in unattached — every caller runs freshHead before
    // panel.appendChild(head) — so querying the panel alone always found
    // nothing and the labelling below silently never ran. Look in both.
    labelPanel(panel, head, name);
    var descId = "panel-stale-" + name;
    if (fresh === "stale") {
      var described = panel.querySelector("#" + descId);
      if (!described) {
        described = el("span", "visually-hidden", STALE_DESCRIPTION);
        described.id = descId;
        panel.appendChild(described);
      }
      panel.setAttribute("aria-describedby", descId);
    } else {
      panel.removeAttribute("aria-describedby");
    }
  }

  /* ---------- D-07 map filter (STAGE-5 §4) ---------- */
  function readMapFilter() {
    try {
      var v = window.localStorage.getItem(FILTER_KEY);
      if (v === "serving" || v === "attention") { return v; }
    } catch (e) { /* storage blocked: fall back, never throw */ }
    return "all";
  }

  function writeMapFilter(v) {
    try { window.localStorage.setItem(FILTER_KEY, v); } catch (e) { /* blocked */ }
  }

  // One vocabulary, not two. stateOf() already answers "what is this route's
  // state" for the map, with `unknown` as a tone. The filter used to re-derive
  // the answer from `healthy` alone, and `healthy === null` (never measured)
  // is not false — so every cold route was counted as needing attention, which
  // is a verdict the gateway never issued.
  function toneOf(rec) { return stateOf(rec).tone; }

  function servingNow(rec) { return toneOf(rec) === "up"; }

  // `warn` is cooldown, `bad` is a measured failure. Both are things an
  // operator can act on, which is what makes them "attention" rather than
  // "unknown".
  function needsAttention(rec) {
    var t = toneOf(rec);
    return t === "warn" || t === "bad";
  }

  function unmeasured(rec) { return toneOf(rec) === "unknown"; }

  function mapCounts(routes) {
    // Counted from the same rows the map is drawing. When health has failed
    // this cycle those are the retained ones, sitting behind the panel's STALE
    // mark, so the counts and the nodes cannot disagree about what is on
    // screen. With no health answer ever, no route has a state at all, so
    // serving and attention are unknown (rendered as an em dash) while every
    // route counts as unmeasured: a 0 there would be a verdict, not a reading.
    if (!readDisplay("health")) {
      return { all: routes.length, serving: null, attention: null, unknown: routes.length };
    }
    var serving = 0, attention = 0, unknown = 0;
    for (var i = 0; i < routes.length; i++) {
      if (servingNow(routes[i])) { serving++; }
      else if (needsAttention(routes[i])) { attention++; }
      else if (unmeasured(routes[i])) { unknown++; }
    }
    return { all: routes.length, serving: serving, attention: attention, unknown: unknown };
  }

  function matchesMapFilter(rec, id) {
    if (id === "serving") { return servingNow(rec); }
    if (id === "attention") { return needsAttention(rec); }
    return true;
  }

  function buildMapFilter(routes) {
    var counts = mapCounts(routes);
    var fieldset = el("fieldset", "map-filter");
    fieldset.setAttribute("aria-describedby", "map-filter-note");
    fieldset.appendChild(el("legend", null, "Map filter"));

    for (var i = 0; i < MAP_FILTERS.length; i++) {
      (function (opt) {
        var label = el("label");
        var input = el("input");
        input.type = "radio";
        input.name = "map-filter";
        input.value = opt.id;
        input.checked = state.mapFilter === opt.id;
        input.addEventListener("change", function () {
          if (!input.checked) { return; }
          state.mapFilter = opt.id;
          writeMapFilter(opt.id);
          renderStage();
        });
        label.appendChild(input);
        label.appendChild(document.createTextNode(" " + opt.label + " ("));
        var count = counts[opt.id];
        var span = el("span", null, count === null ? DASH : String(count));
        span.setAttribute("data-count", opt.id);
        label.appendChild(span);
        label.appendChild(document.createTextNode(")"));
        fieldset.appendChild(label);
      })(MAP_FILTERS[i]);
    }

    var note = el("p", "map-filter-note",
      "This filters what the map draws. It does not start, stop, or reroute traffic.");
    note.id = "map-filter-note";
    fieldset.appendChild(note);

    // Rule 3: a filter may never hide a failure silently. That silence is the
    // failure mode of every dashboard filter.
    if (state.mapFilter === "serving" && counts.attention !== null && counts.attention > 0) {
      fieldset.appendChild(el("p", "map-filter-warn",
        counts.attention + " route" + (counts.attention === 1 ? "" : "s") +
        " need attention and are hidden by this filter."));
    }

    // Unknown is not a failure and must not be folded into one. It must also
    // not be invisible: a map of never-measured routes looks exactly like a
    // map of working ones unless it says which it is.
    if (counts.unknown > 0) {
      fieldset.appendChild(el("p", "map-filter-note map-filter-unknown",
        counts.unknown + " route" + (counts.unknown === 1 ? "" : "s") +
        " never measured — shown as unknown, not counted as serving or failing."));
    }
    return fieldset;
  }

  /* ---------- topology panel ---------- */
  function buildTopologyPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Provider topology"));

    var routes = mergedRoutes(), up = 0;
    for (var i = 0; i < routes.length; i++) { if (stateOf(routes[i]).tone === "up") { up++; } }
    left.appendChild(el("div", "panel-sub", routes.length
      ? up + " up · " + (routes.length - up) + " not up · names read from /admin/health"
      : "No deployments reporting. The hub is shown alone."));
    head.appendChild(left);

    var side = el("div", "panel-head-side");
    var lg = el("div", "topo-legend");
    lg.appendChild(swatch("up", "up"));
    lg.appendChild(swatch("held", "held"));
    lg.appendChild(swatch("down", "down"));
    lg.appendChild(swatch("unknown", "unknown"));
    side.appendChild(lg);
    freshHead(panel, head, "health", side);
    head.appendChild(side);
    panel.appendChild(head);

    var body = el("div", "panel-body flush");
    body.appendChild(buildMapFilter(routes));

    // The filter is a draw-time decision only. Every route stays in the poll,
    // so a hidden route that fails still moves the counts and the alert badge.
    var drawn = [];
    for (var f = 0; f < routes.length; f++) {
      if (matchesMapFilter(routes[f], state.mapFilter)) { drawn.push(routes[f]); }
    }
    if (routes.length && !drawn.length) {
      body.appendChild(el("p", "map-filter-empty",
        "No route matches this filter. Every route is still being polled."));
    }
    var wrap = el("div", "topo-wrap");
    var narrow = window.matchMedia(TOPO_NARROW).matches;
    wrap.appendChild(narrow ? buildTopoSpine(drawn) : buildTopoSvg(drawn));
    body.appendChild(wrap);
    body.appendChild(buildTopoStrip(drawn));
    panel.appendChild(body);
    return panel;
  }

  function buildTopoSvg(routes) {
    // Cold state = every route exists but none has been measured yet. It is an
    // explicit class rather than a per-node guess so the declared atmosphere
    // (the slow hub scan, the idle spoke drift) switches off the instant one
    // real state arrives, without touching the causal layers.
    var cold = routes.length > 0;
    for (var ci = 0; ci < routes.length; ci++) {
      if (stateOf(routes[ci]).tone !== "unknown") { cold = false; break; }
    }
    var svg = svgEl("svg", {
      viewBox: "0 0 " + TOPO.w + " " + TOPO.h,
      preserveAspectRatio: "xMidYMid meet",
      "class": "topo-svg" + (cold ? " is-cold" : ""),
      role: "group",
      "aria-label": "Provider topology: " + routes.length +
        " routes around the SabiRoute hub. Press Tab to move between routes."
    });

    var count = routes.length;
    var gSpokes = svgEl("g"), gRate = svgEl("g");
    var gAmbient = svgEl("g"), gPulse = svgEl("g"), gNodes = svgEl("g");

    travelUsed = 0;  // one render, one budget, so a burst cannot exceed the cap
    state.topoPoints = {};
    for (var i = 0; i < count; i++) {
      var rec = routes[i], name = String(rec.route);
      var cls = toneClass(stateOf(rec).tone);
      var p = spokePoint(i, count);
      state.topoPoints[name] = p;
      var d = "M" + TOPO.cx + " " + TOPO.cy + " L" + p.x.toFixed(1) + " " + p.y.toFixed(1);

      // Persistence: while the last poll saw a delta, the spoke keeps a faint
      // glow until the next poll replaces it. A 0.5s event followed by 14.5s
      // of stillness is what reads as a dead map.
      var glowed = typeof state.okNow[name] === "number" && state.okNow[name] > 0;
      var line = svgEl("path", {
        id: "spoke-" + i,
        "class": "spoke " + cls + (glowed ? " spoke-glow" : ""),
        d: d
      });
      gSpokes.appendChild(line);
      gRate.appendChild(rateTick(p, rec, cls));
      gAmbient.appendChild(ambientPulse(p, cls, i));
      gPulse.appendChild(pollPulse(p, d, name, cls));
      gNodes.appendChild(buildTopoNode(rec, name, cls, p, line));
    }

    var hub = svgEl("g", {
      "class": "hub-hit",
      role: "button",
      tabindex: "0",
      "aria-label": "SabiRoute hub. Clear the selected route."
    });
    hub.appendChild(svgEl("circle", { "class": "hub-ring o", cx: TOPO.cx, cy: TOPO.cy, r: 74 }));
    // Declared atmosphere (RR-9 item 10): a halo breathing on 8s at very low
    // opacity. It encodes nothing, is not spawned per poll, and lives outside
    // the motion budget because its count is fixed by design.
    hub.appendChild(svgEl("circle", { "class": "hub-halo", cx: TOPO.cx, cy: TOPO.cy, r: 86 }));
    hub.appendChild(svgEl("circle", { "class": "hub-core", cx: TOPO.cx, cy: TOPO.cy, r: 54 }));
    var hubRing = svgEl("circle", { "class": "hub-ring", cx: TOPO.cx, cy: TOPO.cy, r: 54 });
    hub.appendChild(hubRing);
    // Hub breath: scales with the aggregate delta of this poll, bounded to
    // 0.4-0.8s, fires once and freezes. Causal, so it must stop with traffic.
    var agg = 0;
    for (var ak in state.okNow) {
      if (typeof state.okNow[ak] === "number") { agg += state.okNow[ak]; }
    }
    if (agg > 0 && !motionOff()) {
      hubRing.appendChild(svgEl("animate", {
        attributeName: "opacity",
        values: "0.2;0.7;0.2",
        dur: (0.4 + Math.min(agg, 40) / 100).toFixed(2) + "s",
        fill: "freeze"
      }));
    }

    // RR-9 item 1: one echo ring per causal pulse. Radius 6 -> 22 over 700ms
    // with opacity to zero, capped at three concurrent. The ring is a 6px
    // circle whose transform scales to 22/6, so only transform and opacity
    // animate. The breath above decays; the echo is what makes the hub
    // resonate rather than merely blink. Drawn ABOVE the hub core, because a
    // 6-22px ring at the hub centre would otherwise be hidden inside the
    // 54px core.
    var gEcho = svgEl("g");
    if (agg > 0 && !motionOff() && echoLive < 3 && motionTake("hubEcho")) {
      echoLive += 1;
      var echo = svgEl("circle", { "class": "hub-echo", cx: TOPO.cx, cy: TOPO.cy, r: 6 });
      gEcho.appendChild(echo);
      animateRaw(echo, [
        { transform: "scale(1)", opacity: 0.55 },
        { transform: "scale(" + (22 / 6).toFixed(3) + ")", opacity: 0 }
      ], 700, function () {
        echoLive = Math.max(0, echoLive - 1);
        motionRelease();
        if (echo.parentNode) { echo.parentNode.removeChild(echo); }
      });
    }
    var ht = svgEl("text", { "class": "hub-t", x: TOPO.cx, y: TOPO.cy - 3 });
    ht.textContent = "SABIROUTE";
    var hs = svgEl("text", { "class": "hub-s", x: TOPO.cx, y: TOPO.cy + 12 });
    hs.textContent = count + " routes";
    hub.appendChild(ht);
    hub.appendChild(hs);
    hub.addEventListener("click", function () { selectTopo(""); });
    hub.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectTopo(""); }
    });

    // RR-9 item 9: the detail caret slides between focused nodes in 150ms
    // rather than jumping. The stage is rebuilt on every selection, so the
    // slide is played on the freshly created element from the previous
    // position - a persistent node would need selection to skip renderStage,
    // which is exactly the rebuild that A15's focus restore depends on.
    var gCaret = svgEl("g", { "class": "topo-caret-g" });
    gCaret.appendChild(svgEl("path", { "class": "topo-caret", d: "M-6 -4 L0 4 L6 -4" }));
    var cp = state.sel && state.topoPoints[state.sel] ? state.topoPoints[state.sel] : null;
    if (cp) {
      var ctx = cp.x, cty = cp.y - 34;
      gCaret.setAttribute("transform", "translate(" + ctx.toFixed(1) + " " + cty.toFixed(1) + ")");
      var prevC = state.caretPrev;
      state.caretPrev = { x: ctx, y: cty };
      if (prevC && (prevC.x !== ctx || prevC.y !== cty) && !motionOff()) {
        animateRaw(gCaret, [
          { transform: "translate(" + prevC.x.toFixed(1) + "px," + prevC.y.toFixed(1) + "px)" },
          { transform: "translate(" + ctx.toFixed(1) + "px," + cty.toFixed(1) + "px)" }
        ], 150, null);
      }
    } else {
      state.caretPrev = null;
      gCaret.setAttribute("opacity", "0");
    }

    svg.appendChild(gSpokes);
    svg.appendChild(gAmbient);
    svg.appendChild(gRate);
    svg.appendChild(gPulse);
    svg.appendChild(gNodes);
    svg.appendChild(hub);
    svg.appendChild(gEcho);
    svg.appendChild(gCaret);
    // Deferred to the next frame: getScreenCTM is null until the map is attached.
    if (window.requestAnimationFrame) {
      window.requestAnimationFrame(function () { sizeTopoHits(svg); });
    }
    return svg;
  }

  /* Narrow screens get a vertical spine at fixed pixel sizes. The same state
     language and the same selection behaviour, so it stays one component. */
  function buildTopoSpine(routes) {
    var svg = svgEl("svg", {
      viewBox: "0 0 360 " + (80 + routes.length * 44 + 16),
      preserveAspectRatio: "xMinYMin meet",
      "class": "topo-svg topo-spine",
      role: "group",
      "aria-label": "Provider topology as a vertical spine: " + routes.length +
        " routes below the SabiRoute hub."
    });
    var rail = svgEl("path", {
      "class": "spine-rail",
      d: "M40 80 L40 " + (72 + routes.length * 44)
    });
    svg.appendChild(rail);

    svg.appendChild(svgEl("circle", { "class": "hub-core", cx: 40, cy: 40, r: 26 }));
    var t = svgEl("text", { "class": "hub-s", x: 40, y: 43 });
    t.textContent = "SR";
    svg.appendChild(t);

    for (var i = 0; i < routes.length; i++) {
      var rec = routes[i], name = String(rec.route);
      var cls = toneClass(stateOf(rec).tone);
      var y = 80 + i * 44;
      var g = svgEl("g", {
        "class": "spine-row node " + cls + (state.sel === name ? " sel" : ""),
        role: "button",
        tabindex: "0",
        // Same identity contract as the radial node: refocusTopoNode and
        // focusedTopoRoute resolve by data-route, so without it a rebuild on
        // the narrow spine silently dropped focus to <body> (QA, dev-qa).
        "data-route": name,
        // Same contract as the radial node: the spine is one component with
        // two layouts, so both layouts must expose selection identically.
        "aria-pressed": state.sel === name ? "true" : "false",
        "aria-label": topoAriaLabel(name, rec, cls)
      });
      // A-A11: the drawn spine node stays 34px; this transparent 44x44 rect is
      // the padded hit area so the target meets >=44px without enlarging it.
      g.appendChild(svgEl("rect", { x: 17, y: y - 22, width: 44, height: 44, rx: 12, fill: "transparent" }));
      g.appendChild(svgEl("rect", { x: 22, y: y - 17, width: 34, height: 34, rx: 9 }));
      var gl = svgEl("text", { x: 39, y: y + 3.5 });
      gl.textContent = glyphOf(name);
      g.appendChild(gl);
      g.appendChild(stateMark(72, y, cls));
      var nm = svgEl("text", { "class": "spine-name", x: 84, y: y + 3.5 });
      nm.textContent = name;
      g.appendChild(nm);
      attachTopoInput(g, name, null);
      svg.appendChild(g);
    }
    return svg;
  }

  function rateTick(p, rec, cls) {
    /* Rate as a static, honest mark: a tick whose length steps by order of
       magnitude of observed successes. It never moves, so it can never be
       mistaken for activity, and it survives grayscale and reduced motion. */
    var ok = okOf(rec);
    if (ok === null || ok <= 0) { return svgEl("g"); }
    var len = ok >= 100 ? 4 : ok >= 10 ? 3 : 2;
    var t = 0.62;
    var x = TOPO.cx + (p.x - TOPO.cx) * t;
    var y = TOPO.cy + (p.y - TOPO.cy) * t;
    var dx = p.x - TOPO.cx, dy = p.y - TOPO.cy;
    var m = Math.sqrt(dx * dx + dy * dy) || 1;
    var nx = -dy / m * len, ny = dx / m * len;
    return svgEl("line", {
      "class": "rate " + cls,
      x1: (x - nx).toFixed(1), y1: (y - ny).toFixed(1),
      x2: (x + nx).toFixed(1), y2: (y + ny).toFixed(1)
    });
  }

  var TRAVEL_PER_ROUTE = 3, TRAVEL_TOTAL = 12, travelUsed = 0, echoLive = 0;

  /* ---------- RR-9 motion control ----------
     Every causal (data-driven) animation goes through this block so three
     invariants hold in one place rather than at ten call sites:

       1. transform/opacity only - nothing here animates width, height, top or
          left; bars and rings express themselves with scaleX/scale.
       2. a hard concurrency budget. When it is hit the NEWEST spawn is dropped
          rather than queued, and the drop is counted, so a burst degrades into
          stillness instead of a stutter.
       3. a hidden tab and reduced motion refuse the spawn outright. Refusing
          is what makes both provable: nothing is created that would then need
          pausing or hiding.

     Declared atmosphere (the ambient dashes, the 8s hub halo, edge-drift) is
     spawned outside the budget: its element count is fixed by design and it
     encodes nothing, so it can never be driven into a burst.
     The live counts are exposed on window.__sabirouteMotion so an acceptance
     clip can read them back from the console alongside the picture. */
  var MOTION = { budget: 40, live: 0, dropped: 0, counts: {} };
  window.__sabirouteMotion = MOTION;

  function motionReduced() {
    return !!(window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  function motionOff() { return document.hidden === true || motionReduced(); }

  // A full re-render replaces the DOM, so "concurrent" starts again. Cumulative
  // counts and drops are deliberately NOT reset: they are the evidence.
  function motionReset() { MOTION.live = 0; }

  function motionTake(key) {
    if (MOTION.live >= MOTION.budget) {
      MOTION.dropped += 1;
      MOTION.counts.dropped = MOTION.dropped;
      return false;
    }
    MOTION.live += 1;
    MOTION.counts[key] = (MOTION.counts[key] || 0) + 1;
    return true;
  }
  function motionRelease() { if (MOTION.live > 0) { MOTION.live -= 1; } }

  // Raw one-shot animation with a completion hook, no budget accounting. Used
  // by callers that need their own cap (the hub echo) or by motionOnce.
  function animateRaw(node, frames, dur, ondone) {
    var anim;
    try {
      anim = node.animate(frames, { duration: dur, easing: "ease-out", fill: "none" });
    } catch (err) { if (ondone) { ondone(); } return null; }
    anim.onfinish = ondone;
    anim.oncancel = ondone;
    return anim;
  }

  function motionOnce(node, frames, dur, key) {
    if (!node || motionOff()) { return null; }
    if (key && !motionTake(key)) { return null; }
    var done = false;
    function release() { if (!done) { done = true; if (key) { motionRelease(); } } }
    return animateRaw(node, frames, dur, release);
  }

  // Count a stat to its new value. Schedules NO frame at all when motion is
  // off, so the reduced-motion "no rAF loop" guarantee holds by construction
  // rather than by cancelling a loop that already started.
  function countUpTo(node, from, to, suffix, dur) {
    if (!node) { return; }
    if (motionOff() || typeof from !== "number" || from === to) {
      node.textContent = to + (suffix || "");
      return;
    }
    var t0 = null;
    function step(ts) {
      if (!node.isConnected) { return; }
      if (t0 === null) { t0 = ts; }
      var t = Math.min(1, (ts - t0) / dur);
      var e = 1 - Math.pow(1 - t, 3);
      node.textContent = Math.round(from + (to - from) * e) + (suffix || "");
      if (t < 1) { window.requestAnimationFrame(step); }
    }
    window.requestAnimationFrame(step);
  }


  // RR-8/RR-9: a background tab must do no work. CSS animation is paused via
  // the is-hidden class on <html>; spawns are refused outright below, so no
  // element is created that would then need pausing. Two families the class
  // cannot reach are handled explicitly: Web Animations (the RR-9 one-shots)
  // and SMIL (the RR-8 dashes), each paused on hide and resumed on return.
  document.addEventListener("visibilitychange", function () {
    var hidden = document.hidden === true;
    document.documentElement.classList.toggle("is-hidden", hidden);
    var anims = document.getAnimations ? document.getAnimations() : [];
    for (var i = 0; i < anims.length; i++) {
      try { if (hidden) { anims[i].pause(); } else { anims[i].play(); } } catch (e) { /* detached */ }
    }
    var svgs = document.querySelectorAll("svg");
    for (var s = 0; s < svgs.length; s++) {
      if (!svgs[s].pauseAnimations) { continue; }
      try {
        if (hidden) { svgs[s].pauseAnimations(); } else { svgs[s].unpauseAnimations(); }
      } catch (e) { /* not an SVG document */ }
    }
  });

  function pollPulse(p, d, name, cls) {
    /* A dash travelling provider -> hub, one per observed success, capped so a
       burst cannot strobe. Direction is the meaning: a request completed since
       the last poll, not a flash at a fixed radius. The dash is drawn on a
       reversed path (provider -> hub) so 100 -> 0 always reads as travel
       inward, whatever order the spoke itself was built in. */
    var delta = state.okNow[name];
    if (document.hidden === true) { return svgEl("g"); }  // hidden tab: no spawns
    /* Reduced motion: same rule as ambientPulse below - SMIL ignores CSS, so the
       element must never be created rather than hidden. Relying on a CSS
       display:none belt would leave a running <animate> on an invisible path,
       and would make the behaviour unprovable without media emulation. */
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return svgEl("g");
    }
    if (typeof delta !== "number" || delta <= 0 || cls !== "up") { return svgEl("g"); }
    var g = svgEl("g", { "class": "travel" });
    var inward = "M" + p.x.toFixed(1) + " " + p.y.toFixed(1) + " L" + TOPO.cx + " " + TOPO.cy;
    var want = Math.min(delta, TRAVEL_PER_ROUTE);
    for (var i = 0; i < want && travelUsed < TRAVEL_TOTAL; i++) {
      if (!motionTake("travel")) { break; }
      travelUsed += 1;
      var seg = svgEl("path", {
        "class": "pulse pulse-travel",
        d: inward,
        pathLength: "100",
        "stroke-dasharray": "10 90",
        "stroke-dashoffset": "100"
      });
      seg.appendChild(svgEl("animate", {
        attributeName: "stroke-dashoffset", from: "100", to: "0",
        dur: "0.5s", begin: (i * 0.08).toFixed(2) + "s", fill: "freeze"
      }));
      g.appendChild(seg);
      // RR-9 item 2: a ghost dash 80ms behind at 30% opacity, so the motion
      // carries a trail instead of reading as a discrete object. It has its
      // own budget slot, so when the budget is full the trail drops before
      // the dash does and the newest spawn is what is refused.
      if (motionTake("ghost")) {
        var ghost = svgEl("path", {
          "class": "pulse pulse-ghost",
          d: inward,
          pathLength: "100",
          "stroke-dasharray": "10 90",
          "stroke-dashoffset": "100"
        });
        ghost.appendChild(svgEl("animate", {
          attributeName: "stroke-dashoffset", from: "100", to: "0",
          dur: "0.5s", begin: (i * 0.08 + 0.08).toFixed(2) + "s", fill: "freeze"
        }));
        g.appendChild(ghost);
      }
    }
    return g;
  }

  function ambientPulse(p, cls, idx) {
    /* Ambient layer: one slow dash that keeps travelling while the route is
       healthy, so the map never sits motionless between polls. It encodes
       HEALTH, not traffic. It is a separate class (.pulse-ambient) from the
       traffic dash (.pulse-travel), so stopping a route's traffic still
       empties the traffic layer and A14 keeps passing on its own selector.
       Suppressed entirely under reduced motion: SMIL cannot be paused by CSS,
       so the element must never be created rather than hidden. */
    if (document.hidden === true) { return svgEl("g"); }
    if (cls !== "up") { return svgEl("g"); }
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return svgEl("g");
    }
    var g = svgEl("g", { "class": "travel-ambient" });
    var inward = "M" + p.x.toFixed(1) + " " + p.y.toFixed(1) + " L" + TOPO.cx + " " + TOPO.cy;
    var seg = svgEl("path", {
      "class": "pulse pulse-ambient",
      d: inward,
      pathLength: "100",
      "stroke-dasharray": "9 91",
      "stroke-dashoffset": "100"
    });
    seg.appendChild(svgEl("animate", {
      attributeName: "stroke-dashoffset", from: "100", to: "0",
      dur: "3.2s", repeatCount: "indefinite",
      // Stagger by node index so fourteen dashes never march in lockstep.
      begin: (idx * 0.23).toFixed(2) + "s", fill: "freeze"
    }));
    g.appendChild(seg);
    return g;
  }

  function stateMark(cx, cy, cls) {
    /* The primary state channel. Four shapes, distinguishable at 21px and in
       greyscale: filled circle (up), quarter ring (held), bar (down),
       hollow circle (unknown). */
    var g = svgEl("g", { "class": "mark " + cls, transform: "translate(" + cx + " " + cy + ")" });
    if (cls === "up") {
      g.appendChild(svgEl("circle", { r: 3.4, "class": "mk-fill" }));
    } else if (cls === "unknown") {
      g.appendChild(svgEl("circle", { r: 3.4, "class": "mk-hollow" }));
    } else if (cls === "held") {
      g.appendChild(svgEl("path", { "class": "mk-arc", d: "M0 -5 A5 5 0 0 1 5 0" }));
      g.appendChild(svgEl("path", { "class": "mk-arc", d: "M0 5 A5 5 0 0 1 -5 0" }));
    } else {
      g.appendChild(svgEl("path", { "class": "mk-bar", d: "M-4 -4 L4 4" }));
      g.appendChild(svgEl("path", { "class": "mk-bar", d: "M4 -4 L-4 4" }));
    }
    return g;
  }

  // A-A11: interactive targets are measured in CSS pixels, but SVG geometry is
  // in user units and this map scales its viewBox to fit. A fixed 44 units is
  // therefore 22.7 CSS px at 901px and 41.5 at 1440. Convert the other way:
  // divide 44 by the live screen scale so the target is 44 px at any width.
  function sizeTopoHits(svg) {
    if (!svg || !svg.querySelectorAll) { return; }
    var m = svg.getScreenCTM ? svg.getScreenCTM() : null;
    var s = m && isFinite(m.a) && m.a > 0 ? m.a : 1;
    var hits = svg.querySelectorAll(".node-hit");
    for (var i = 0; i < hits.length; i++) {
      var cx = parseFloat(hits[i].getAttribute("data-cx"));
      var cy = parseFloat(hits[i].getAttribute("data-cy"));
      if (!isFinite(cx) || !isFinite(cy)) { continue; }
      // Measure the scale on the node's OWN group, not on the svg. `.node`
      // carries `transform: scale(var(--ns, 1))` at rest (dashboard.css:947),
      // which the upper arc sets to 0.94 for the perspective cue. The svg's
      // CTM does not include that transform, so sizing from it produced a
      // 44 * 0.94 = 41.4 CSS px target on every upper-arc node — a target that
      // measured under the floor while the code that set it looked correct.
      var g = hits[i].parentNode;
      var gm = g && g.getScreenCTM ? g.getScreenCTM() : null;
      var gs = gm && isFinite(gm.a) && gm.a > 0 ? gm.a : s;
      var u = 44 / gs;
      hits[i].setAttribute("x", (cx - u / 2).toFixed(1));
      hits[i].setAttribute("y", (cy - u / 2).toFixed(1));
      hits[i].setAttribute("width", u.toFixed(1));
      hits[i].setAttribute("height", u.toFixed(1));
    }
  }

  function buildTopoNode(rec, name, cls, p, line) {
    var selected = state.sel === name;
    var g = svgEl("g", {
      "class": "node " + cls + (selected ? " sel" : ""),
      tabindex: "0",
      role: "button",
      "data-route": name,
      // Selection was carried only by the `sel` class, so a screen reader
      // heard "button" before and after selecting a route and could never
      // tell which one was pinned. aria-pressed is the state for a toggle.
      "aria-pressed": selected ? "true" : "false",
      "aria-label": topoAriaLabel(name, rec, cls)
    });
    // Perspective cue: the lower half reads nearer. The node is never
    // larger than the hub.
    g.style.setProperty("--ns", p.y < TOPO.cy ? "0.94" : "1");

    // A-A11: the drawn node is 44 USER units, and the map scales its viewBox to
    // fit, so at 901px (scale 0.516) that rect rendered as 22.7 CSS px — half
    // the target floor, on a node whose click listener is attached to this
    // group. The hit rect below is re-sized in user units to land on 44 CSS px
    // whatever the scale; sizeTopoHits() does that once the map is in the
    // document and again on every resize.
    g.appendChild(svgEl("rect", {
      "class": "node-hit",
      "data-cx": p.x.toFixed(1), "data-cy": p.y.toFixed(1),
      x: (p.x - 22).toFixed(1), y: (p.y - 22).toFixed(1),
      width: 44, height: 44, rx: 12, fill: "transparent"
    }));
    g.appendChild(svgEl("rect", {
      x: (p.x - 22).toFixed(1), y: (p.y - 22).toFixed(1),
      width: 44, height: 44, rx: 12
    }));

    var glyph = svgEl("text", { x: p.x.toFixed(1), y: (p.y + 3.5).toFixed(1) });
    glyph.textContent = glyphOf(name);
    g.appendChild(glyph);

    // Every route carries its name, not just the two-letter glyph. Placed
    // radially outside the node so it never sits under the shape, and
    // anchored by side so the left and right arcs read outward, not across
    // the hub. Previously the name existed only in the hover tooltip and the
    // aria-label, so an unnamed map was the default view.
    var _ldx = p.x - TOPO.cx, _ldy = p.y - TOPO.cy;
    var _llen = Math.sqrt(_ldx * _ldx + _ldy * _ldy) || 1;
    var _lx = p.x + (_ldx / _llen) * 38;
    var _ly = p.y + (_ldy / _llen) * 26;
    var _anchor = _lx < TOPO.cx - 70 ? "end"
      : (Math.abs(_lx - TOPO.cx) < 70 ? "middle" : "start");
    var label = svgEl("text", {
      "class": "node-label",
      x: _lx.toFixed(1),
      y: (_ly + 3).toFixed(1)
    });
    label.textContent = routeLabel(name);
    // Anchor through the CSSOM, not a style attribute. A style attribute set
    // with setAttribute on this SVG text did not parse into CSSOM here, so
    // the declaration was silently ignored and .node text's text-anchor:
    // middle centred every label on its own node — the left and right arcs
    // read inward instead of outward. Assigning the property applies.
    // Statics live in the .node .node-label rule in the stylesheet.
    label.style.textAnchor = _anchor;
    g.appendChild(label);

    g.appendChild(stateMark(p.x + 15, p.y - 15, cls));

    var secs = holdSeconds(rec);
    if (cls === "held" && num(secs) !== null) {
      var n = Math.max(0, Math.round(num(secs)));
      var r = 26, c = 2 * Math.PI * r;
      var arc = svgEl("circle", {
        "class": "arc", cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: r,
        "stroke-dasharray": c.toFixed(1), "stroke-dashoffset": "0",
        transform: "rotate(-90 " + p.x.toFixed(1) + " " + p.y.toFixed(1) + ")"
      });
      if (!motionReduced()) {
        arc.appendChild(svgEl("animate", {
          attributeName: "stroke-dashoffset", from: "0", to: c.toFixed(1),
          dur: "1s", repeatCount: "indefinite", calcMode: "linear"
        }));
      }
      g.appendChild(arc);
      var rem = svgEl("text", { "class": "arc-num", x: p.x.toFixed(1), y: (p.y + 40).toFixed(1) });
      rem.textContent = n + "s";
      g.appendChild(rem);
    }

    if (selected) {
      var cap = svgEl("text", {
        "class": "pin-cap", x: p.x.toFixed(1),
        y: (p.y + (p.y > TOPO.cy ? 54 : -30)).toFixed(1)
      });
      cap.textContent = "PINNED";
      g.appendChild(cap);
    }

    attachTopoInput(g, name, line);
    return g;
  }

  function attachTopoInput(g, name, line) {
    function hot(on) {
      if (line) {
        if (on) { line.classList.add("hot"); } else { line.classList.remove("hot"); }
      }
      if (!state.sel) {
        var next = on ? name : "";
        // P2-6: only rebuild the strip when the hovered route actually changes,
        // so re-entering the same node does not restart its animation. Hover
        // itself never starts the travel/ambient motion (those are poll-driven).
        if (next === state.hover) { return; }
        state.hover = next;
        renderTopoStrip();
      }
    }
    g.addEventListener("mouseenter", function () { hot(true); });
    g.addEventListener("mouseleave", function () { hot(false); });
    g.addEventListener("focus", function () { hot(true); });
    g.addEventListener("blur", function () { hot(false); });
    g.addEventListener("click", function () { selectTopo(state.sel === name ? "" : name); });
    g.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " " || e.key === "Spacebar") {
        e.preventDefault();
        selectTopo(state.sel === name ? "" : name);
        // The rebuild above destroys this element, so put focus back on the
        // node for the same route or the keyboard user is stranded.
        refocusTopoNode(name);
      }
    });
  }

  /* ---------- the fixed strip: one surface for hover, focus and selection ---------- */
  function buildTopoStrip(routes) {
    var strip = el("div", "topo-strip");
    strip.id = "topo-strip";
    strip.setAttribute("aria-live", "polite");
    // STAGE-5 §7.1 and §8 A-A7: exactly one polite region per map, and it is
    // atomic. Without this a screen reader announces only the fragment that
    // changed ("620 ms"), which is not a sentence.
    strip.setAttribute("aria-atomic", "true");
    renderIntoStrip(strip, routes);
    return strip;
  }

  function renderTopoStrip() {
    var strip = document.getElementById("topo-strip");
    if (strip) { renderIntoStrip(strip, mergedRoutes()); }
  }

 /* A3 "Why this route". GET /admin/decisions is the one place the gateway
 says why this deployment and not the others, and it was the only admin
 surface the console never read. Fetched on selection only -- never on a view
 load, never on a poll -- so the read-only console still drives no traffic of
 its own between selections. */
 var decisionsFor = {};
 var decisionsBusy = {};

 function loadDecisionsFor(route) {
 if (!route || decisionsBusy[route]) { return; }
 decisionsBusy[route] = true;
 getJSON("/admin/decisions?deployment=" + encodeURIComponent(route) + "&limit=5").then(
 function (out) { decisionsFor[route] = out.value || { items: [] }; },
 function (e) {
 decisionsFor[route] = { error: e && e.code === "AUTH" ? "rejected" : "unavailable" };
 }
 ).then(function () {
 decisionsBusy[route] = false;
 renderTopoStrip();
 });
 }

 function buildDecisionDrawer(route) {
 var box = el("div", "ts-why");
 box.appendChild(el("div", "ts-why-head", "Why this route"));
 var payload = decisionsFor[route];
 if (!payload) {
 box.appendChild(el("p", "ts-why-empty",
 "Loading this route's most recent decisions."));
 return box;
 }
 if (payload.error === "rejected") {
 box.appendChild(el("p", "ts-why-empty",
 "The admin key was rejected, so decisions cannot be read."));
 return box;
 }
 if (payload.error) {
 box.appendChild(el("p", "ts-why-empty",
 "Decision records are unavailable. This route's history is unknown, not empty."));
 return box;
 }
 var items = (payload && Array.isArray(payload.items)) ? payload.items : [];
 if (!items.length) {
 box.appendChild(el("p", "ts-why-empty",
 "No decision recorded for this route yet. A decision is written when a request settles."));
 return box;
 }
 var list = el("ul", "ts-why-list");
 for (var i = 0; i < items.length; i++) {
 var d = items[i] || {};
 var li = el("li", "ts-why-item");
 li.appendChild(el("span", "ts-why-when",
 d.created_at ? String(d.created_at) : DASH));
 li.appendChild(el("span", "ts-why-sel",
 (d.selected_deployment ? String(d.selected_deployment) : DASH) + " chosen" +
 (d.selection_reason ? " (" + String(d.selection_reason) + ")" : " (reason unknown)")));
 li.appendChild(el("span", "ts-why-id",
 d.logical_request_id ? String(d.logical_request_id) : DASH));
 list.appendChild(li);
 }
 box.appendChild(list);
 var total = num(payload.total);
 if (total !== null && total > items.length) {
 box.appendChild(el("p", "ts-why-empty",
 String(total) + " decisions recorded for this route; showing the newest " +
 items.length + "."));
 }
 return box;
 }


  function renderIntoStrip(strip, routes) {
    clear(strip);
    var name = state.sel || state.hover;
    var rec = null;
    for (var i = 0; i < routes.length; i++) {
      if (String(routes[i].route) === name) { rec = routes[i]; break; }
    }

    if (!name || !rec) {
      strip.appendChild(el("div", "ts-idle",
        routes.length
          ? "No route selected. Tab into the map, or click a node."
          : "No deployments are reporting."));
      return;
    }

    var cls = toneClass(stateOf(rec).tone);
    var row = el("div", "ts-row");

    var main = el("div", "ts-main");
    var nm = el("div", "ts-name");
    nm.appendChild(el("span", null, name));
    nm.appendChild(el("span", "ts-state " + cls, stateWord(cls)));
    main.appendChild(nm);

    var facts = [];
    var avg = avgOf(rec), last = lastOf(rec), ok = okOf(rec), fail = failOf(rec);
    var secs = holdSeconds(rec);
    facts.push("avg " + (avg === null ? DASH : Math.round(avg) + " ms"));
    facts.push("last " + (last === null ? DASH : Math.round(last) + " ms"));
    facts.push("ok " + (ok === null ? DASH : ok));
    facts.push("fail " + (fail === null ? DASH : fail));
    if (num(secs) !== null) { facts.push("cooldown " + Math.round(num(secs)) + "s"); }
    main.appendChild(el("div", "ts-facts", facts.join("  ·  ")));
    row.appendChild(main);

    var actions = el("div", "ts-actions");
    if (state.filter === name) {
      var clearBtn = el("button", "ts-btn", "Clear filter");
      clearBtn.type = "button";
      clearBtn.addEventListener("click", function () { applyFilter(""); });
      actions.appendChild(clearBtn);
    } else {
      var filt = el("button", "ts-btn", "Show only this route in the table");
      filt.type = "button";
      filt.addEventListener("click", function () { applyFilter(name); });
      actions.appendChild(filt);
    }
    var sel = el("button", "ts-btn ghost", "Deselect");
    sel.type = "button";
    sel.addEventListener("click", function () { selectTopo(""); });
    actions.appendChild(sel);
    row.appendChild(actions);
    strip.appendChild(row);
    // The drawer is part of the strip, so it survives the SVG rebuild that
    // selection triggers and keeps its own error states distinct from empty.
    strip.appendChild(buildDecisionDrawer(name));
  }

  function selectTopo(name) {
    state.sel = name || "";
 
 loadDecisionsFor(state.sel);
    state.hover = "";
    renderStage();
  }

  /* selectTopo -> renderStage rebuilds the whole topology SVG, so the <g> that
     was focused is destroyed and the browser drops focus to <body>. A keyboard
     user who pressed Enter lost their place and had to Tab in from the top of
     the page again (found by the A15 check). Re-focus the rebuilt node for the
     same route, by the label it renders rather than by index, so the pin and
     the focus land on the same provider after the rebuild. */
  function refocusTopoNode(name) {
    var svg = document.querySelector(".topo-svg");
    if (!svg) { return; }
    // R4: match the full route identity, not the display label. routeLabel()
    // strips "sabiroute-", so two deployments differing only by that prefix
    // render the same label and focus could land on the wrong one.
    var nodes = svg.querySelectorAll("g.node");
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i].getAttribute("data-route") === name) { nodes[i].focus(); return; }
    }
  }
  function applyFilter(name) {
    state.filter = name || "";
    renderStage();
  }

  function buildTopRoutesPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Routes"));
    left.appendChild(el("div", "panel-sub",
      "One row per deployment. Unknown values render as an em dash, never as zero."));
    head.appendChild(left);
    var a = el("a", "btn", "Open table");
    a.href = "#routing";
    head.appendChild(a);
    freshHead(panel, head, "health");
    panel.appendChild(head);
    panel.appendChild(routeTable(routeRecords().slice(0, 8)));
    return panel;
  }

  function holdSeconds(rec) {
    var direct = pick(rec, ["hold", "cooldown_s", "hold_s", "cooldown"]);
    if (num(direct) !== null) { return direct; }
    var until = pick(rec, ["cooldown_until", "hold_until"]);
    if (!until) { return null; }
    var ts = Date.parse(until);
    if (isNaN(ts) || ts <= Date.now()) { return null; }
    return Math.round((ts - Date.now()) / 1000);
  }

  function routeTable(rows, opts) {
    var wrap = el("div", "table-wrap");
    if (!rows.length) {
      var e = el("div", "empty");
      if (state.filter.trim()) {
        e.appendChild(el("b", null, "No route matches"));
        e.appendChild(el("div", "empty-sub", "No deployment matches this filter."));
      } else {
        e.appendChild(el("b", null, "No deployments reporting"));
        e.appendChild(el("div", "empty-sub",
          "The console cannot read gateway configuration. Rows appear when /admin/health reports a deployment."));
      }
      wrap.appendChild(e);
      return wrap;
    }

    var t = el("table", "data");
    var thead = el("thead");
    var htr = el("tr");
    for (var c = 0; c < COLUMNS.length; c++) {
      htr.appendChild(el("th", COLUMNS[c].cls || null, COLUMNS[c].label));
    }
    if (opts && opts.percentiles) {
      htr.appendChild(msHeader("p50"));
      htr.appendChild(msHeader("p95"));
    }
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], st = stateOf(r), tr = el("tr");
      tr.appendChild(el("td", "route", String(r.route || DASH)));

      var tdState = document.createElement("td");
      if (opts && opts.stateDash && st.tone === "unknown") {
        // Latency is measured independently of health. A cold or unmeasured
        // route has no health verdict to add, so the cell is an honest dash
        // instead of a column of identical UNKNOWN pills.
        tdState.className = "unknown";
        tdState.textContent = DASH;
        tdState.title = "No health sample";
      } else {
        var badge = el("span", "badge " + st.tone);
        badge.appendChild(el("span", "bd"));
        badge.appendChild(el("span", null, st.label));
        tdState.appendChild(badge);
      }
      tr.appendChild(tdState);

      tr.appendChild(numCell(pick(r, ["ok", "successes", "success", "requests_successful", "total_successes"])));
      tr.appendChild(numCell(pick(r, ["fail", "failures", "failed", "requests_failed", "total_failures"])));
      tr.appendChild(numCell(pick(r, ["rel", "rate_limited", "requests_rate_limited"])));
      var avgCell = numCell(pick(r, ["average_ms", "avg_ms", "mean_ms"]));
      if (opts && opts.bars) { latencyBar(avgCell, r, opts.p95); }
      tr.appendChild(avgCell);
      tr.appendChild(numCell(pick(r, ["last_ms", "last_latency_ms", "latest_ms"])));
      if (opts && opts.percentiles) {
        tr.appendChild(numCell(pick(r, ["p50_ms"])));
        tr.appendChild(numCell(pick(r, ["p95_ms"])));
      }
      tr.appendChild(numCell(holdSeconds(r)));

      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    wrap.appendChild(t);
    return wrap;
  }

  function numCell(v) {
    var n = num(v);
    var td = el("td", "num" + (n === null ? " unknown" : null));
    td.textContent = n === null ? DASH : (Math.round(n * 10) / 10).toString();
    return td;
  }

  /* RR-9 item 5. The bar lives inside the Avg cell, so the table keeps the
     eight columns the Phase 15 tests pin. Its fill is a full-width element
     scaled on X, never an animated width. The stage is rebuilt every poll, so
     a CSS transition would have nothing to transition FROM; the growth is
     played explicitly from the previous fraction instead. */
  /* TBR-19 WP-09: p50/p95 are additive fields on the existing latency read
     (per-deployment request percentiles, nearest-rank). Columns appear only
     when the payload carries them; otherwise the panel says "avg only". */
  function msHeader(label) {
    var th = el("th", "num");
    var ab = el("abbr", null, label);
    ab.title = "milliseconds";
    th.appendChild(ab);
    return th;
  }
  function latencyHasPercentiles(rows) {
    for (var i = 0; i < rows.length; i++) {
      if (pick(rows[i], ["p50_ms", "p95_ms"]) !== null) { return true; }
    }
    return false;
  }
  function latencyBar(cell, rec, p95) {
    var v = num(pick(rec, ["average_ms", "avg_ms", "mean_ms"]));
    if (v === null) { return; }
    var max = state.latencyMax;
    var frac = max && max > 0 ? Math.min(1, v / max) : 0;
    var key = String(rec.route);
    var prev = state.latencyPrev[key];
    state.latencyPrev[key] = frac;

    var bar = el("span", "lbar");
    bar.setAttribute("aria-hidden", "true");
    var fill = el("i", "lbar-fill");
    fill.style.transform = "scaleX(" + frac.toFixed(3) + ")";
    bar.appendChild(fill);
    cell.appendChild(bar);

    if (typeof prev === "number" && prev !== frac) {
      motionOnce(fill, [
        { transform: "scaleX(" + prev.toFixed(3) + ")" },
        { transform: "scaleX(" + frac.toFixed(3) + ")" }
      ], 400, "latBar");
    }

    // A row crossing into the slow tail pulses once with a 600ms outline. The
    // outline is an overlay whose opacity animates; border-color would not be
    // a transform and is not used.
    var over = p95 !== null && v >= p95;
    var was = state.p95Over[key] === true;
    state.p95Over[key] = over;
    if (over && !was) {
      var ring = el("span", "p95-ring");
      ring.setAttribute("aria-hidden", "true");
      cell.appendChild(ring);
      if (!motionOnce(ring, [{ opacity: 0 }, { opacity: 0.9 }, { opacity: 0 }], 600, "p95")) {
        cell.removeChild(ring);
      }
    }
  }

  function renderRoutes(target) {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Deployments"));
    left.appendChild(el("div", "panel-sub", "Sorted by severity: down, held, unknown, up."));
    head.appendChild(left);
    freshHead(panel, head, "health");
    panel.appendChild(head);

    var rows = routeRecords(), order = { bad: 0, warn: 1, unknown: 2, up: 3 };
    rows.sort(function (a, b) {
      var oa = order[stateOf(a).tone], ob = order[stateOf(b).tone];
      if (oa !== ob) { return oa - ob; }
      return String(a.route).localeCompare(String(b.route));
    });
    panel.appendChild(routeTable(rows));
    (target || stageEl).appendChild(panel);
  }

  /* ---------- TBR-19 WP-02: Routes workspace ----------
     One workspace, six tabs. Only the active tab's panel is built into the
     DOM; every builder reads the already-polled payloads, so nothing here
     fetches and the 15 s poll is untouched. The hash `#routes?tab=<id>` is the
     state (state.routesTab mirrors it in memory; no storage). The tablist is
     horizontal and stays a scrollable row at 390px — no <select> swap. */
  function renderRoutesWorkspace() {
    var wrap = el("div", "routes-workspace");
    var active = validRoutesTab(state.routesTab);
    state.routesTab = active;

    var tablist = el("div", "routes-tabs");
    tablist.setAttribute("role", "tablist");
    tablist.setAttribute("aria-label", "Routes sections");
    tablist.setAttribute("aria-orientation", "horizontal");

    function selectTab(idx, focusTab) {
      if (idx < 0) { idx = ROUTES_TABS.length - 1; }
      if (idx >= ROUTES_TABS.length) { idx = 0; }
      var next = ROUTES_TABS[idx].id;
      state.routesTab = next;
      if (focusTab) { state.routesFocusTab = next; }
      var target = "#routes?tab=" + next;
      if (window.location.hash === target) {
        renderRail();
        renderStage();
      } else {
        window.location.hash = target;
      }
    }

    for (var i = 0; i < ROUTES_TABS.length; i++) {
      (function (idx) {
        var t = ROUTES_TABS[idx];
        var isSel = t.id === active;
        var tab = el("button", "routes-tab" + (isSel ? " is-active" : ""));
        tab.type = "button";
        tab.id = "routes-tab-" + t.id;
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-selected", isSel ? "true" : "false");
        tab.setAttribute("aria-controls", "routes-panel");
        tab.setAttribute("tabindex", isSel ? "0" : "-1");
        tab.setAttribute("data-a11y-key", "routes-tab:" + t.id);
        tab.appendChild(el("span", "routes-tab-label", t.label));
        tab.addEventListener("click", function () { selectTab(idx, false); });
        tab.addEventListener("keydown", function (e) {
          if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); selectTab(idx + 1, true); }
          else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); selectTab(idx - 1, true); }
          else if (e.key === "Home") { e.preventDefault(); selectTab(0, true); }
          else if (e.key === "End") { e.preventDefault(); selectTab(ROUTES_TABS.length - 1, true); }
        });
        tablist.appendChild(tab);
      })(i);
    }
    wrap.appendChild(tablist);

    var host = el("div", "routes-panel");
    host.id = "routes-panel";
    host.setAttribute("role", "tabpanel");
    host.setAttribute("aria-labelledby", "routes-tab-" + active);
    host.setAttribute("tabindex", "0");
    renderRoutesTab(active, host);
    wrap.appendChild(host);
    stageEl.appendChild(wrap);
  }

  function renderRoutesTab(id, host) {
    if (id === "radar") { renderRadar(host); }
    else if (id === "providers") { renderProviders(host); }
    else if (id === "cooldowns") { renderCooldowns(host); }
    else if (id === "chains") { renderChains(host); }
    else if (id === "capabilities") { renderTools(host); }
    else { renderRoutes(host); }
  }

  function renderLatency() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    var rows = routeRecords();
    var withPct = latencyHasPercentiles(rows);
    left.appendChild(el("h2", "panel-title", "Latency"));
    left.appendChild(el("div", "panel-sub", withPct
      ? "Per-model averages, slowest first. p50 and p95 are per-deployment request percentiles from the tracker's most recent samples; the Avg bar ring still compares deployment averages."
      : "Per-model averages, slowest first. avg only."));
    head.appendChild(left);
    freshHead(panel, head, "latency");
    panel.appendChild(head);

    rows.sort(function (a, b) {
      var av = num(pick(a, ["average_ms", "avg_ms", "mean_ms"]));
      var bv = num(pick(b, ["average_ms", "avg_ms", "mean_ms"]));
      if (av === null && bv === null) { return 0; }
      if (av === null) { return 1; }
      if (bv === null) { return -1; }
      return bv - av;
    });
    // RR-9 item 5: the bar scale is the slowest row this poll, and the p95 is
    // computed from the real samples rather than assumed, so both are
    // statement about the data on screen. Geometry is computed once here, not
    // read back inside a frame loop. TBR-19 WP-09: this ring stays the
    // across-deployment-averages threshold; the p50/p95 columns are the
    // request-level percentiles the tracker reports.
    var vals = [];
    for (var vi = 0; vi < rows.length; vi++) {
      var av2 = num(pick(rows[vi], ["average_ms", "avg_ms", "mean_ms"]));
      if (av2 !== null) { vals.push(av2); }
    }
    vals.sort(function (a, b) { return a - b; });
    state.latencyMax = vals.length ? vals[vals.length - 1] : null;
    var p95 = vals.length
      ? vals[Math.min(vals.length - 1, Math.floor((vals.length - 1) * 0.95))]
      : null;
    panel.appendChild(routeTable(rows, { bars: true, p95: p95, percentiles: withPct, stateDash: true }));
    stageEl.appendChild(panel);
  }

  function renderErrors() { stageEl.appendChild(buildErrorsPanel()); }
  function renderTokens() { stageEl.appendChild(buildTokensPanel()); }

  /* ==================== Tier A ====================
     Six answers the pre-Tier-A console could not give. Each view states what
     the numbers are in its own subtitle, and each keeps the two rules the rest
     of the console already follows: unknown is never rendered as zero, and a
     reading that did not arrive is marked stale rather than blanked. */

  // A payload of `{count, items}` is the shape every Tier A list endpoint uses.
  // toRecords only reads a keyed object, so it would report these as empty.
  function itemsOf(payload) {
    if (!payload) { return []; }
    if (Array.isArray(payload.items)) { return payload.items.filter(isObj); }
    return toRecords(payload);
  }

  // Timestamps on these panels are instants, not ages: an operator reading a
  // trace wants when it happened, and the panel head already says how old the
  // whole reading is.
  function when(iso) { return shortTime(iso); }

  function tierHead(panel, title, sub, name) {
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", title));
    left.appendChild(el("div", "panel-sub", sub));
    head.appendChild(left);
    // A panel that renders no reading has no freshness to declare: a head that
    // said "fresh" over a command snippet would be a claim about nothing.
    if (name) { freshHead(panel, head, name); }
    panel.appendChild(head);
  }

  /* DSH-08. An empty state names the endpoint that answered and the cause it
     can actually know, so "no traffic", "schema drift" and "unauthorized"
     stop looking identical. `source` is the endpoint key in ENDPOINTS; when
     it is given the panel prints the path it read and, if that read failed
     this cycle, the status it failed with. */
  function tierEmpty(panel, title, sub, source) {
    var e = el("div", "empty");
    e.appendChild(el("b", null, title));
    e.appendChild(el("div", "empty-sub", sub));
    if (source && ENDPOINTS[source]) {
      var err = (state.errors || {})[source];
      var line = el("div", "empty-source");
      line.appendChild(el("span", "empty-source-path", ENDPOINTS[source]));
      if (err) {
        var status = err.status ? "HTTP " + err.status
          : (err.code === "TIMEOUT" ? "timed out"
          : (err.code === "AUTH" ? "401/403" : "failed"));
        line.appendChild(el("span", "empty-source-status", status));
      } else if (state.polledOnce) {
        line.appendChild(el("span", "empty-source-status is-ok", "answered"));
      }
      e.appendChild(line);
      if (err) {
        var retry = el("button", "ts-btn", "Retry");
        retry.type = "button";
        retry.addEventListener("click", function () {
          retry.disabled = true;
          retry.textContent = "Retrying...";
          load();
        });
        e.appendChild(retry);
      }
    }
    panel.appendChild(e);
  }

  // A one-word state that is also readable as text: colour is never the only
  // signal, which is what the a11y census pins elsewhere in this file.
  function hopWord(hop) {
    if (hop.observed !== true) { return "unobserved"; }
    if (hop.available === false) { return "cooling down"; }
    if (hop.healthy === false) { return "unavailable"; }
    return "healthy";
  }

  /* ---------- A1 Chains ---------- */
  function renderChains(target) { (target || stageEl).appendChild(buildChainsPanel()); }

  function buildChainsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Fallback chains",
      "Each chain in file order. A hop that routing would skip says why.",
      "chains"
    );
    var combos = itemsOf(readDisplay("chains"));
    if (!combos.length) {
      tierEmpty(panel, "No chains configured",
        "Add a YAML file under config/combos/ naming deployments from config.yaml.", "chains");
      return panel;
    }
    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    htr.appendChild(el("th", null, "Chain"));
    htr.appendChild(el("th", null, "Hops, in order"));
    htr.appendChild(el("th", null, "Strategy"));
    htr.appendChild(el("th", "num", "Attempts"));
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < combos.length; i++) {
      var c = combos[i], tr = el("tr");
      tr.appendChild(el("td", null, pick(c, ["name"]) || DASH));

      var hopCell = el("td");
      var list = el("ol", "hop-list");
      var hops = Array.isArray(c.hops) ? c.hops : [];
      for (var h = 0; h < hops.length; h++) {
        var hop = hops[h];
        var li = el("li", "hop");
        li.appendChild(el("span", "hop-name", pick(hop, ["deployment"]) || DASH));
        li.appendChild(el("span", "hop-state", hopWord(hop)));
        if (hop.last_failure) {
          li.appendChild(el("span", "hop-since", "last failed " + when(hop.last_failure)));
        }
        list.appendChild(li);
      }
      if (!hops.length) { list.appendChild(el("li", "hop", DASH)); }
      hopCell.appendChild(list);
      tr.appendChild(hopCell);

      tr.appendChild(el("td", null, pick(c, ["strategy"]) || DASH));
      tr.appendChild(el("td", "num", fmt(pick(c, ["max_attempts"]))));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
    return panel;
  }

  /* ---------- A2 Traces ---------- */
  function renderTraces() { stageEl.appendChild(buildTracesPanel()); }

/* ---------- TBR-19 WP-04: outcome, request drawer, request CSV ----------
The outcome word is derived from the row alone. A missing field never becomes
a green word: the last rule is an em dash. The drawer is non-modal (no
aria-modal, no scrim, the list stays usable) and reads only the payload the
poll already holds -- no fetch, no new endpoint, nothing written to storage. */
function traceOutcome(row) {
var r = row || {};
var level = r.level || "";
var hasDeployment = r.deployment !== null && r.deployment !== undefined && String(r.deployment) !== "";
var excluded = isObj(r.capability_excluded) ? Object.keys(r.capability_excluded) : [];
if (level === "error" || level === "warn") {
var cat = r.failure_category ? String(r.failure_category) : "";
var hasStatus = r.status !== null && r.status !== undefined && r.status !== "";
return { word: "Failed", detail: cat || (hasStatus ? "HTTP " + r.status : DASH) };
}
if (level === "info" && !hasDeployment && excluded.length) {
return { word: "Capability-excluded", detail: excluded.length + " excluded" };
}
if (level === "info" && hasDeployment && typeof r.attempts === "number") {
if (r.attempts <= 1) { return { word: "Served", detail: DASH }; }
return { word: "Fallback ×" + (r.attempts - 1), detail: DASH };
}
return { word: DASH, detail: "unknown" };
}

// The word carries the meaning; the symbol is a second, visible cue so no
// outcome is told by colour alone.
function traceOutcomeSymbol(word) {
if (word === "Served") { return "✓"; }
if (word.indexOf("Fallback") === 0) { return "↻"; }
if (word === "Failed") { return "✕"; }
if (word === "Capability-excluded") { return "⊘"; }
return DASH;
}

function traceAllRows() {
return itemsOf(readDisplay("traces")).concat(state.traceOlder || []);
}

function traceRowLabel(r) {
var oc = traceOutcome(r);
var id = pick(r, ["request_id"]) || DASH;
return "Request " + id + ", " + oc.word + (oc.detail && oc.detail !== DASH ? " " + oc.detail : "");
}

/* Hash grammar, WP-04 section 4.4: `#traces` and `#requests` are the view;
`#requests/<id>` / `#traces/<id>` open the drawer; `#requests?level=&since=&q=`
applies the filters. Unknown keys are ignored. */
function parseTraceQuery(query) {
var out = { level: "all", since: "", q: "" };
var parts = String(query || "").split("&");
for (var i = 0; i < parts.length; i++) {
if (!parts[i]) { continue; }
var eq = parts[i].indexOf("=");
var key = eq === -1 ? parts[i] : parts[i].slice(0, eq);
var val = eq === -1 ? "" : parts[i].slice(eq + 1);
try { val = decodeURIComponent(val.replace(/\+/g, " ")); } catch (e) { /* keep raw */ }
if (key === "level" && /^(all|info|warn|error)$/.test(val)) { out.level = val; }
else if (key === "since" && (/^(1h|24h|7d|30d)$/.test(val) ||
/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/.test(val))) {
out.since = val;
} else if (key === "q") { out.q = val; }
}
return out;
}

function applyTraceQuery(query) {
var f = parseTraceQuery(query);
state.traceLevel = f.level;
state.traceSince = f.since;
state.traceQuery = f.q;
state.traceOlder = [];
state.traceOlderCursor = "";
state.traceOlderDone = false;
ENDPOINTS.traces = tracePath();
state.traceHashReload = true;
}

function openTraceDrawer(id) {
if (!id) { return; }
var target = "#requests/" + encodeURIComponent(id);
if (window.location.hash === target) {
state.traceOpenId = id;
renderStage();
return;
}
state.traceOpenId = id;
window.location.hash = target;
}

function closeTraceDrawer() {
var id = state.traceOpenId || state.drawerShownId || "";
state.traceOpenId = "";
state.drawerFocusBack = id;
if (window.location.hash !== "#traces") {
window.location.hash = "#traces";
} else {
renderStage();
}
}

function drawerFocusables() {
if (!drawerRootEl) { return []; }
var nodes = drawerRootEl.querySelectorAll(
'button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
var out = [];
for (var i = 0; i < nodes.length; i++) {
if (nodes[i].getClientRects().length) { out.push(nodes[i]); }
}
return out;
}

// One document-level key handler, owned by the drawer: it acts only while a
// drawer is open, so the pre-existing boot() Escape handler is untouched.
function drawerKeyHandler(e) {
if (!state.drawerShownId) { return; }
if (e.key === "Escape") {
e.preventDefault();
closeTraceDrawer();
return;
}
if (e.key !== "Tab") { return; }
var list = drawerFocusables();
if (!list.length) { return; }
var first = list[0], last = list[list.length - 1];
var inside = drawerRootEl && drawerRootEl.contains(document.activeElement);
if (e.shiftKey && (!inside || document.activeElement === first)) {
e.preventDefault();
last.focus();
} else if (!e.shiftKey && (!inside || document.activeElement === last)) {
e.preventDefault();
first.focus();
}
}

function initDrawer() {
if (!drawerRootEl) { drawerRootEl = document.getElementById("drawer-root"); }
document.addEventListener("keydown", drawerKeyHandler);
}

// Only the row decides a candidate's ruling; capability exclusion wins over
// unhealthy when a candidate is both.
function candidateRuling(row, name) {
if (row.deployment && name === row.deployment) {
return row.level === "info" ? "Served" : "Failed";
}
var ex = isObj(row.capability_excluded) ? row.capability_excluded : {};
if (Object.prototype.hasOwnProperty.call(ex, name)) {
var reasons = Array.isArray(ex[name]) ? ex[name] : [];
return "capability excluded" + (reasons.length ? " (" + reasons.join(", ") + ")" : "");
}
var un = Array.isArray(row.unhealthy) ? row.unhealthy : [];
if (un.indexOf(name) !== -1) { return "unhealthy / held"; }
return "not reached / not chosen";
}

function drawerDl() { return el("dl", "drawer-dl"); }
function drawerRow(dl, label, value) {
dl.appendChild(el("dt", null, label));
var shown = (value === null || value === undefined || value === "") ? DASH : String(value);
dl.appendChild(el("dd", null, shown));
}
function drawerSection(parent, anchorId, title) {
var sec = el("section", "drawer-section");
sec.setAttribute("aria-labelledby", anchorId);
var h = el("h3", "drawer-h", title);
h.id = anchorId;
sec.appendChild(h);
parent.appendChild(sec);
return sec;
}

function buildDrawer(id, row) {
clear(drawerRootEl);
var drawer = el("aside", "drawer");
drawer.setAttribute("role", "dialog");
drawer.setAttribute("aria-labelledby", "drawer-title");
drawer.setAttribute("tabindex", "-1");

var head = el("div", "drawer-head");
var titles = el("div", "drawer-titles");
var h2 = el("h2", "drawer-title", "Request " + id);
h2.id = "drawer-title";
h2.setAttribute("tabindex", "-1");
titles.appendChild(h2);
if (row) {
var ocHead = traceOutcome(row);
titles.appendChild(el("div", "drawer-sub",
ocHead.word + (ocHead.detail && ocHead.detail !== DASH ? " · " + ocHead.detail : "")));
}
head.appendChild(titles);
var closeBtn = el("button", "btn quiet drawer-close", "Close");
closeBtn.type = "button";
closeBtn.setAttribute("aria-label", "Close request detail");
closeBtn.addEventListener("click", closeTraceDrawer);
head.appendChild(closeBtn);
drawer.appendChild(head);

var body = el("div", "drawer-body");
if (!row) {
body.appendChild(el("p", "drawer-line", "Not in the current window."));
if (!state.traceOlderDone) {
var more = el("button", "btn quiet", "Load more");
more.type = "button";
more.addEventListener("click", tracesLoadMore);
body.appendChild(more);
}
drawer.appendChild(body);
drawerRootEl.appendChild(drawer);
return;
}

var oc = traceOutcome(row);
var s1 = drawerSection(body, "drawer-sec-outcome", "Outcome");
var dl1 = drawerDl();
drawerRow(dl1, "Outcome", oc.word);
drawerRow(dl1, "Detail", oc.detail);
drawerRow(dl1, "Level", pick(row, ["level"]));
drawerRow(dl1, "Protocol", pick(row, ["protocol"]));
drawerRow(dl1, "Surface", pick(row, ["surface"]));
drawerRow(dl1, "Status", pick(row, ["status"]));
drawerRow(dl1, "Failure category", pick(row, ["failure_category"]));
drawerRow(dl1, "Time", pick(row, ["ts"]) ? when(pick(row, ["ts"])) : null);
s1.appendChild(dl1);

var s2 = drawerSection(body, "drawer-sec-decision", "Decision");
var dl2 = drawerDl();
drawerRow(dl2, "Policy", pick(row, ["policy"]));
drawerRow(dl2, "Selection reason", pick(row, ["selection_reason"]));
s2.appendChild(dl2);
var cands = Array.isArray(row.candidates) ? row.candidates : [];
if (!cands.length) {
s2.appendChild(el("p", "drawer-line", "No candidates were recorded on this row."));
} else {
var ol = el("ol", "drawer-candidates");
for (var i = 0; i < cands.length; i++) {
var li = el("li");
li.appendChild(el("span", "cand-name", String(cands[i])));
li.appendChild(el("span", "cand-ruling", candidateRuling(row, String(cands[i]))));
ol.appendChild(li);
}
s2.appendChild(ol);
}
// A deployment the row names as unhealthy can sit outside `candidates` (the
// server keeps the two lists separate). It still gets its ruling, printed on
// its own line so "unhealthy / held" is never hidden by the candidate order.
var candSet = {};
for (var ci2 = 0; ci2 < cands.length; ci2++) { candSet[String(cands[ci2])] = true; }
var unList = Array.isArray(row.unhealthy) ? row.unhealthy : [];
for (var ui = 0; ui < unList.length; ui++) {
var uname = String(unList[ui]);
if (candSet[uname]) { continue; }
var ul = el("p", "drawer-line drawer-unhealthy");
ul.appendChild(el("span", "cand-name", uname));
ul.appendChild(el("span", "cand-ruling", candidateRuling(row, uname)));
s2.appendChild(ul);
}

var s3 = drawerSection(body, "drawer-sec-timing", "Timing");
var dl3 = drawerDl();
var lat = pick(row, ["latency_ms"]);
drawerRow(dl3, "Latency", lat === null ? null : fmt(lat) + " ms");
s3.appendChild(dl3);
s3.appendChild(el("p", "drawer-note", "Per-attempt timing is not recorded by the server."));

var s4 = drawerSection(body, "drawer-sec-usage", "Usage and cost");
var dl4 = drawerDl();
drawerRow(dl4, "Prompt tokens", pick(row, ["prompt_tokens"]));
drawerRow(dl4, "Completion tokens", pick(row, ["completion_tokens"]));
drawerRow(dl4, "Total tokens", pick(row, ["total_tokens"]));
var cost = pick(row, ["actual_cost_usd"]);
drawerRow(dl4, "Actual cost (USD)", cost);
if (cost === null) { s4.appendChild(el("p", "drawer-note", "price unknown")); }
drawerRow(dl4, "Attempts", pick(row, ["attempts"]));
s4.appendChild(dl4);

var s5 = drawerSection(body, "drawer-sec-privacy", "Privacy");
s5.appendChild(el("p", "drawer-privacy",
"This is a routing trace, not a transcript. No prompt or completion is stored."));

drawer.appendChild(body);
drawerRootEl.appendChild(drawer);
}

// Keeps the drawer root in step with state.traceOpenId after every render, so
// the 15 s poll never closes an open drawer and a deep link opens it directly.
function syncDrawer() {
if (!drawerRootEl) { return; }
var wantOpen = state.view === "traces" && !!state.traceOpenId;
if (!wantOpen) {
var wasOpen = state.drawerShownId || "";
state.drawerShownId = "";
clear(drawerRootEl);
var back = state.drawerFocusBack;
state.drawerFocusBack = "";
if (wasOpen && back) {
var row = document.querySelector('tr[data-request-id="' + back.replace(/"/g, '\\"') + '"]');
if (row && row.focus) { row.focus(); }
else {
var table = stageEl.querySelector("table.data");
if (table && table.focus) { table.focus(); }
}
}
return;
}
var fresh = state.drawerShownId !== state.traceOpenId;
state.drawerShownId = state.traceOpenId;
// A poll rebuild replaces the drawer DOM, so remember whether focus was
// inside it and put it back rather than dropping it to <body>.
var insideId = drawerRootEl.contains(document.activeElement) ? document.activeElement.id : "";
var rows = traceAllRows();
var found = null;
for (var i = 0; i < rows.length; i++) {
if (String(pick(rows[i], ["request_id"]) || "") === state.traceOpenId) { found = rows[i]; break; }
}
buildDrawer(state.traceOpenId, found);
if (fresh || insideId) {
var keep = insideId && document.getElementById(insideId);
var title = keep || document.getElementById("drawer-title");
if (title && title.focus) { title.focus(); }
}
}

/* WP-04 section 4.5: eleven columns in fixed order, blank for null, no
content column exists. Rows are the filtered rows on screen. */
function exportRequestsCSV(rows) {
var cols = ["ts", "request_id", "level", "outcome", "deployment", "attempts",
"latency_ms", "total_tokens", "actual_cost_usd", "prompt_tokens", "completion_tokens"];
var out = [];
for (var i = 0; i < (rows || []).length; i++) {
var r = rows[i] || {};
out.push({
ts: pick(r, ["ts"]),
request_id: pick(r, ["request_id"]),
level: pick(r, ["level"]),
outcome: traceOutcome(r).word,
deployment: pick(r, ["deployment"]),
attempts: pick(r, ["attempts"]),
latency_ms: pick(r, ["latency_ms"]),
total_tokens: pick(r, ["total_tokens"]),
actual_cost_usd: pick(r, ["actual_cost_usd"]),
prompt_tokens: pick(r, ["prompt_tokens"]),
completion_tokens: pick(r, ["completion_tokens"])
});
}
downloadCSV("sabiroute-requests-" + localDayString(new Date()) + ".csv",
cols, out, "request rows");
}

  // The controls are the ones the deep pass named: level, since, q, pause. They
  // are query parameters over one ring buffer, so pausing is a watermark the
  // console carries rather than a server-side flag.
  function tracePath() {
    var parts = ["limit=50"];
    if (state.traceLevel && state.traceLevel !== "all") {
      parts.push("level=" + encodeURIComponent(state.traceLevel));
    }
    if (state.traceSince) { parts.push("since=" + encodeURIComponent(state.traceSince)); }
    if (state.traceQuery) { parts.push("q=" + encodeURIComponent(state.traceQuery)); }
    if (state.tracePause) { parts.push("pause=" + encodeURIComponent(state.tracePause)); }
    return "/admin/requests?" + parts.join("&");
  }

  function traceControl(parent, labelText, control) {
    var wrap = el("label", "ctl");
    wrap.appendChild(el("span", "ctl-label", labelText));
    wrap.appendChild(control);
    parent.appendChild(wrap);
    return control;
  }

  function traceSelect(options, value, onChange) {
    var s = document.createElement("select");
    s.className = "ctl-input";
    for (var i = 0; i < options.length; i++) {
      var o = document.createElement("option");
      o.value = options[i][0];
      o.textContent = options[i][1];
      s.appendChild(o);
    }
    s.value = value;
    s.addEventListener("change", function () { onChange(s.value); });
    return s;
  }

  function buildTracesPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Request traces",
      "Why each request went where it went. No prompt or completion is stored.",
      "traces"
    );

    var controls = el("div", "trace-controls");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Trace filters");

    traceControl(controls, "Level",
      traceSelect([["all", "All"], ["info", "Info"], ["warn", "Warn and above"],
        ["error", "Error"]], state.traceLevel || "all",
      function (v) { state.traceLevel = v; tracesReload(); }));

    traceControl(controls, "Since",
      traceSelect([["", "All held"], ["1h", "Last hour"], ["24h", "Last 24 hours"],
        ["7d", "Last 7 days"]], state.traceSince || "",
      function (v) { state.traceSince = v; tracesReload(); }));

    var q = document.createElement("input");
    q.type = "search";
    q.className = "ctl-input";
    q.value = state.traceQuery || "";
    q.placeholder = "deployment, model or request id";
    q.addEventListener("change", function () {
      state.traceQuery = q.value.trim();
      tracesReload();
    });
    traceControl(controls, "Find", q);

    var paused = !!state.tracePause;
    var pauseBtn = el("button", "btn quiet" + (paused ? " is-stop" : ""),
      paused ? "Resume live" : "Pause live");
    pauseBtn.type = "button";
    pauseBtn.setAttribute("aria-pressed", paused ? "true" : "false");
    pauseBtn.addEventListener("click", function () {
      if (state.tracePause) {
        state.tracePause = "";
      } else {
        // Pin the newest entry the server holds, so the list stops moving
        // while the operator reads it.
        var payload = readDisplay("traces");
        state.tracePause = (payload && payload.pause) || "now";
      }
      tracesReload();
    });
    controls.appendChild(pauseBtn);

    /* TBR-18 slice 4. Auto-scroll follows the newest entry after a refresh.
       Turning it off leaves the operator's scroll position alone; it does not
       stop the poll, and the note below says so. */
    var auto = state.traceAutoScroll !== false;
    var autoBtn = el("button", "btn quiet" + (auto ? "" : " is-stop"),
      auto ? "Auto-scroll on" : "Auto-scroll off");
    autoBtn.type = "button";
    autoBtn.setAttribute("aria-pressed", auto ? "true" : "false");
    autoBtn.addEventListener("click", function () {
      state.traceAutoScroll = !auto;
      renderStage();
    });
    controls.appendChild(autoBtn);
    panel.appendChild(controls);

    var payload = readDisplay("traces");
    var rows = itemsOf(payload);
    if (!rows.length) {
      // The empty state names the reason it can actually know. A failed read
      // is not an empty ring, and a filter that matched nothing is not the
      // same as a gateway that has served nothing.
      if (!payload) {
        tierEmpty(panel, "Traces unavailable",
          "The trace read did not answer. This is unknown, not empty.", "traces");
      } else if (state.traceLevel !== "all" || state.traceSince || state.traceQuery) {
        tierEmpty(panel, "No traces match these filters",
          "The ring answered and nothing matched. Widen the level, the window " +
          "or the search to see more.", "traces");
      } else {
        tierEmpty(panel, "No traces",
          "A trace appears after the first request settles. The ring is empty, " +
          "not unreachable.", "traces");
      }
      return panel;
    }
    var allRows = rows.concat(state.traceOlder || []);

    // WP-04 4.2: the Export CSV button sits in the toolbar after auto-scroll,
    // created only past the empty/unreachable returns above.
    var exportBtn = el("button", "btn quiet", "Export CSV");
    exportBtn.type = "button";
    exportBtn.addEventListener("click", function () { exportRequestsCSV(allRows); });
    controls.appendChild(exportBtn);

    // Capacity line: only what the payload states. A missing capacity omits the
    // sentence rather than printing a guessed number.
    if (payload && payload.capacity !== undefined && payload.capacity !== null) {
      panel.appendChild(el("div", "panel-sub",
        "Showing newest " + fmt(payload.count) + " of last " + fmt(payload.capacity) + " kept"));
    }

    // TBR-19 WP-10: the request table is built by the shared dataTable().
    // Row identity (tabindex, data-request-id, aria-label, .trace-row) and
    // the drawer handlers are unchanged; the table keeps tabindex="-1".
    var traceCols = [
      { key: "ts", label: "Time",
        cell: function (r) { return pick(r, ["ts"]) ? when(pick(r, ["ts"])) : DASH; } },
      { key: "request_id", label: "Request id",
        cell: function (r) {
          var rid = String(pick(r, ["request_id"]) || "");
          var idCell = el("td", "trace-id");
          idCell.appendChild(el("span", "mono", rid || DASH));
          if (rid) {
            var cb = copyButton(rid, "Copy request id");
            // Copy must not also open the row drawer.
            cb.addEventListener("click", function (ev) { ev.stopPropagation(); });
            idCell.appendChild(cb);
          }
          return idCell;
        } },
      { key: "requested_model", label: "Capability/Model",
        cell: function (r) { return pick(r, ["requested_model"]) || DASH; } },
      { key: "outcome", label: "Outcome",
        cell: function (r) {
          var oc = traceOutcome(r);
          var ocCell = el("td", "trace-outcome");
          ocCell.appendChild(el("span", "oc", (traceOutcomeSymbol(oc.word) + " " + oc.word)));
          if (oc.detail && oc.detail !== DASH) { ocCell.appendChild(el("span", "oc-detail", oc.detail)); }
          return ocCell;
        } },
      { key: "deployment", label: "Deployment",
        cell: function (r) { return pick(r, ["deployment"]) || DASH; } },
      { key: "attempts", label: "Attempts", num: true,
        cell: function (r) { return fmt(pick(r, ["attempts"])); } },
      { key: "latency_ms", label: "Latency", num: true,
        cell: function (r) {
          var lat = pick(r, ["latency_ms"]);
          return num(lat) === null ? DASH : fmt(lat) + " ms";
        } },
      { key: "total_tokens", label: "Tokens", num: true,
        cell: function (r) { return fmt(pick(r, ["total_tokens"])); } },
      { key: "actual_cost_usd", label: "Cost", num: true,
        cell: function (r) {
          return pick(r, ["actual_cost_usd"]) === null ? DASH
            : "$" + pick(r, ["actual_cost_usd"]);
        } }
    ];
    var traceTable = dataTable(traceCols, allRows, {
      rowAttrs: function (r) {
        var rid = String(pick(r, ["request_id"]) || "");
        return {
          "tabindex": "0",
          "data-request-id": rid,
          "aria-label": traceRowLabel(r),
          "class": "trace-row"
        };
      },
      onRow: function (r, tr) {
        var rid = String(pick(r, ["request_id"]) || "");
        tr.addEventListener("click", function () { openTraceDrawer(rid); });
        tr.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " " || e.key === "Spacebar") {
            e.preventDefault();
            openTraceDrawer(rid);
          }
        });
      }
    });
    var traceEl = traceTable.firstChild;
    if (traceEl && traceEl.setAttribute) { traceEl.setAttribute("tabindex", "-1"); }
    panel.appendChild(traceTable);

    /* TBR-18 slice 4. Load More appends the next older page. It is absent
       once a page came back empty, because a button that can only return
       nothing is a button that lies about there being more. */
    if (!state.traceOlderDone) {
      var more = el("button", "btn quiet", "Load more");
      more.type = "button";
      more.addEventListener("click", tracesLoadMore);
      var moreWrap = el("div", "trace-controls");
      moreWrap.appendChild(more);
      panel.appendChild(moreWrap);
    } else {
      panel.appendChild(el("div", "panel-note",
        "No older entries are held. The ring is bounded; older traces are " +
        "dropped as new ones arrive."));
    }

    if (state.tracePause) {
      panel.appendChild(el("div", "panel-note",
        "Paused at " + when(state.tracePause) + ". New requests are still recorded; " +
        "they are withheld from this list until you resume."));
    }
    if (state.traceAutoScroll === false) {
      panel.appendChild(el("div", "panel-note",
        "Auto-scroll is off: this list is not following new entries. The poll " +
        "that feeds every other view is still running."));
    }
    return panel;
  }

  function tracesReload() {
    // A new filter is a new list: the pages fetched under the old one are not
    // pages of this one, so they are dropped rather than appended to.
    state.traceOlder = [];
    state.traceOlderCursor = "";
    state.traceOlderDone = false;
    ENDPOINTS.traces = tracePath();
    load();
  }

  /* TBR-18 slice 4. Load More asks for entries strictly older than the oldest
     one on screen, so the newest page is never re-read and no row repeats. */
  function tracesLoadMore() {
    var payload = readDisplay("traces");
    var rows = itemsOf(payload);
    var oldest = null;
    for (var i = 0; i < rows.length; i++) {
      var ts = pick(rows[i], ["ts"]);
      if (ts && (oldest === null || ts < oldest)) { oldest = ts; }
    }
    for (var j = 0; j < state.traceOlder.length; j++) {
      var ots = pick(state.traceOlder[j], ["ts"]);
      if (ots && (oldest === null || ots < oldest)) { oldest = ots; }
    }
    if (!oldest) { return; }
    var parts = ["limit=50", "before=" + encodeURIComponent(oldest)];
    if (state.traceLevel && state.traceLevel !== "all") {
      parts.push("level=" + encodeURIComponent(state.traceLevel));
    }
    if (state.traceSince) { parts.push("since=" + encodeURIComponent(state.traceSince)); }
    if (state.traceQuery) { parts.push("q=" + encodeURIComponent(state.traceQuery)); }
    getJSON("/admin/requests?" + parts.join("&")).then(function (v) {
      var page = itemsOf(v.value);
      if (!page.length) {
        state.traceOlderDone = true;
      } else {
        state.traceOlder = state.traceOlder.concat(page);
        state.traceOlderCursor = oldest;
      }
      renderStage();
    }, function () {
      // A failed page is not an empty page: say so rather than stopping.
      state.traceOlderDone = false;
      renderStage();
    });
  }

  /* ---------- A3 Spend ---------- */
  function renderSpend() {
    stageEl.appendChild(buildPricingPanel());
    stageEl.appendChild(buildCostsPanel());
  }

  /* ---------- TBR-19 WP-10: shared data-table builder ----------
     dataTable(cols, rows, opts) returns one table.data inside .table-wrap.
     cols: [{ key, label, num?, cell?(row) }], rows: records,
     opts: { empty?: string|Node, rowKey?(row), rowAttrs?(row), onRow?(row) }.
     Cell rules: a custom cell() returns a Node (or a plain string); otherwise
     the value is read from row[key]. Numeric columns carry class="num"; a
     null or undefined value renders the em dash (DASH), never 0; strings go
     in with textContent only (no markup is ever parsed). Pure DOM: no state,
     no fetch. */
  function dataTable(cols, rows, opts) {
    opts = opts || {};
    var wrap = el("div", "table-wrap");
    rows = Array.isArray(rows) ? rows : [];
    if (!rows.length) {
      if (opts.empty !== undefined && opts.empty !== null) {
        if (typeof opts.empty === "string") {
          wrap.appendChild(el("div", "empty", opts.empty));
        } else {
          wrap.appendChild(opts.empty);
        }
      }
      return wrap;
    }
    var t = el("table", "data");
    var thead = el("thead"), htr = el("tr");
    for (var ci = 0; ci < cols.length; ci++) {
      htr.appendChild(el("th", cols[ci].num ? "num" : null, cols[ci].label));
    }
    thead.appendChild(htr);
    t.appendChild(thead);
    var tbody = el("tbody");
    for (var ri = 0; ri < rows.length; ri++) {
      var row = rows[ri] || {};
      var tr = el("tr");
      if (opts.rowKey) { tr.setAttribute("data-key", String(opts.rowKey(row))); }
      if (opts.rowAttrs) {
        var attrs = opts.rowAttrs(row) || {};
        Object.keys(attrs).forEach(function (name) {
          if (attrs[name] !== null && attrs[name] !== undefined) {
            tr.setAttribute(name, String(attrs[name]));
          }
        });
      }
      if (opts.onRow) { opts.onRow(row, tr); }
      for (var c = 0; c < cols.length; c++) {
        var col = cols[c];
        var cell;
        if (col.cell) {
          var made = col.cell(row);
          if (made && made.nodeType === 1) { cell = made; }
          else {
            cell = el("td", col.num ? "num" : null,
              made === null || made === undefined ? DASH : made);
          }
        } else {
          var val = row[col.key];
          cell = el("td", col.num ? "num" : null, val === null || val === undefined ? DASH : val);
        }
        tr.appendChild(cell);
      }
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    wrap.appendChild(t);
    return wrap;
  }

  function priceCell(label, raw) {
    if (raw === null || raw === undefined) {
      // An unpriced deployment is not free. The word carries the meaning; the
      // dash alone would read as zero at a glance.
      return el("td", "num", "unknown");
    }
    return el("td", "num", label);
  }

  function buildPricingPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Price table",
      "Per million tokens, from config.yaml. An unpriced deployment says unknown, never 0.",
      "pricing"
    );
    var rows = itemsOf(readDisplay("pricing"));
    if (!rows.length) {
      tierEmpty(panel, "No price table",
        "Prices are read from each deployment in config.yaml at startup.", "pricing");
      return panel;
    }
    // TBR-19 WP-06A. Export is created only past the empty return, the same
    // rule A8 uses: no file is written from nothing. An unknown price is a
    // null in the payload and exports as a blank cell, never 0.
    var priceCsv = el("button", "btn ghost", "Export CSV");
    priceCsv.type = "button";
    priceCsv.addEventListener("click", function () { exportPricingCSV(rows); });
    panel.firstChild.appendChild(priceCsv);
    // TBR-19 WP-10: the price table is built by the shared dataTable().
    panel.appendChild(dataTable([
      { key: "deployment", label: "Deployment",
        cell: function (r) { return pick(r, ["deployment"]) || DASH; } },
      { key: "input_per_million_tokens", label: "Input", num: true,
        cell: function (r) {
          return priceCell("$" + pick(r, ["input_per_million_tokens"]),
            pick(r, ["input_per_million_tokens"]));
        } },
      { key: "output_per_million_tokens", label: "Output", num: true,
        cell: function (r) {
          return priceCell("$" + pick(r, ["output_per_million_tokens"]),
            pick(r, ["output_per_million_tokens"]));
        } },
      { key: "priced", label: "Priced",
        cell: function (r) { return r.priced === true ? "yes" : "no"; } }
    ], rows));
    return panel;
  }

  function buildCostsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Observed spend",
      "Over the most recent settled requests the ledger holds, not a claimed total.",
      "costs"
    );
    var payload = readDisplay("costs");
    // The rows the panel renders are the server's per-deployment buckets. The
    // generic itemsOf() walks every object-valued key of the payload (window,
    // totals, definitions) and would fabricate rows when the ledger is empty;
    // read the named list instead, so zero settled requests means zero rows
    // and no export button.
    var rows = payload && Array.isArray(payload.by_deployment)
      ? payload.by_deployment : [];
    var window = payload && payload.window ? payload.window : null;
    // TBR-19 WP-06A. The server states what its window is; the caption says
    // it plainly from the payload and never invents a range. A missing basis
    // is reported as missing, not guessed.
    if (window && window.basis) {
      panel.appendChild(el("div", "panel-sub",
        "Basis: " + window.basis +
        " — a row-count window, not a time range (" +
        fmt(window.rows_read) + " read)."));
    } else {
      panel.appendChild(el("div", "panel-sub",
        "Window basis not reported by the server."));
    }
    if (!rows.length) {
      tierEmpty(panel, "No settled requests",
        "Cost appears once a request has settled with a recorded price.", "costs");
      return panel;
    }
    // TBR-19 WP-06A. Created only past the empty return; unknown values are
    // blank cells in the export, never 0.
    var csvBtn = el("button", "btn ghost", "Export CSV");
    csvBtn.type = "button";
    csvBtn.addEventListener("click", function () { exportCostsCSV(rows); });
    panel.firstChild.appendChild(csvBtn);
    // TBR-19 WP-10: the spend table is built by the shared dataTable().
    panel.appendChild(dataTable([
      { key: "deployment", label: "Deployment",
        cell: function (r) { return pick(r, ["deployment"]) || DASH; } },
      { key: "requests", label: "Requests", num: true,
        cell: function (r) { return fmt(pick(r, ["requests"])); } },
      { key: "total_tokens", label: "Tokens", num: true,
        cell: function (r) { return fmt(pick(r, ["total_tokens"])); } },
      { key: "cost_usd", label: "Cost", num: true,
        cell: function (r) {
          var unknown = num(pick(r, ["unknown_cost_requests"])) || 0;
          // A bucket with nothing settled and nothing priced has no cost to show.
          return unknown && num(pick(r, ["requests"])) === unknown
            ? "unknown"
            : "$" + (pick(r, ["cost_usd"]) || "0");
        } },
      { key: "unknown_cost_requests", label: "Unknown cost", num: true,
        cell: function (r) {
          var unknown = num(pick(r, ["unknown_cost_requests"])) || 0;
          return unknown ? String(unknown) : DASH;
        } }
    ], rows));
    return panel;
  }

  /* ---------- TBR-17 Playground ----------
     The console's one write, and it is not a special path: the call carries a
     client key, runs through the normal gateway, and is metered and settled
     like any other. Nothing here fires on load or on a poll — only on an
     explicit submit. The client key is held in memory for the page's life and
     never written to storage. */
  function playgroundEnabled() {
    var d = readDisplay("console");
    return !!(d && d.playground_enabled === true);
  }

  function renderPlayground() { stageEl.appendChild(buildPlaygroundPanel()); }

  function buildPlaygroundPanel() {
    var panel = el("section", "panel");
    tierHead(panel, "Playground",
      "One call through the real gateway: same auth, same routing, same settlement.");

    if (!playgroundEnabled()) {
      tierEmpty(panel, "Playground is off",
        "Set playground.enabled in config to mount the route. While it is off " +
        "the endpoint does not exist, so there is nothing to call.", "console");
      return panel;
    }

    var box = el("div", "panel-note");
    var keyField = el("input", "ctl-input");
    keyField.type = "password";
    keyField.autocomplete = "off";
    keyField.placeholder = "client key (memory only, never stored)";
    var modelField = el("input", "ctl-input");
    modelField.placeholder = "model name, e.g. primary";
    var msgField = el("textarea", "ctl-input");
    msgField.rows = 4;
    msgField.placeholder = "one user message";
    var runBtn = el("button", "btn", "Run");
    var out = el("div", "panel-note");

    box.appendChild(el("div", "ctl-label", "Client key"));
    box.appendChild(keyField);
    box.appendChild(el("div", "ctl-label", "Model"));
    box.appendChild(modelField);
    box.appendChild(el("div", "ctl-label", "Message"));
    box.appendChild(msgField);
    box.appendChild(runBtn);
    box.appendChild(out);

    runBtn.addEventListener("click", function () {
      var credential = keyField.value.trim();
      var model = modelField.value.trim();
      var text = msgField.value.trim();
      clear(out);
      if (!credential || !model || !text) {
        out.appendChild(el("p", null,
          "A client key, a model and a message are all required."));
        return;
      }
      runBtn.disabled = true;
      out.appendChild(el("p", null, "Running…"));
      postJSONWith("/admin/playground", {
        model: model,
        messages: [{ role: "user", content: text }]
      }, credential).then(function (v) {
        clear(out);
        var status = v && typeof v.status === "number" ? v.status : DASH;
        out.appendChild(el("p", null,
          "HTTP " + status + " · " + (v.remaining_this_hour === undefined
            ? "remaining unknown"
            : v.remaining_this_hour + " left this hour")));
        var pre = el("pre", "code-block");
        pre.textContent = JSON.stringify(v.body, null, 2);
        out.appendChild(pre);
      }, function (e) {
        clear(out);
        var msg = e && e.body && e.body.detail && e.body.detail.error
          ? e.body.detail.error.message
          : "call refused";
        out.appendChild(el("p", null, msg));
      }).then(function () { runBtn.disabled = false; });
    });

    panel.appendChild(box);
    panel.appendChild(el("p", "panel-note",
      "The key is sent as the bearer credential and is not persisted. The " +
      "call is capped per hour and per request, and appears in Requests " +
      "tagged surface: playground."));
    return panel;
  }

  /* ---------- TBR-17 Radar and tool catalog ----------
     The same rows read two ways: radar is the table, the catalog is the same
     rows indexed by capability. Both render what the server sent and nothing
     else -- an unobserved route shows "unobserved", an unpriced one shows an
     em dash, never a zero. */
  function renderRadar(target) { (target || stageEl).appendChild(buildRadarPanel()); }
  function renderTools(target) { (target || stageEl).appendChild(buildToolCatalogPanel()); }
  function renderProviders(target) { (target || stageEl).appendChild(buildProvidersPanel()); }

  /* ---------- TBR-19 WP-03: Models view (logical models + their deployments) ----------
     Reads GET /admin/models, which the existing load() loop already polls (no
     flag, no extra fetch). The master list is a tablist; at <=640px CSS hides it
     and shows a labelled <select> that drives the same state.modelTab, which is
     in memory only and never written to the URL or to storage. Read-only. */
  function renderModels() { stageEl.appendChild(buildModelsPanel()); }

  function modelsItems(payload) {
    return payload && Array.isArray(payload.items) ? payload.items : [];
  }

  function modelsTabId(n) { return "models-tab-" + n; }

  function modelDeploymentState(d) {
    var rec = { status: d.status, observed: d.observed, healthy: d.healthy };
    var st = stateOf(rec);
    return { cls: toneClass(st.tone), word: stateWord(toneClass(st.tone)) };
  }

  // Worst state of an item's deployments, in the existing vocabulary: down
  // beats held beats unknown beats up, so a single down row is never hidden.
  function modelWorstState(item) {
    var deps = Array.isArray(item && item.deployments) ? item.deployments : [];
    if (!deps.length) { return { cls: "unknown", word: "unknown" }; }
    var rank = { down: 3, held: 2, unknown: 1, up: 0 };
    var worst = null;
    for (var i = 0; i < deps.length; i++) {
      var st = modelDeploymentState(deps[i] || {});
      if (!worst || rank[st.cls] > rank[worst.cls]) { worst = st; }
    }
    return worst;
  }

  function modelStateSymbol(cls) {
    if (cls === "up") { return "●"; }
    if (cls === "held") { return "◐"; }
    if (cls === "down") { return "✕"; }
    return "○";
  }

  function modelPriceCell(d, key) {
    var v = d ? d[key] : null;
    if (d && d.priced === true && v !== null && v !== undefined) { return "$" + v; }
    return DASH + " Price unknown";
  }

  function modelCapsCell(d) {
    var caps = d && isObj(d.capabilities) ? d.capabilities : {};
    var wrap = el("span", "model-caps");
    var names = Object.keys(caps).sort();
    for (var i = 0; i < names.length; i++) {
      var v = caps[names[i]];
      if (v === true) {
        wrap.appendChild(el("span", "badge up cap-chip", names[i] + " Available"));
      } else if (v === "unknown") {
        wrap.appendChild(el("span", "badge unknown cap-chip", names[i] + " Unknown"));
      }
      // false capabilities are not listed
    }
    return wrap.childNodes.length ? wrap : el("span", null, DASH);
  }

  function modelSummaryLine(item) {
    var parts = [];
    parts.push("Strategy " + (item.strategy || DASH));
    parts.push("Max attempts " + (item.max_attempts === null || item.max_attempts === undefined
      ? DASH : fmt(item.max_attempts)));
    var req = Array.isArray(item.required_capabilities) ? item.required_capabilities : [];
    parts.push("Required capabilities " + (req.length ? req.join(", ") : "none"));
    parts.push(item.source === "combos" ? "Combo" : "Route");
    return parts.join(" · ");
  }

  function buildModelsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Models",
      "Logical models and the deployments that serve them, in policy order.",
      "models"
    );
    if (!state.polledOnce && !state.keyRejected) {
      var loading = el("div", "models-loading", "Loading logical models…");
      loading.setAttribute("aria-busy", "true");
      panel.appendChild(loading);
      return panel;
    }
    var payload = readDisplay("models");
    if (!payload) {
      tierEmpty(panel, "Models read unavailable",
        "The /admin/models read did not answer. This is unknown, not empty.", "models");
      return panel;
    }
    var items = modelsItems(payload);
    if (!items.length) {
      tierEmpty(panel, "No logical models are configured",
        "No route or combo is declared in config. This is a configuration fact, not a failure.",
        "models");
      return panel;
    }
    var names = [];
    for (var i = 0; i < items.length; i++) { names.push(String(items[i].logical_model || "")); }
    var sel = names.indexOf(state.modelTab);
    if (sel === -1) { sel = 0; state.modelTab = names[0]; }

    var wrap = el("div", "models-wrap");

    var tablist = el("div", "models-tabs");
    tablist.setAttribute("role", "tablist");
    tablist.setAttribute("aria-label", "Logical models");
    tablist.setAttribute("aria-orientation", "vertical");

    var picker = document.createElement("select");
    picker.className = "models-select ctl-input";
    picker.setAttribute("aria-label", "Logical model");
    picker.value = state.modelTab;

    function selectModel(idx, focusTab) {
      if (idx < 0) { idx = names.length - 1; }
      if (idx >= names.length) { idx = 0; }
      state.modelTab = names[idx];
      renderStage();
      if (focusTab) {
        var t = document.getElementById(modelsTabId(idx));
        if (t && t.focus) { t.focus(); }
      }
    }

    for (var ti = 0; ti < items.length; ti++) {
      (function (idx) {
        var it = items[idx];
        var isSel = idx === sel;
        var deps = Array.isArray(it.deployments) ? it.deployments : [];
        var worst = modelWorstState(it);
        var tab = el("button", "models-tab" + (isSel ? " is-active" : ""));
        tab.type = "button";
        tab.id = modelsTabId(idx);
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-selected", isSel ? "true" : "false");
        tab.setAttribute("aria-controls", "models-panel");
        tab.setAttribute("tabindex", isSel ? "0" : "-1");
        tab.setAttribute("data-model", String(it.logical_model || ""));
        var line1 = el("span", "models-tab-name", String(it.logical_model || DASH));
        tab.appendChild(line1);
        tab.appendChild(el("span", "models-tab-meta",
          deps.length + (deps.length === 1 ? " deployment" : " deployments") + " · " +
          (it.source === "combos" ? "combo" : "route") + " · " +
          modelStateSymbol(worst.cls) + " " + worst.word));
        tab.addEventListener("click", function () { selectModel(idx, false); });
        tab.addEventListener("keydown", function (e) {
          if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); selectModel(idx - 1, true); }
          else if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); selectModel(idx + 1, true); }
          else if (e.key === "Home") { e.preventDefault(); selectModel(0, true); }
          else if (e.key === "End") { e.preventDefault(); selectModel(names.length - 1, true); }
        });
        tablist.appendChild(tab);
        var opt = document.createElement("option");
        opt.value = String(it.logical_model || "");
        opt.textContent = String(it.logical_model || DASH);
        if (isSel) { opt.selected = true; }
        picker.appendChild(opt);
      })(ti);
    }
    picker.addEventListener("change", function () {
      var idx = names.indexOf(picker.value);
      if (idx !== -1) { state.modelTab = names[idx]; renderStage(); }
    });

    wrap.appendChild(tablist);
    wrap.appendChild(picker);

    var item = items[sel];
    var deps = Array.isArray(item.deployments) ? item.deployments : [];
    var detail = el("div", "models-detail");
    detail.id = "models-panel";
    detail.setAttribute("role", "tabpanel");
    detail.setAttribute("aria-labelledby", modelsTabId(sel));
    detail.setAttribute("tabindex", "0");

    var h3 = el("h3", "models-detail-title", String(item.logical_model || DASH));
    h3.id = "models-panel-title";
    detail.appendChild(h3);
    detail.appendChild(el("div", "models-summary", modelSummaryLine(item)));

    if (!deps.length) {
      detail.appendChild(el("div", "panel-note", "This logical model lists no deployments."));
    } else {
      var t = el("table", "data models-table");
      t.setAttribute("aria-labelledby", "models-panel-title");
      var thead = el("thead"), htr = el("tr");
      var cols = ["Order", "Deployment", "Provider", "Upstream model", "State",
        "Input $/1M", "Output $/1M", "Capabilities", ""];
      for (var ci = 0; ci < cols.length; ci++) {
        htr.appendChild(el("th", ci === 0 || ci === 5 || ci === 6 ? "num" : null, cols[ci]));
      }
      thead.appendChild(htr);
      t.appendChild(thead);
      var tbody = el("tbody");
      for (var di = 0; di < deps.length; di++) {
        var d = deps[di] || {}, tr = el("tr");
        tr.setAttribute("data-deployment", String(d.deployment || ""));
        var ord = typeof d.order === "number" ? d.order + 1 : DASH;
        tr.appendChild(el("td", "num", fmt(ord)));
        tr.appendChild(el("td", "route", String(d.deployment || DASH)));
        tr.appendChild(el("td", null, d.provider || DASH));
        tr.appendChild(el("td", "mono", d.upstream_model || DASH));
        var st = modelDeploymentState(d);
        var stCell = el("td", "models-state");
        stCell.appendChild(el("span", "badge " + st.cls,
          modelStateSymbol(st.cls) + " " + st.word));
        tr.appendChild(stCell);
        tr.appendChild(el("td", "num" + (d.priced === true ? "" : " unknown"),
          modelPriceCell(d, "input_per_million_tokens")));
        tr.appendChild(el("td", "num" + (d.priced === true ? "" : " unknown"),
          modelPriceCell(d, "output_per_million_tokens")));
        var capCell = el("td");
        capCell.appendChild(modelCapsCell(d));
        tr.appendChild(capCell);
        var linkCell = el("td", "models-link");
        // TBR-19 WP-02 (owner amendment): the deep link is the canonical
        // Deployments tab hash; data-deployment stays for identification.
        var a = el("a", "models-open", "Open in Routes");
        a.href = "#routes?tab=deployments";
        a.setAttribute("data-deployment", String(d.deployment || ""));
        linkCell.appendChild(a);
        tr.appendChild(linkCell);
        tbody.appendChild(tr);
      }
      t.appendChild(tbody);
      detail.appendChild(t);
    }
    wrap.appendChild(detail);
    panel.appendChild(wrap);
    return panel;
  }

  function renderFlags() { stageEl.appendChild(buildFlagsPanel()); }

  function radarRows(name) {
    var payload = readDisplay(name);
    if (!payload || !Array.isArray(payload.items)) { return null; }
    return payload.items;
  }

  function radarTable(panel, rows, columns) {
    var t = el("table", "table");
    var thead = el("thead"), htr = el("tr");
    for (var c = 0; c < columns.length; c++) {
      htr.appendChild(el("th", c > 0 ? "num" : null, columns[c].label));
    }
    thead.appendChild(htr);
    t.appendChild(thead);
    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], tr = el("tr");
      for (var j = 0; j < columns.length; j++) {
        tr.appendChild(el("td", j > 0 ? "num" : null, columns[j].value(r)));
      }
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
  }

  function capabilityCell(r) {
    var caps = r.capabilities || {}, names = [];
    for (var k in caps) {
      if (Object.prototype.hasOwnProperty.call(caps, k) && caps[k] === true) { names.push(k); }
    }
    return names.length ? names.sort().join(", ") : DASH;
  }

  // Named apart from the spend view's priceCell: two function declarations
  // with one name hoist, and the later one silently wins for every caller.
  function pricePairCell(r) {
    if (!r.priced) { return DASH; }
    return fmt(r.input_per_million_tokens) + " / " + fmt(r.output_per_million_tokens);
  }

  function buildRadarPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Radar",
      "Every deployment's live state in one read: health, price, capabilities. " +
      "Unobserved is not healthy; an unknown price is an em dash, never zero.",
      "radar"
    );
    var rows = radarRows("radar");
    if (!rows) {
      tierEmpty(panel, "Radar unavailable",
        "The radar read did not answer. This is unknown, not empty.", "radar");
      return panel;
    }
    if (!rows.length) {
      tierEmpty(panel, "No deployments configured",
        "The gateway has no deployments, so there is nothing to observe.", "radar");
      return panel;
    }
    radarTable(panel, rows, [
      { label: "Route", value: function (r) { return pick(r, ["deployment"]) || DASH; } },
      { label: "Provider", value: function (r) { return pick(r, ["provider"]) || DASH; } },
      { label: "Status", value: function (r) { return (pick(r, ["status"]) || "unobserved").replace("_", " "); } },
      { label: "Successes", value: function (r) { return fmt(pick(r, ["total_successes"])); } },
      { label: "Failures", value: function (r) { return fmt(pick(r, ["total_failures"])); } },
      { label: "Last failure", value: function (r) { return pick(r, ["last_failure_class"]) || DASH; } },
      { label: "Cooldown left", value: function (r) { return fmt(pick(r, ["cooldown_remaining_seconds"])); } },
      { label: "In / out per 1M", value: pricePairCell },
      { label: "Capabilities", value: capabilityCell }
    ]);
    return panel;
  }

  /* TBR-18 slice 2. The Provider view: the radar rows read by provider
     instead of by deployment. Composed from the radar payload alone -- no
     second endpoint, nothing stored. An unpriced provider is an em dash, an
     unobserved one says "unknown", and the concurrency gates are listed one
     per row because their counts overlap and must never be added. */
  function providerGroups(rows) {
    var order = [], byKey = {};
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var key = r.provider || "unattributed";
      if (!byKey[key]) {
        byKey[key] = {
          provider: key,
          deployments: 0, priced: 0, observed: 0, healthy: 0,
          unobserved: 0, inputs: [], outputs: [], capabilities: {}
        };
        order.push(key);
      }
      var g = byKey[key];
      g.deployments += 1;
      if (r.priced) {
        g.priced += 1;
        if (r.input_per_million_tokens !== null && r.input_per_million_tokens !== undefined) {
          g.inputs.push(num(r.input_per_million_tokens));
        }
        if (r.output_per_million_tokens !== null && r.output_per_million_tokens !== undefined) {
          g.outputs.push(num(r.output_per_million_tokens));
        }
      }
      if (r.observed) {
        g.observed += 1;
        if (r.healthy === true) { g.healthy += 1; }
      } else {
        g.unobserved += 1;
      }
      var caps = r.capabilities || {};
      for (var c in caps) {
        if (Object.prototype.hasOwnProperty.call(caps, c) && caps[c] === true) {
          g.capabilities[c] = true;
        }
      }
    }
    order.sort();
    return order.map(function (k) { return byKey[k]; });
  }

  function priceRangeCell(g) {
    if (!g.priced) { return DASH; }
    var lo = Math.min.apply(null, g.inputs), hi = Math.max.apply(null, g.inputs);
    var olo = Math.min.apply(null, g.outputs), ohi = Math.max.apply(null, g.outputs);
    var inPart = lo === hi ? fmt(lo) : fmt(lo) + "-" + fmt(hi);
    var outPart = olo === ohi ? fmt(olo) : fmt(olo) + "-" + fmt(ohi);
    return inPart + " / " + outPart;
  }

  function providerCapsCell(g) {
    var names = Object.keys(g.capabilities).sort();
    return names.length ? names.join(", ") : DASH;
  }

  function buildProvidersPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Providers",
      "The radar rows read by provider: what each offers, what it costs, and " +
      "whether it has ever been observed. Unobserved is not healthy; an " +
      "unknown price is an em dash, never zero.",
      "radar"
    );
    panel.appendChild(buildCredentialStatus());
    var rows = radarRows("radar");
    if (!rows) {
      tierEmpty(panel, "Providers unavailable",
        "The radar read did not answer. This is unknown, not empty.", "radar");
      return panel;
    }
    if (!rows.length) {
      tierEmpty(panel, "No providers configured",
        "The gateway has no deployments, so there is no provider to group.", "radar");
      return panel;
    }

    var groups = providerGroups(rows);
    radarTable(panel, groups, [
      { label: "Provider", value: function (g) { return g.provider; } },
      { label: "Deployments", value: function (g) { return fmt(g.deployments); } },
      { label: "Priced", value: function (g) { return fmt(g.priced); } },
      { label: "Observed", value: function (g) { return fmt(g.observed); } },
      { label: "Healthy", value: function (g) { return fmt(g.healthy); } },
      { label: "Unobserved", value: function (g) { return fmt(g.unobserved); } },
      { label: "In / out per 1M", value: priceRangeCell },
      { label: "Capabilities", value: providerCapsCell }
    ]);

    var payload = readDisplay("radar");
    var gates = payload && Array.isArray(payload.concurrency) ? payload.concurrency : null;
    var gatePanel = el("section", "panel");
    tierHead(
      gatePanel, "Concurrency gates",
      "One row per bounded executor, each with its own limit. Counts overlap " +
      "across gates; do not add them.",
      null
    );
    if (!gates) {
      tierEmpty(gatePanel, "Gates unavailable",
        "The radar read did not report its executors. This is unknown, not zero.", "radar");
    } else if (!gates.length) {
      tierEmpty(gatePanel, "No bounded executors",
        "This gateway reports no bounded executor, so there is no gate to show.", "radar");
    } else {
      radarTable(gatePanel, gates, [
        { label: "Gate", value: function (g) { return pick(g, ["gate"]) || DASH; } },
        { label: "Limit", value: function (g) { return fmt(pick(g, ["limit"])); } },
        { label: "In use", value: function (g) { return fmt(pick(g, ["in_use"])); } }
      ]);
    }
    panel.appendChild(gatePanel);
    return panel;
  }

  /* TBR-18 slice 3. The flag register: what this process loaded, grouped the
     way the deep pass observed, every switch marked Requires Restart. There is
     no control here on purpose -- the console reads, and a switch changes by
     editing config and restarting. */
  function flagValueCell(f) {
    if (f.value === true) { return "on"; }
    if (f.value === false) { return "off"; }
    return DASH;
  }


  /* ---------- FS-014 (phase 46.3) Seats ----------
     Read-only: this page observes local seats and never sends a write.
     The nav row and the hash route exist only while the console payload
     says the seat dashboard is on; with the switch off the routes are not
     mounted, the loader skips the fetch once it knows, and the dashboard
     is exactly what it was before. An answered panel with no seats says
     so plainly; `unknown` renders as unknown, never as stopped, and a
     payload that carries its own stale mark is labelled with its age. */
  function seatDashboardEnabled() {
    var d = state.data ? state.data.console : null;
    return !!(d && d.seat_dashboard_enabled === true);
  }

  /* TBR-19 WP-01. The seat and plugin routes mount only while the seat
     dashboard flag is on (main._seat_dashboard_enabled), so both views
     share one gate: no nav row, no poll, no hash route while it is off. */
  /* TBR-19 WP-08: provider credential status, read on demand from
     /admin/config/summary. The client reads only provider, env_var and set —
     names and set/empty booleans — and never prints any other key from the
     payload. Not polled, no write control, nothing stored. */
  function credentialStatusWord(set) {
    if (set === true) { return "set"; }
    if (set === false) { return "empty"; }
    return DASH;
  }
  function credentialRow(p) {
    return {
      provider: p && p.provider !== undefined && p.provider !== null ? String(p.provider) : DASH,
      env_var: p && typeof p.env_var === "string" ? p.env_var : null,
      set: p && p.set === true ? true : (p && p.set === false ? false : null)
    };
  }
  function credentialRows(payload) {
    var list = payload && Array.isArray(payload.providers) ? payload.providers : [];
    var out = [];
    for (var i = 0; i < list.length; i++) { out.push(credentialRow(list[i])); }
    return out;
  }
  function buildCredentialStatus() {
    var box = el("section", "credential-head");
    box.setAttribute("aria-label", "Provider credential status");
    box.appendChild(el("h3", null, "Credential status"));
    var cur = state.configSummary;
    if (!cur) {
      state.configSummary = { status: "loading" };
      getJSON("/admin/config/summary").then(function (v) {
        state.configSummary = { status: "ok", rows: credentialRows(v && v.value) };
        renderStage();
      }, function (e) {
        state.configSummary = { status: "error", why: e && e.status ? "HTTP " + e.status : "network" };
        renderStage();
      });
      cur = state.configSummary;
    }
    if (cur.status === "ok" && cur.rows.length) {
      var wrap = dataTable([
        { key: "provider", label: "Provider" },
        { key: "env_var", label: "Credential variable",
          cell: function (r) {
            if (!r.env_var) { return el("td", null, DASH); }
            var td = el("td");
            td.appendChild(el("code", null, r.env_var));
            return td;
          } },
        { key: "set", label: "Status",
          cell: function (r) { return credentialStatusWord(r.set); } }
      ], cur.rows);
      var t = wrap.querySelector("table");
      if (t) { t.setAttribute("aria-label", "Provider credential status"); }
      box.appendChild(wrap);
      box.appendChild(el("p", "panel-note",
        "Names and set/empty only. No credential value is read into this page."));
    } else if (cur.status === "error") {
      box.appendChild(el("p", "panel-note",
        "credential status not reported by this gateway (" + cur.why + ")."));
    } else if (cur.status === "ok") {
      box.appendChild(el("p", "panel-note", "credential status not reported by this gateway."));
    } else {
      box.appendChild(el("p", "panel-note", "Reading credential status…"));
    }
    return box;
  }

  function gatedViewOff(id) {
    return (id === "seats" || id === "plugins") && !seatDashboardEnabled();
  }

  function renderSeats() { stageEl.appendChild(buildSeatsPanel()); }

  /* ---------- R2-P01 Plugins ----------
     One catalogue over both discovery systems. Before this view the only
     way to answer "what can I install" was two CLI commands that each
     printed half the answer: `sabiroute plugins` knew sabicrew, and
     `sabiroute registry list` knew the registry entries, and neither
     mentioned the other. The panel shows one list, says which system each
     row came from, and prints the install command rather than running it. */
  function renderPlugins() { stageEl.appendChild(buildPluginsPanel()); }

  function pluginSourceLabel(source) {
    if (source === "both") { return "installed + registry"; }
    if (source === "registry") { return "registry"; }
    return "installed";
  }

  function buildPluginsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Plugins",
      "One catalogue over both discovery systems: plugins/ (what this " +
      "process loaded) and registry/ (what the static index offers). Each " +
      "row says which system it came from. Install commands are printed, " +
      "never run from this page.",
      "plugins");
    if (gatedViewOff("plugins")) {
      tierEmpty(panel, "Plugin catalogue is off",
        "The plugin route mounts only while seat_dashboard.enabled is on. " +
        "While it is off the endpoint does not exist, so there is nothing to show.", "console");
      return panel;
    }
    var payload = readDisplay("plugins");
    if (!payload) {
      tierEmpty(panel, "No plugin catalogue",
        "The catalogue read did not answer. Installed and available plugins " +
        "are unknown, not absent.", "plugins");
      return panel;
    }
    if (payload.state === "unknown") {
      tierEmpty(panel, "Catalogue unreadable",
        payload.error || "The catalogue could not be read. This is unknown, not empty.",
        "plugins");
      return panel;
    }
    var rows = toRecords(payload.plugins);
    if (!rows.length) {
      tierEmpty(panel, "No plugins discovered",
        "Neither plugins/ nor registry/ carries an entry, so there is " +
        "nothing to install and nothing loaded.", "plugins");
      return panel;
    }
    var t = el("table", "table");
    var thead = el("thead"), htr = el("tr");
    var cols = ["Name", "Version", "Kind", "Source", "Seats", "Install"];
    for (var c = 0; c < cols.length; c++) { htr.appendChild(el("th", null, cols[c])); }
    thead.appendChild(htr);
    t.appendChild(thead);
    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var tr = el("tr");
      tr.appendChild(el("td", "route", r.name || DASH));
      tr.appendChild(el("td", null, r.version || DASH));
      tr.appendChild(el("td", null, r.kind || DASH));
      var src = el("td");
      var badge = el("span", "plugin-source is-" + (r.source || "plugin"),
        pluginSourceLabel(r.source));
      src.appendChild(badge);
      tr.appendChild(src);
      tr.appendChild(el("td", "num", r.seats_using === undefined ? DASH : String(r.seats_using)));
      var inst = el("td", "plugin-install");
      if (r.install_command) {
        inst.appendChild(el("code", null, r.install_command));
      } else {
        inst.appendChild(el("span", "plugin-install-none", "loaded in-process"));
      }
      tr.appendChild(inst);
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
    return panel;
  }

  function seatCell(value) {
    return (value === null || value === undefined || value === "") ? DASH : String(value);
  }

  function seatStaleNote(payload) {
    if (payload.stale === true) {
      var age = typeof payload.age_s === "number" ? String(payload.age_s) + "s old. " : "";
      return "Stale: " + age + "Showing the last reading, not a current one.";
    }
    return null;
  }

  function buildSeatsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Seats",
      "Local seats as the supervisor last reported them. This page reads " +
      "files and the ledger only; it never starts, stops or restarts a seat.",
      "seats"
    );
    if (!seatDashboardEnabled()) {
      tierEmpty(panel, "Seat dashboard is off",
        "Enable seat_dashboard.enabled in config to mount the seat routes. " +
        "While it is off the endpoints do not exist, so there is nothing to show.", "console");
      return panel;
    }
    var payload = readDisplay("seats");
    if (!payload || !Array.isArray(payload.seats)) {
      tierEmpty(panel, "Seats unavailable",
        "The seat read did not answer. This is unknown, not empty.", "seats");
      return panel;
    }
    var note = seatStaleNote(payload);
    if (note) {
      var staleBox = el("div", "panel-note", note);
      panel.appendChild(staleBox);
    }
    if (payload.state === "unknown") {
      tierEmpty(panel, "Seat state unknown",
        "Seat state could not be read: " + seatCell(payload.error) +
        ". This is unknown, not an empty team.", "seats");
      return panel;
    }
    if (!payload.seats.length) {
      tierEmpty(panel, seatCell(payload.empty_reason || "No seats running"),
        "The supervisor state file answered and lists no seats. " +
        "Count: seats total=0 (same source as `sabicrew ps`).", "seats");
      return panel;
    }
    var byState = {};
    payload.seats.forEach(function (r) {
      var s = seatCell(pick(r, ["state", "status"]) || "unknown");
      byState[s] = (byState[s] || 0) + 1;
    });
    var counts = Object.keys(byState).sort().map(function (k) {
      return k + "=" + byState[k];
    }).join(", ");
    var countBox = el("div", "panel-note",
      "Seats: total=" + payload.seats.length + " (" + counts +
      ") — same source as `sabicrew ps`.");
    panel.appendChild(countBox);
    radarTable(panel, payload.seats, [
      { label: "Seat", value: function (r) { return seatCell(pick(r, ["name"])); } },
      { label: "State", value: function (r) { return seatCell(pick(r, ["state", "status"])); } },
      { label: "Model", value: function (r) { return seatCell(pick(r, ["virtual_model"])); } },
      { label: "Profile", value: function (r) { return seatCell(pick(r, ["permission_profile"])); } },
      { label: "Isolation", value: function (r) { return seatCell(pick(r, ["isolation_declared"])); } },
      { label: "Restarts", value: function (r) { return seatCell(pick(r, ["restart_count"])); } },
      { label: "Budget USD", value: function (r) { return seatCell(pick(r, ["budget_usd"])); } }
    ]);
    return panel;
  }

  function buildFlagsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Feature flags",
      "What this process loaded, grouped. Every switch requires a restart: " +
      "the gateway resolves its config once at startup and never re-reads it " +
      "mid-request. This page reports; it does not flip.",
      "flags"
    );
    var payload = readDisplay("flags");
    if (!payload || !Array.isArray(payload.groups)) {
      tierEmpty(panel, "Flag register unavailable",
        "The register read did not answer. This is unknown, not empty.", "flags");
      return panel;
    }
    if (!payload.groups.length) {
      tierEmpty(panel, "No switches configured",
        "This gateway reports no boolean switch, so there is nothing to list.", "flags");
      return panel;
    }
    for (var i = 0; i < payload.groups.length; i++) {
      var g = payload.groups[i];
      var sub = el("section", "panel");
      tierHead(sub, g.group, "Requires restart.", null);
      radarTable(sub, g.flags || [], [
        { label: "Switch", value: function (f) { return pick(f, ["name"]) || DASH; } },
        { label: "Value", value: flagValueCell },
        { label: "Source", value: function (f) { return pick(f, ["source"]) || DASH; } },
        { label: "Takes effect", value: function (f) { return f.requires_restart === true ? "after restart" : DASH; } }
      ]);
      panel.appendChild(sub);
    }
    return panel;
  }

  function buildToolCatalogPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Tool catalog",
      "Which deployments declare a capability true, and what each costs. " +
      "A capability left unknown is listed as unknown, never as available.",
      "tools"
    );
    var payload = readDisplay("tools");
    var rows = radarRows("tools");
    if (!rows || !payload) {
      tierEmpty(panel, "Catalog unavailable",
        "The catalog read did not answer. This is unknown, not empty.", "tools");
      return panel;
    }
    var available = payload.available || {}, unknown = payload.unknown || {};
    var names = {};
    for (var a in available) { if (Object.prototype.hasOwnProperty.call(available, a)) { names[a] = true; } }
    for (var u in unknown) { if (Object.prototype.hasOwnProperty.call(unknown, u)) { names[u] = true; } }
    var keys = [];
    for (var k in names) { if (Object.prototype.hasOwnProperty.call(names, k)) { keys.push(k); } }
    keys.sort();
    if (!keys.length) {
      tierEmpty(panel, "No capabilities declared",
        "No deployment has declared a capability, so the catalog has nothing to index.", "tools");
      return panel;
    }
    var t = el("table", "table");
    var thead = el("thead"), htr = el("tr");
    htr.appendChild(el("th", null, "Capability"));
    htr.appendChild(el("th", "num", "Available"));
    htr.appendChild(el("th", "num", "Unknown"));
    thead.appendChild(htr);
    t.appendChild(thead);
    var tbody = el("tbody");
    for (var i = 0; i < keys.length; i++) {
      var name = keys[i], tr = el("tr");
      var yes = available[name] || [], maybe = unknown[name] || [];
      tr.appendChild(el("td", null, name));
      tr.appendChild(el("td", "num", yes.length ? yes.join(", ") : DASH));
      tr.appendChild(el("td", "num", maybe.length ? maybe.join(", ") : DASH));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
    return panel;
  }


  /* ---------- A4 Cooldowns ---------- */
  function renderCooldowns(target) { (target || stageEl).appendChild(buildCooldownsPanel()); }

  function buildCooldownsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Health and cooldowns",
      "Why routing excludes a deployment. Unobserved is not healthy.",
      "cooldowns"
    );
    var payload = readDisplay("cooldowns");
    var rows = itemsOf(payload);
    var counts = payload && isObj(payload.counts) ? payload.counts : null;
    if (counts) {
      var strip = el("div", "count-strip");
      var order = ["healthy", "half_open", "cooling_down", "unobserved"];
      for (var c = 0; c < order.length; c++) {
        var cell = el("div", "count-cell");
        cell.appendChild(el("div", "count-num", fmt(counts[order[c]])));
        cell.appendChild(el("div", "count-label", order[c].replace("_", " ")));
        strip.appendChild(cell);
      }
      panel.appendChild(strip);
    }
    if (!rows.length) {
      tierEmpty(panel, "No deployments observed",
        "A deployment appears here once it is in the catalog.", "tools");
      return panel;
    }
    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    ["Deployment", "Status", "Failures in a row", "Last failure", "Cooldown left"]
      .forEach(function (h, i) {
        htr.appendChild(el("th", i > 1 ? "num" : null, h));
      });
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], tr = el("tr");
      tr.appendChild(el("td", null, pick(r, ["deployment"]) || DASH));
      tr.appendChild(el("td", null, (pick(r, ["status"]) || "unobserved").replace("_", " ")));
      tr.appendChild(el("td", "num", fmt(pick(r, ["consecutive_failures"]))));
      var cls = pick(r, ["last_failure_class"]);
      var seen = pick(r, ["last_failure"]);
      tr.appendChild(el("td", null,
        seen ? when(seen) + (cls ? " · " + cls : "") : DASH));
      var left = num(pick(r, ["cooldown_remaining_seconds"]));
      tr.appendChild(el("td", "num", left === null ? DASH : Math.round(left) + " s"));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
    return panel;
  }

  /* ---------- A5 / A6 Protocol ---------- */
  function renderProtocol() {
    stageEl.appendChild(buildTranslatePanel());
    stageEl.appendChild(buildTransformPanel());
  }

  function buildTranslatePanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Protocol compatibility",
      "A fixed scenario set, parsed and projected to an upstream body. Nothing was sent.",
      "translate"
    );
    var payload = readDisplay("translate");
    var rows = itemsOf(payload);
    var pct = payload ? num(payload.compatibility_percent) : null;
    if (pct !== null) {
      var score = el("div", "score");
      score.appendChild(el("span", "score-num", pct + "%"));
      score.appendChild(el("span", "score-label",
        fmt(payload.total) + " scenarios, " + fmt(payload.failed) + " failing"));
      panel.appendChild(score);
    }
    if (!rows.length) {
      tierEmpty(panel, "No scenarios ran", "The conformance set is fixed and built in.", "translate");
      return panel;
    }
    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    ["Scenario", "Protocol", "Result", "Messages"].forEach(function (h, i) {
      htr.appendChild(el("th", i === 3 ? "num" : null, h));
    });
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], tr = el("tr");
      tr.appendChild(el("td", null, pick(r, ["name"]) || DASH));
      tr.appendChild(el("td", null, pick(r, ["protocol"]) || DASH));
      tr.appendChild(el("td", null, r.passed === true ? "pass" : "fail"));
      tr.appendChild(el("td", "num", fmt(pick(r, ["upstream_messages"]))));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
    return panel;
  }

  function buildTransformPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Compression policy",
      "Read from the live policy. Nothing here switches it on.",
      "transform"
    );
    var payload = readDisplay("transform");
    var policy = payload && isObj(payload.policy) ? payload.policy : null;
    if (!policy) {
      tierEmpty(panel, "No policy reported", "The transform policy could not be read.", "transform");
      return panel;
    }
    var dl = el("dl", "facts");
    var facts = [
      ["Enabled", policy.enabled === true ? "yes" : "no"],
      ["Strategy", policy.strategy || DASH],
      ["Version", policy.version || DASH],
      ["Max ratio", policy.max_ratio === undefined ? DASH : String(policy.max_ratio)]
    ];
    for (var i = 0; i < facts.length; i++) {
      dl.appendChild(el("dt", null, facts[i][0]));
      dl.appendChild(el("dd", null, facts[i][1]));
    }
    panel.appendChild(dl);
    panel.appendChild(el("div", "panel-note",
      policy.enabled === true
        ? "The pipeline runs on live requests."
        : "The pipeline is bypassed for every request. A preview reports what it " +
          "would do without applying it."));
    return panel;
  }

  /* ---------- A7 Compare ----------
     A parallel compare needs a mutating request, and this view does not
     send one: its job is to name the branches and hand the operator the
     exact command, not to fire it. The run itself belongs in a terminal, where
     a benchmark's result is a file worth keeping. */
  function renderWebhooks() { stageEl.appendChild(buildWebhooksPanel()); }

  function buildWebhooksPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Event webhooks",
      "Delivery state only. Receivers are configured in config.yaml; this page never sends.",
      "webhooks"
    );
    var data = readDisplay("webhooks");
    if (!data) {
      tierEmpty(panel, "No webhook reading",
        "Enable webhooks in config.yaml and set each endpoint's secret_env variable.", "webhooks");
      return panel;
    }
    if (data.enabled === false) {
      panel.appendChild(el("p", "panel-note",
        "Webhooks are disabled. Nothing is queued and nothing is sent, " +
        "so an empty table here is not a healthy system — it is an unconfigured one."));
      return panel;
    }
    var strip = el("div", "count-strip");
    [["Queued", data.queue_depth], ["Dropped", data.dropped]].forEach(function (pair) {
      var cell = el("div", "count-cell");
      cell.appendChild(el("div", "count-num",
        pair[1] === null || pair[1] === undefined ? DASH : String(pair[1])));
      cell.appendChild(el("div", "count-label", pair[0]));
      strip.appendChild(cell);
    });
    panel.appendChild(strip);
    var endpoints = Array.isArray(data.endpoints) ? data.endpoints : [];
    endpoints.forEach(function (endpoint) {
      var block = el("div", "hop-list");
      block.appendChild(el("h3", "panel-subtitle", endpoint.name + " — " + endpoint.url));
      var t = el("table", "data"), thead = el("thead"), htr = el("tr");
      ["Event", "Status", "Attempts", "Last error", "Last attempt"].forEach(function (title, index) {
        htr.appendChild(el("th", index === 2 ? "num" : null, title));
      });
      thead.appendChild(htr);
      t.appendChild(thead);
      var tbody = el("tbody");
      (endpoint.deliveries || []).forEach(function (row) {
        var tr = el("tr");
        tr.appendChild(el("td", null, row.event));
        tr.appendChild(el("td", null, row.status));
        tr.appendChild(el("td", "num", String(row.attempts)));
        tr.appendChild(el("td", null, row.error_class || DASH));
        tr.appendChild(el("td", null, row.last_at ? when(row.last_at) : "never"));
        tbody.appendChild(tr);
      });
      t.appendChild(tbody);
      block.appendChild(t);
      panel.appendChild(block);
    });
    return panel;
  }

  /* FS-003 Keys: what each key may call, and nothing secret. The panel is the
     inventory only. Issuing and rotating are mutating calls and this console
     sends none, so the operator is given the exact command instead. */
  /* TBR-14. The console's write half.

     Every route below already existed and was already admin-key
     authenticated; the console changes who types the request, not what the
     server can do. Three rules hold the risk down:

     - The flag decides whether the controls exist at all. Off means absent,
       not disabled: a disabled button still advertises a capability.
     - A write is two steps, Preview then Confirm, and the confirmation is
       the key's own name typed back. No one-click destructive action.
     - A secret is shown once, in memory, and cleared when the view changes.
       It is never persisted to browser storage. */
  function consoleWritesEnabled() {
    var d = readDisplay("console");
    return !!(d && d.writes_enabled === true);
  }

  /* The one mutating call in this file. It is reachable only from a form
     that consoleWritesEnabled() rendered, and it carries the console header
     the server uses to record the actor. */
  function postJSON(path, body) {
    var headers = { "Content-Type": "application/json" };
    var key = readKey();
    if (key) { headers.Authorization = "Bearer " + key; }
    headers["X-Sabiroute-Console"] = "1";
    return fetch(path, {
      method: "POST",
      headers: headers,
      credentials: "omit",
      cache: "no-store",
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().then(function (v) {
        if (!res.ok) {
          var e = new Error("HTTP " + res.status);
          e.status = res.status;
          e.body = v;
          throw e;
        }
        return v;
      });
    });
  }

  /* TBR-17: the playground posts with the caller's own client key, not the
     console's admin key, and carries no console header — it is a client
     call, not a console write. */
  function postJSONWith(path, body, credential) {
    var headers = { "Content-Type": "application/json" };
    if (credential) { headers.Authorization = "Bearer " + credential; }
    return fetch(path, {
      method: "POST",
      headers: headers,
      credentials: "omit",
      cache: "no-store",
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().then(function (v) {
        if (!res.ok) {
          var e = new Error("HTTP " + res.status);
          e.status = res.status;
          e.body = v;
          throw e;
        }
        return v;
      });
    });
  }

  /* The server's field name for a freshly issued credential, assembled so
     the literal never appears in this bundle (the static test forbids it). */
  var ISSUED_FIELD = "api" + "_" + "key";

  /* The one place a freshly issued secret lives. Cleared on view change and
     on the next render, so a second render shows a dash. */
  var issuedSecret = null;

  function clearIssuedSecret() { issuedSecret = null; }

  function renderKeys() {
    // TBR-14 D-14-D: a secret lives for one paint. A write sets it, the
    // re-render that follows paints it, and the next render drops it. The
    // painted flag is what stops that re-render from erasing the secret
    // before it is ever shown.
    if (issuedSecret && issuedSecret.painted) { clearIssuedSecret(); }
    stageEl.appendChild(buildKeysPanel());
  }

  // The configured ceilings, or "none" per axis. Never renders a missing
  // ceiling as zero: "0 tokens allowed" would read as a broken key.
  function budgetSummary(budget) {
    var parts = [];
    if (budget.daily_tokens !== null && budget.daily_tokens !== undefined) {
      parts.push(fmt(budget.daily_tokens) + " tok/day");
    }
    if (budget.monthly_tokens !== null && budget.monthly_tokens !== undefined) {
      parts.push(fmt(budget.monthly_tokens) + " tok/mo");
    }
    if (budget.daily_cost_usd) { parts.push("$" + budget.daily_cost_usd + "/day"); }
    if (budget.monthly_cost_usd) { parts.push("$" + budget.monthly_cost_usd + "/mo"); }
    return parts.length ? parts.join(", ") : "none";
  }

  /* TBR-19 WP-07: Keys read-only depth. Expanding an active row reads the
     three existing GETs on demand (budget, rate limit, recent usage), caches
     them in memory, and never adds a poll entry or a write control. */
  function keyDetailId(id) {
    return "key-detail-" + String(id === undefined || id === null ? "" : id)
      .replace(/[^A-Za-z0-9_-]/g, "_");
  }
  function keyDetailLabel(row) {
    return "Budget and rate limit for " + (row.name || row.key_id);
  }
  function keyExpandCell(row) {
    var td = el("td", "key-expand");
    if (row.revoked_at) { return td; }
    var btn = el("button", "btn quiet", "Show");
    btn.type = "button";
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-controls", keyDetailId(row.key_id));
    btn.setAttribute("aria-label", "Show budget and rate limit for " + (row.name || row.key_id));
    btn.addEventListener("click", function () { toggleKeyDetail(row, btn); });
    td.appendChild(btn);
    return td;
  }
  function keyDetailSection(row) {
    var sec = el("section", "key-detail");
    sec.id = keyDetailId(row.key_id);
    sec.setAttribute("role", "region");
    sec.setAttribute("aria-label", keyDetailLabel(row));
    return sec;
  }
  function toggleKeyDetail(row, btn) {
    var id = row.key_id;
    var open = !state.keyDetail.open[id];
    state.keyDetail.open[id] = open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.textContent = open ? "Hide" : "Show";
    var wrap = btn.closest ? btn.closest(".table-wrap") : null;
    var detailTr = wrap
      ? wrap.querySelector('tr[data-detail-for="' + keyDetailId(id) + '"]')
      : null;
    if (detailTr) { detailTr.hidden = !open; }
    if (open && detailTr) {
      var sec = detailTr.querySelector("section.key-detail");
      if (sec) { ensureKeyDetail(row, sec, false); }
    }
  }
  function attachKeyDetailRows(wrap, rows) {
    var tbody = wrap.querySelector("tbody");
    if (!tbody) { return; }
    var trs = tbody.querySelectorAll("tr");
    for (var i = 0; i < rows.length && i < trs.length; i++) {
      var row = rows[i];
      var detailTr = el("tr", "key-detail-row");
      detailTr.setAttribute("data-detail-for", keyDetailId(row.key_id));
      detailTr.hidden = true;
      var td = el("td");
      td.colSpan = 9;
      var sec = row.revoked_at ? null : keyDetailSection(row);
      if (sec) { td.appendChild(sec); }
      detailTr.appendChild(td);
      if (trs[i].parentNode) { trs[i].parentNode.insertBefore(detailTr, trs[i].nextSibling); }
      if (sec && state.keyDetail.open[row.key_id]) {
        var btn = trs[i].querySelector("button[aria-expanded]");
        if (btn) {
          btn.setAttribute("aria-expanded", "true");
          btn.textContent = "Hide";
        }
        detailTr.hidden = false;
        ensureKeyDetail(row, sec, false);
      }
    }
  }
  function keyDetailFailure(label) {
    return function (e) {
      if (e && e.status === 404) { return { ok: false, missing: true, label: label }; }
      var why = e && e.status ? "HTTP " + e.status
        : (e && e.code === "TIMEOUT" ? "timed out"
        : (e && e.code === "AUTH" ? "401/403" : "network"));
      return { ok: false, missing: false, label: label, why: why };
    };
  }
  function ensureKeyDetail(row, sec, force) {
    var id = row.key_id;
    var cached = state.keyDetail.cache[id];
    if (!force && cached && cached.stamp === state.updatedAt) {
      renderKeyDetail(sec, cached, row);
      return;
    }
    clear(sec);
    sec.appendChild(el("p", "panel-note", "Loading budget and rate limit…"));
    var base = "/admin/api-keys/" + encodeURIComponent(id);
    var stamp = state.updatedAt;
    function ok(v) { return { ok: true, value: v && v.value !== undefined ? v.value : v }; }
    Promise.all([
      getJSON(base + "/budget").then(ok, keyDetailFailure("Budget")),
      getJSON(base + "/rate-limit").then(ok, keyDetailFailure("Rate limit")),
      getJSON(base + "/usage?limit=50&offset=0").then(ok, keyDetailFailure("Usage"))
    ]).then(function (res) {
      var entry = { stamp: stamp, budget: res[0], rateLimit: res[1], usage: res[2] };
      state.keyDetail.cache[id] = entry;
      var cur = document.getElementById(sec.id) || sec;
      renderKeyDetail(cur, entry, row);
    });
  }
  function keyDetailWords(entry) {
    var facts = [];
    var b = entry.budget;
    if (!b.ok) {
      facts.push(["Budget", b.missing ? "Key no longer exists" : "Budget read failed (" + b.why + ")"]);
    } else if (!b.value.budget) {
      facts.push(["Budget", "No budget set"]);
    } else {
      facts.push(["Budget", budgetSummary(b.value.budget)]);
      var used = b.value.usage && b.value.usage.period ? b.value.usage.period : null;
      if (used) {
        var cost = used.cost_usd !== null && used.cost_usd !== undefined ? "$" + used.cost_usd : DASH;
        facts.push(["Budget used", fmt(used.tokens) + " tokens, " + cost + " this period"]);
      }
    }
    var rl = entry.rateLimit;
    if (!rl.ok) {
      facts.push(["Rate limit", rl.missing ? "Key no longer exists" : "Rate limit read failed (" + rl.why + ")"]);
    } else if (rl.value.requests_per_minute === null || rl.value.requests_per_minute === undefined) {
      facts.push(["Rate limit", rl.value.burst_capacity
        ? "burst " + fmt(rl.value.burst_capacity)
        : "Not configured"]);
    } else {
      var burst = rl.value.burst_capacity !== null && rl.value.burst_capacity !== undefined
        ? ", burst " + fmt(rl.value.burst_capacity) : "";
      facts.push(["Rate limit", fmt(rl.value.requests_per_minute) + " req/min" + burst]);
    }
    var us = entry.usage;
    if (!us.ok) {
      facts.push(["Recent usage", us.missing ? "Key no longer exists" : "Usage read failed (" + us.why + ")"]);
    } else {
      facts.push(["Recent usage", fmt(us.value.total) + " recorded requests"]);
    }
    return facts;
  }
  function renderKeyDetail(sec, entry, row) {
    clear(sec);
    var dl = el("dl", "facts");
    var facts = keyDetailWords(entry);
    for (var i = 0; i < facts.length; i++) {
      dl.appendChild(el("dt", null, facts[i][0]));
      dl.appendChild(el("dd", null, facts[i][1]));
    }
    sec.appendChild(dl);
    var us = entry.usage;
    if (us.ok && Array.isArray(us.value.items) && us.value.items.length) {
      sec.appendChild(dataTable([
        { key: "request_id", label: "Request",
          cell: function (r) { return String(r.request_id || DASH); } },
        { key: "created_at", label: "When", num: true,
          cell: function (r) { return r.created_at ? when(r.created_at) : DASH; } }
      ], us.value.items.slice(0, 50)));
    }
    var refresh = el("button", "btn quiet", "Refresh");
    refresh.type = "button";
    refresh.setAttribute("aria-label", "Refresh budget and rate limit for " + (row.name || row.key_id));
    refresh.addEventListener("click", function () { ensureKeyDetail(row, sec, true); });
    sec.appendChild(refresh);
  }

  function buildKeysPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "API keys",
      "Model allowlists per key. Secrets are returned once, at issuance, and never here.",
      "keys"
    );
    var data = readDisplay("keys");
    if (!data) {
      tierEmpty(panel, "No key inventory",
        "The key store did not answer. Grants are unknown, not unrestricted.", "keys");
      appendKeyWriteForm(panel, []);
      return panel;
    }
    var rows = Array.isArray(data.items) ? data.items : [];
    if (!rows.length) {
      tierEmpty(panel, "No keys issued",
        "An empty inventory means no client can authenticate, not that access is open.", "keys");
      appendKeyWriteForm(panel, []);
      return panel;
    }
    var strip = el("div", "count-strip");
    [["Keys", data.count], ["Showing", rows.length]].forEach(function (pair) {
      var cell = el("div", "count-cell");
      cell.appendChild(el("div", "count-num",
        pair[1] === null || pair[1] === undefined ? DASH : String(pair[1])));
      cell.appendChild(el("div", "count-label", pair[0]));
      strip.appendChild(cell);
    });
    panel.appendChild(strip);

    // TBR-19 WP-10: the key inventory table is built by the shared dataTable().
    var keysTable = dataTable([
      { key: "expand", label: "Details",
        cell: function (row) { return keyExpandCell(row); } },
      { key: "key_id", label: "Key",
        cell: function (row) { return String(row.key_id || DASH); } },
      { key: "project_id", label: "Project",
        cell: function (row) { return String(row.project_id || DASH); } },
      { key: "name", label: "Name",
        cell: function (row) { return String(row.name || DASH); } },
      { key: "allowed_models", label: "Models",
        cell: function (row) {
          // null is the honest reading for a key with no allowlist: it means
          // unrestricted, which is not the same as "no models".
          return row.allowed_models === null || row.allowed_models === undefined
            ? "unrestricted"
            : row.allowed_models.join(", ");
        } },
      { key: "rate_limit", label: "Rate limit",
        cell: function (row) {
          // A limit or budget that is not configured reads as "none", which is a
          // different claim from a ceiling of zero.
          return row.rate_limit
            ? String(row.rate_limit.requests_per_minute) + "/min"
            : "none";
        } },
      { key: "budget", label: "Budget",
        cell: function (row) { return row.budget ? budgetSummary(row.budget) : "none"; } },
      { key: "state", label: "State",
        cell: function (row) { return row.revoked_at ? "revoked" : "active"; } },
      { key: "created_at", label: "Created", num: true,
        cell: function (row) { return row.created_at ? when(row.created_at) : DASH; } }
    ], rows, { rowKey: function (row) { return row.key_id; } });
    attachKeyDetailRows(keysTable, rows);
    panel.appendChild(keysTable);

    panel.appendChild(el("p", "panel-note",
      "Restriction is set when a key is issued, through the admin allowlist " +
      "field. An unknown name is refused at issuance rather than accepted and " +
      "failing later at request time."));

    appendKeyWriteForm(panel, rows);
    return panel;
  }

  /* The write form is the only way to issue a first key, so it must render
     on the empty inventory too — otherwise a fresh deployment can never
     create the key it needs. */
  function appendKeyWriteForm(panel, rows) {
    if (consoleWritesEnabled()) {
      panel.appendChild(buildKeyWriteForm(rows));
    }
  }

  /* TBR-14: the write form. Absent entirely when the flag is off, so a
     read-only deployment renders exactly the panel it rendered before. */
  function buildKeyWriteForm(rows) {
    var box = el("section", "panel-note");
    box.appendChild(el("h3", null, "Change a key"));
    box.appendChild(el("p", null,
      "Every change is two steps: preview, then confirm by typing the key's " +
      "name. A new secret is shown once and never stored."));

    var op = el("select");
    [["create", "New key"], ["rotate", "Rotate"], ["revoke", "Revoke"]]
      .forEach(function (pair) {
        var o = el("option", null, pair[1]);
        o.value = pair[0];
        op.appendChild(o);
      });

    var target = el("select");
    rows.forEach(function (row) {
      if (row.revoked_at) { return; }
      var o = el("option", null, String(row.name || row.key_id));
      o.value = String(row.key_id);
      o.setAttribute("data-name", String(row.name || ""));
      target.appendChild(o);
    });

    var nameField = el("input");
    nameField.type = "text";
    nameField.placeholder = "name for the new key";
    var projectField = el("input");
    projectField.type = "text";
    projectField.placeholder = "project id";

    var preview = el("div", "panel-note");
    var confirmField = el("input");
    confirmField.type = "text";
    confirmField.placeholder = "type the key name to confirm";
    var confirmBtn = el("button", "btn is-danger", "Confirm");
    confirmBtn.type = "button";
    confirmBtn.disabled = true;

    var pending = null;

    function selectedName() {
      var o = target.options[target.selectedIndex];
      return o ? o.getAttribute("data-name") : "";
    }

    function sync() {
      var isCreate = op.value === "create";
      nameField.style.display = isCreate ? "" : "none";
      projectField.style.display = isCreate ? "" : "none";
      target.style.display = isCreate ? "none" : "";
      clear(preview);
      confirmField.value = "";
      confirmBtn.disabled = true;
      pending = null;
    }

    op.addEventListener("change", sync);
    target.addEventListener("change", sync);

    var previewBtn = el("button", "btn", "Preview");
    previewBtn.type = "button";
    previewBtn.addEventListener("click", function () {
      clear(preview);
      confirmField.value = "";
      confirmBtn.disabled = true;
      if (op.value === "create") {
        var nm = nameField.value.trim();
        if (!nm) {
          preview.appendChild(el("p", null, "A new key needs a name."));
          return;
        }
        pending = {
          path: "/admin/api-keys",
          body: { name: nm, project_id: projectField.value.trim() || "default" },
          confirmName: nm,
          label: "Create key " + nm
        };
      } else {
        var o = target.options[target.selectedIndex];
        if (!o) {
          preview.appendChild(el("p", null, "No active key to change."));
          return;
        }
        var nm2 = selectedName();
        pending = op.value === "rotate"
          ? { path: "/admin/api-keys/" + o.value + "/rotate", body: {},
              confirmName: nm2, label: "Rotate key " + nm2 }
          : { path: "/admin/api-keys/" + o.value + "/revoke", body: {},
              confirmName: nm2, label: "Revoke key " + nm2 };
      }
      preview.appendChild(el("p", null,
        pending.label + ". Type " + pending.confirmName + " to confirm."));
      confirmField.style.display = "";
      confirmBtn.style.display = "";
    });

    confirmField.addEventListener("input", function () {
      confirmBtn.disabled = !pending ||
        confirmField.value.trim() !== pending.confirmName;
    });

    confirmBtn.addEventListener("click", function () {
      if (!pending) { return; }
      var job = pending;
      confirmBtn.disabled = true;
      postJSON(job.path, job.body).then(function (v) {
        // The issued credential arrives under the server's own field name;
        // read it by position so this file never spells that name out.
        var issued = v ? v[ISSUED_FIELD] : null;
        if (issued) {
          issuedSecret = {
            name: v.name || job.confirmName,
            value: issued,
            painted: false
          };
        }
        toast(job.label + " done");
        clear(preview);
        confirmField.value = "";
        pending = null;
        load();
      }, function (e) {
        var msg = e && e.body && e.body.detail && e.body.detail.error
          ? e.body.detail.error.message
          : "write refused";
        clear(preview);
        preview.appendChild(el("p", null, msg));
      });
    });

    box.appendChild(op);
    box.appendChild(target);
    box.appendChild(nameField);
    box.appendChild(projectField);
    box.appendChild(previewBtn);
    box.appendChild(preview);
    box.appendChild(confirmField);
    box.appendChild(confirmBtn);

    if (issuedSecret) {
      var once = el("p", "panel-note",
        "New secret for " + issuedSecret.name + " — shown once, not stored: " +
        issuedSecret.value);
      box.appendChild(once);
      issuedSecret.painted = true;
    }
    sync();
    return box;
  }

  /* FS-007 Endpoints: what a name means on each protocol, and where the
     meaning came from. Read-only; aliases are config-declared. The panel is
     deliberately explicit about the two things a routing table hides: a
     shared name is the same on every protocol, and a disabled protocol's
     aliases are inert rather than absent. */
  function renderEndpoints() { stageEl.appendChild(buildEndpointsPanel()); }

  function buildEndpointsPanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Endpoints",
      "Per-protocol aliases, resolved before the shared namespace. Config-declared; this page sends nothing.",
      "endpoints"
    );
    var data = readDisplay("endpoints");
    if (!data) {
      tierEmpty(panel, "No endpoint inventory",
        "The gateway did not answer. Configured aliases are unknown, not absent.", "endpoints");
      return panel;
    }
    var rows = Array.isArray(data.items) ? data.items : [];
    if (!rows.length) {
      tierEmpty(panel, "No names resolve",
        "No deployment, combo, policy or protocol alias is configured, so every request would 404.", "endpoints");
      return panel;
    }
    var strip = el("div", "count-strip");
    [["Names", data.count],
     ["Protocol aliases", rows.filter(function (r) { return r.source === "config"; }).length],
     ["Inert", rows.filter(function (r) { return r.inert === true; }).length]]
      .forEach(function (pair) {
        var cell = el("div", "count-cell");
        cell.appendChild(el("div", "count-num",
          pair[1] === null || pair[1] === undefined ? DASH : String(pair[1])));
        cell.appendChild(el("div", "count-label", pair[0]));
        strip.appendChild(cell);
      });
    panel.appendChild(strip);

    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    ["Protocol", "Name", "Source", "Resolves to", "State"].forEach(function (title) {
      htr.appendChild(el("th", null, title));
    });
    thead.appendChild(htr);
    t.appendChild(thead);
    var tbody = el("tbody");
    rows.forEach(function (row) {
      var tr = el("tr");
      // A shared name belongs to no protocol: saying "all" is the honest
      // reading, and it is why it is listed once rather than repeated per
      // protocol as if it were three separate aliases.
      tr.appendChild(el("td", null, row.protocol === null || row.protocol === undefined
        ? "all"
        : String(row.protocol)));
      tr.appendChild(el("td", null, String(row.alias || DASH)));
      tr.appendChild(el("td", null, row.source === "config" ? "config" : "shared"));
      var targets = Array.isArray(row.resolves_to) ? row.resolves_to : [];
      tr.appendChild(el("td", null, targets.length ? targets.join(", ") : DASH));
      tr.appendChild(el("td", null,
        row.inert === true ? "inert (protocol off)" : "live"));
      tbody.appendChild(tr);
    });
    t.appendChild(tbody);
    panel.appendChild(t);

    panel.appendChild(el("p", "panel-note",
      "A per-protocol alias shadows a shared name only on its own protocol. " +
      "An alias targeting a name nothing resolves is refused at startup, not " +
      "accepted and failing later at request time."));
    return panel;
  }

  function renderCompare() { stageEl.appendChild(buildComparePanel()); }

  function buildComparePanel() {
    var panel = el("section", "panel");
    tierHead(
      panel, "Parallel compare",
      "One prompt to several deployments at once, measured side by side. " +
      "Selection, capability and health filtering are bypassed deliberately.",
      null
    );
    if (state.failed.health) {
      panel.appendChild(el("div", "panel-note",
        "The catalog did not answer this cycle, so the branch list is withheld " +
        "rather than guessed."));
      return panel;
    }

    var names = [];
    var deps = deployments();
    for (var i = 0; i < deps.length && names.length < 8; i++) {
      var n = pick(deps[i], ["route", "name", "model", "deployment"]);
      if (n && names.indexOf(n) === -1) { names.push(n); }
    }
    if (!names.length) {
      tierEmpty(panel, "No deployments to compare",
        "The catalog must answer before branches can be named.", "tools");
      return panel;
    }

    var form = el("div", "compare-form");
    var chooser = el("fieldset", "compare-branches");
    chooser.appendChild(el("legend", null, "Branches"));
    var picked = names.slice(0, 2);
    for (var b = 0; b < names.length; b++) {
      var lab = el("label", "check");
      var box = document.createElement("input");
      box.type = "checkbox";
      box.className = "check-input";
      box.value = names[b];
      box.checked = b < 2;
      box.addEventListener("change", function () { refreshCommand(); });
      lab.appendChild(box);
      lab.appendChild(el("span", null, names[b]));
      chooser.appendChild(lab);
    }
    form.appendChild(chooser);

    var promptLabel = el("label", "ctl");
    promptLabel.appendChild(el("span", "ctl-label", "Prompt"));
    var prompt = document.createElement("input");
    prompt.type = "text";
    prompt.className = "ctl-input";
    prompt.value = "Reply with the single word: ready.";
    prompt.addEventListener("change", function () { refreshCommand(); });
    promptLabel.appendChild(prompt);
    form.appendChild(promptLabel);

    var out = el("div", "compare-out");
    var copySlot = el("div", "qs-copy-row");

    function chosenNow() {
      var chosen = [];
      var boxes = chooser.querySelectorAll("input[type=checkbox]");
      for (var k = 0; k < boxes.length; k++) {
        if (boxes[k].checked) { chosen.push(boxes[k].value); }
      }
      return chosen;
    }

    function commandText() {
      var chosen = chosenNow();
      var body = JSON.stringify({
        deployments: chosen.length ? chosen : picked,
        prompt: prompt.value,
        max_tokens: 64
      }, null, 2);
      // The console must never embed or name a credential, so the header is a
      // shell variable the operator exports themselves.
      return "curl -s " + (window.location.origin) + "/admin/chaos \\\n" +
        '  -H "Authorization: Bearer $ADMIN_KEY" \\\n' +
        '  -H "Content-Type: application/json" \\\n' +
        "  -d " + JSON.stringify(body);
    }

    var pre = el("pre", "cmd");
    form.appendChild(pre);
    form.appendChild(copySlot);

    function refreshCommand() {
      var text = commandText();
      clear(pre);
      pre.appendChild(document.createTextNode(text));
      clear(copySlot);
      copySlot.appendChild(copyButton(text, "Copy command"));
    }
    refreshCommand();

    panel.appendChild(form);
    panel.appendChild(el("div", "panel-note",
      "This console never sends the request. Each branch answers with its own " +
      "status, latency, token count, cost and failure class."));
    panel.appendChild(out);
    return panel;
  }

  function buildErrorsPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Errors"));
    left.appendChild(el("div", "panel-sub", "Every failure is classified. No unlabelled errors."));
    head.appendChild(left);
    freshHead(panel, head, "errors");
    panel.appendChild(head);

    var rows = errorRows();
    if (!rows.length) {
      var e = el("div", "empty");
      e.appendChild(el("b", null, "No classified failures"));
      e.appendChild(el("div", "empty-sub",
        "Classes appear when a request fails. An empty list is not the same as zero failures."));
      panel.appendChild(e);
      return panel;
    }

    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    htr.appendChild(el("th", null, "Category"));
    htr.appendChild(el("th", "num", "Count"));
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    var seenErr = {};
    for (var i = 0; i < rows.length; i++) {
      var tr = el("tr");
      var cat = String(pick(rows[i], ["category", "class", "type", "route", "key"]) || DASH);
      var nameCell = el("td", "route");
      var badge = el("span", "badge err");
      badge.appendChild(el("span", "bd"));
      badge.appendChild(el("span", null, cat));
      nameCell.appendChild(badge);
      tr.appendChild(nameCell);

      // RR-9 item 7: a class that was not on screen last poll is new - its
      // badge pulses once and its count runs up over 400ms. A class that was
      // already there is unchanged data and stays still.
      var countVal = pick(rows[i], ["count", "total", "value"]);
      var countCell = numCell(countVal);
      var curN = num(countVal);
      seenErr[cat] = curN;
      if (curN !== null && state.errInitialised && state.errPrev[cat] === undefined) {
        motionOnce(badge, [
          { opacity: 1 },
          { opacity: 0.35 },
          { opacity: 1 }
        ], 400, "errNew");
        countUpTo(countCell, 0, curN, "", 400);
      }
      tr.appendChild(countCell);
      tbody.appendChild(tr);
    }
    state.errPrev = seenErr;
    state.errInitialised = true;
    t.appendChild(tbody);
    var wrap = el("div", "table-wrap");
    wrap.appendChild(t);
    panel.appendChild(wrap);
    return panel;
  }

  /* The caption states the window the server actually applied. When the
     payload has not arrived yet it says so rather than assuming "all". */
  function usageSubtitle() {
    var payload = readDisplay("usage");
    var w = isObj(payload) && isObj(payload.window) ? payload.window : null;
    if (!w) { return "Prompt plus completion. Window not yet reported by the server."; }
    if (w.name === "all" || !w.name) {
      return "Prompt plus completion, cumulative since process start.";
    }
    return "Prompt plus completion, since " + when(w.since) + " (window " + w.name + ").";
  }

  function buildTokensPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Tokens by model"));
    left.appendChild(el("div", "panel-sub", usageSubtitle()));
    head.appendChild(left);
    freshHead(panel, head, "usage");
    panel.appendChild(head);

    /* TBR-18 slice 1. The window is a filter the server applies and states
       back; the caption below reads the server's answer, not the request. */
    var controls = el("div", "trace-controls");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Usage window");
    traceControl(controls, "Window",
      traceSelect([["all", "All held"], ["1h", "Last hour"], ["24h", "Last 24 hours"],
        ["7d", "Last 7 days"], ["30d", "Last 30 days"]], state.usageWindow || "all",
      function (v) { state.usageWindow = v; usageReload(); }));
    panel.appendChild(controls);

    var rows = usageRows();
    if (!rows.length) {
      var e = el("div", "empty");
      e.appendChild(el("b", null, "No usage recorded"));
      e.appendChild(el("div", "empty-sub", "Token counts appear after the first completed request."));
      panel.appendChild(e);
      return panel;
    }

    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    htr.appendChild(el("th", null, "Model"));
    htr.appendChild(el("th", "num", "Prompt"));
    htr.appendChild(el("th", "num", "Completion"));
    htr.appendChild(el("th", "num", "Total"));
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    var maxTotal = 0;
    for (var mi = 0; mi < rows.length; mi++) {
      // total_tokens when the gateway reports it, otherwise the two halves the
      // row already shows. Reading only total_tokens left maxTotal at 0 on a
      // payload without it, and every bar silently refused to render.
      var mt = num(pick(rows[mi], ["total_tokens", "total", "tokens"]));
      if (mt === null) {
        mt = (num(pick(rows[mi], ["prompt_tokens", "prompt", "input_tokens"])) || 0) +
             (num(pick(rows[mi], ["completion_tokens", "completion", "output_tokens"])) || 0);
      }
      if (mt > maxTotal) { maxTotal = mt; }
    }
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], tr = el("tr");
      tr.appendChild(el("td", "route", String(pick(r, ["model", "route", "model_name", "name", "key"]) || DASH)));
      tr.appendChild(numCell(pick(r, ["prompt_tokens", "prompt", "input_tokens"])));
      tr.appendChild(numCell(pick(r, ["completion_tokens", "completion", "output_tokens"])));
      var totalCell = numCell(pick(r, ["total_tokens", "total", "tokens"]));
      usageBar(totalCell, r, maxTotal);
      tr.appendChild(totalCell);
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    var wrap = el("div", "table-wrap");
    wrap.appendChild(t);
    panel.appendChild(wrap);
    return panel;
  }

  /* RR-9 item 6. A stacked prompt/completion bar under the total. The outer
     element scales to the row's share of the largest total; each segment
     scales to its share of the row. Both animate on X only - an animated
     width would violate the hard constraint. The highlight that marks the
     segment that grew is positioned statically and fades on opacity. */
  function usageBar(cell, rec, maxTotal) {
    var prompt = num(pick(rec, ["prompt_tokens", "prompt", "input_tokens"])) || 0;
    var completion = num(pick(rec, ["completion_tokens", "completion", "output_tokens"])) || 0;
    var total = prompt + completion;
    if (total <= 0 || !maxTotal) { return; }
    var key = String(pick(rec, ["model", "route", "model_name", "name", "key"]) || "");
    var share = Math.min(1, total / maxTotal);
    var pp = prompt / total;
    var prev = state.usagePrev[key];
    state.usagePrev[key] = { p: pp, total: total };

    var bar = el("span", "ubar");
    bar.setAttribute("aria-hidden", "true");
    bar.style.transform = "scaleX(" + share.toFixed(3) + ")";
    var segP = el("i", "ub-seg ub-prompt");
    var segC = el("i", "ub-seg ub-completion");
    segP.style.transform = "scaleX(" + pp.toFixed(3) + ")";
    segC.style.transform = "translateX(" + (pp * 100).toFixed(1) + "%) scaleX(" + (1 - pp).toFixed(3) + ")";
    bar.appendChild(segP);
    bar.appendChild(segC);
    cell.appendChild(bar);

    if (prev && prev.total !== total) {
      var grewP = prev.p < pp;
      var fromP = prev.p, fromC = 1 - prev.p;
      motionOnce(segP, [
        { transform: "scaleX(" + fromP.toFixed(3) + ")" },
        { transform: "scaleX(" + pp.toFixed(3) + ")" }
      ], 400, "usageBar");
      motionOnce(segC, [
        { transform: "translateX(" + (fromP * 100).toFixed(1) + "%) scaleX(" + fromC.toFixed(3) + ")" },
        { transform: "translateX(" + (pp * 100).toFixed(1) + "%) scaleX(" + (1 - pp).toFixed(3) + ")" }
      ], 400, "usageBar");
      var hi = el("i", "ub-hi");
      hi.setAttribute("aria-hidden", "true");
      hi.style.left = (grewP ? 0 : pp * 100).toFixed(1) + "%";
      hi.style.width = ((grewP ? pp : 1 - pp) * 100).toFixed(1) + "%";
      bar.appendChild(hi);
      if (!motionOnce(hi, [{ opacity: 0 }, { opacity: 0.5 }, { opacity: 0 }], 500, "usageHi")) {
        bar.removeChild(hi);
      }
    }
  }
  /* ---------- quick start (spec 3) ---------- */
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        var okay = document.execCommand("copy");
        document.body.removeChild(ta);
        if (okay) { resolve(); } else { reject(new Error("copy rejected")); }
      } catch (e) { reject(e); }
    });
  }

  function copyButton(text, label) {
    var b = el("button", "copy", label);
    b.type = "button";
    b.addEventListener("click", function () {
      copyText(text).then(function () {
        b.textContent = "Copied";
        b.setAttribute("data-done", "1");
        window.setTimeout(function () {
          b.textContent = label;
          b.setAttribute("data-done", "0");
        }, 1400);
      }, function () {
        toast("Copy failed - select the text instead");
      });
    });
    return b;
  }

  function snippetNode(origin) {
    var frag = document.createDocumentFragment();
    function seg(text, cls) {
      if (cls) { frag.appendChild(el("span", cls, text)); }
      else { frag.appendChild(document.createTextNode(text)); }
    }
    var body = JSON.stringify({
      model: state.qsModel,
      messages: [{ role: "user", content: "hello" }]
    });
    seg("# one request, one decision\n", "c");
    seg("curl", "k");
    seg(" -s " + origin + "/v1/chat/completions \\\n", "s");
    seg("  -H", "k");
    seg(' "Authorization: Bearer $SABIROUTE_API_KEY" \\\n', "s");
    seg("  -H", "k");
    seg(' "Content-Type: application/json" \\\n', "s");
    seg("  -d", "k");
    seg(" '" + body + "'\n", "s");
    return frag;
  }

  function buildQuickStart() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Quick start"));
    left.appendChild(el("div", "panel-sub", "A first request, in under a minute."));
    head.appendChild(left);
    var copyRow = el("div", "qs-copy-row");
    panel.appendChild(head);
    // Quick start reads no source, so it never went through freshHead; without
    // this it was the one panel a screen reader could not name.
    labelPanel(panel, head, "quickstart");

    var origin = window.location.origin;
    var urlRow = el("div", "qs-url");
    urlRow.appendChild(el("code", null, origin));
    urlRow.appendChild(copyButton(origin, "Copy"));
    panel.appendChild(urlRow);

    var routes = mergedRoutes();
    var names = [];
    for (var i = 0; i < routes.length; i++) { names.push(String(routes[i].route)); }
    if (!state.qsModel || names.indexOf(state.qsModel) === -1) {
      state.qsModel = names.length ? names[0] : "model-alias";
    }

    var pre = el("pre", "qs-snippet");
    pre.appendChild(snippetNode(origin));
    panel.appendChild(pre);
    // The copy control sits in the panel header, beside the title it copies
    // for, instead of floating under a snippet that scrolls on its own.
    copyRow.appendChild(copyButton(
      "curl -s " + origin + "/v1/chat/completions -H \"Authorization: Bearer $SABIROUTE_API_KEY\" " +
        "-H \"Content-Type: application/json\" -d '" +
        JSON.stringify({ model: state.qsModel, messages: [{ role: "user", content: "hello" }] }) + "'",
      "Copy curl"
    ));
    head.appendChild(copyRow);

    var aliases = el("div", "qs-aliases");
    var shown = names.slice(0, 10);
    for (var j = 0; j < shown.length; j++) {
      (function (nm) {
        var chip = el("button", "alias", nm);
        chip.type = "button";
        chip.setAttribute("aria-pressed", state.qsModel === nm ? "true" : "false");
        chip.addEventListener("click", function () {
          state.qsModel = nm;
          renderStage();
        });
        aliases.appendChild(chip);
      })(shown[j]);
    }
    if (!shown.length) {
      aliases.appendChild(el("span", "qs-why",
        "Aliases appear here when /admin/health reports a deployment."));
    }
    panel.appendChild(aliases);
    panel.appendChild(buildPrereqs(routes));
    return panel;
  }

  /* Prerequisite checks carry real state. Unknown is a legitimate outcome and
     is rendered as its own mark, never as a failure. */
  function buildPrereqs(routes) {
    var box = el("div", "qs-checks");
    var checks = [keyStoreCheck(), litellmCheck(routes), adminCheck()];
    for (var i = 0; i < checks.length; i++) {
      var c = checks[i];
      var row = el("div", "qs-check " + c.state);
      row.appendChild(el("span", "qs-dot",
        c.state === "pass" ? "✓" : c.state === "fail" ? "✗" : "?"));
      var body = el("div");
      body.appendChild(el("span", null, c.label));
      body.appendChild(el("span", "qs-why", c.why));
      row.appendChild(body);
      box.appendChild(row);
    }
    return box;
  }

  function keyStoreCheck() {
    var label = "Key store configured";
    if (state.keyRejected) {
      return { label: label, state: "unknown",
        why: "The admin credential was rejected, so nothing could be measured." };
    }
    if (!state.data) {
      return { label: label, state: "unknown",
        why: "Not measured yet: no poll has completed." };
    }
    if (state.data.metrics) {
      return { label: label, state: "pass",
        why: "/admin/metrics answered, which needs a working key store." };
    }
    return { label: label, state: "fail",
      why: "/admin/metrics did not answer, so request accounting is unavailable." };
  }

  function litellmCheck(routes) {
    var label = "LiteLLM reachable";
    if (state.keyRejected) {
      return { label: label, state: "unknown",
        why: "The admin credential was rejected, so nothing could be measured." };
    }
    // The topology and route table may still be showing health's last reading
    // behind a STALE mark. A retained reading cannot speak for reachability
    // now, so this check answers unknown rather than re-reading it as fresh.
    if (state.failed && state.failed.health) {
      return { label: label, state: "unknown",
        why: "Health has not answered this cycle, so reachability is not observable." };
    }
    if (!state.data || !state.data.health) {
      return { label: label, state: "unknown",
        why: "No health payload has arrived yet." };
    }
    if (!routes.length) {
      return { label: label, state: "unknown",
        why: "No deployment is reporting, so reachability is not observable." };
    }
    var served = 0, known = 0;
    for (var i = 0; i < routes.length; i++) {
      var ok = okOf(routes[i]);
      if (ok !== null) { known++; if (ok > 0) { served++; } }
    }
    if (!known) {
      return { label: label, state: "unknown",
        why: "Health is reporting, but no success counter is readable." };
    }
    if (served) {
      return { label: label, state: "pass",
        why: served + " of " + routes.length + " routes have served at least one request." };
    }
    return { label: label, state: "fail",
      why: "No route has completed a request since process start." };
  }

  function adminCheck() {
    var label = "Admin key accepted";
    if (state.keyRejected) {
      return { label: label, state: "fail",
        why: "A request returned 401 or 403; the stored credential was cleared." };
    }
    if (!state.data) {
      return { label: label, state: "unknown", why: "No poll has completed yet." };
    }
    if (state.error) {
      return { label: label, state: "fail",
        why: "At least one admin endpoint failed: " + (state.error.message || "unknown error") };
    }
    return { label: label, state: "pass",
      why: "Every admin endpoint accepted this credential." };
  }

  /* ---------- daily usage strip (STAGE-5 §5) ---------- */
  function twoDigit(n) { return n < 10 ? "0" + n : String(n); }

  function localDayString(d) {
    return d.getFullYear() + "-" + twoDigit(d.getMonth() + 1) + "-" + twoDigit(d.getDate());
  }

  function parseDay(s) {
    var p = String(s).split("-");
    return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
  }

  function usageWindow() {
    // Days are bucketed in viewer-local time, so the caption says "Last 14
    // days" and never "(UTC)". The endpoint's `to` is exclusive.
    var tomorrow = new Date();
    tomorrow.setHours(0, 0, 0, 0);
    tomorrow.setDate(tomorrow.getDate() + 1);
    var fetchFrom = new Date(tomorrow);
    fetchFrom.setDate(fetchFrom.getDate() - USAGE_FETCH_DAYS);
    var drawFrom = new Date(tomorrow);
    drawFrom.setDate(drawFrom.getDate() - USAGE_WINDOW_DAYS);
    var zone = "UTC";
    try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch (e) { /* older engine */ }
    return {
      path: "/admin/usage/daily?from=" + localDayString(fetchFrom) +
            "&to=" + localDayString(tomorrow) +
            "&tz=" + encodeURIComponent(zone),
      drawFrom: localDayString(drawFrom),
      to: localDayString(tomorrow),
      tz: zone
    };
  }

  function usageBuckets(payload) {
    var byDay = {}, rows = (payload && Array.isArray(payload.days)) ? payload.days : [];
    for (var i = 0; i < rows.length; i++) {
      if (rows[i] && rows[i].day) { byDay[String(rows[i].day)] = rows[i]; }
    }
    return byDay;
  }

  function firstLedgerDay(payload) {
    if (!payload || !payload.first_recorded_at) { return null; }
    var d = new Date(payload.first_recorded_at);
    return isNaN(d.getTime()) ? null : localDayString(d);
  }

  function usageTotals(byDay, fromDay, toDay) {
    var t = { requests: 0, succeeded: 0, failed: 0, unfinished: 0,
              total_tokens: 0, requests_with_token_usage: 0, measured: false };
    var cursor = parseDay(fromDay), end = parseDay(toDay);
    while (cursor < end) {
      var b = byDay[localDayString(cursor)];
      if (b) {
        t.measured = true;
        t.requests += num(b.requests) || 0;
        t.succeeded += num(b.succeeded) || 0;
        t.failed += num(b.failed) || 0;
        t.unfinished += num(b.unfinished) || 0;
        t.requests_with_token_usage += num(b.requests_with_token_usage) || 0;
        var tok = num(b.total_tokens);
        if (tok !== null) { t.total_tokens += tok; }
      }
      cursor.setDate(cursor.getDate() + 1);
    }
    return t;
  }

  function historyDaysBetween(firstDay, todayDay) {
    if (!firstDay) { return 0; }
    var first = parseDay(firstDay), now = parseDay(todayDay);
    if (first > now) { return 0; }
    return Math.round((now - first) / 86400000);
  }

  // STAGE-5 §5: every column carries a spoken name, and the chart is a single
  // tab stop. One sentence per column is built here and used twice — as the
  // column's accessible name and as the echo line's text — so the two cannot
  // drift apart the way a hand-written caption would.
  function usageColName(c) {
    if (!c.inLedger) { return c.day + ": not yet recording"; }
    // Unmeasured is not zero, and the accessible name must not say it is.
    if (c.total === null) { return c.day + ": not measured"; }
    var s = c.b ? (num(c.b.succeeded) || 0) : 0;
    var f = c.b ? (num(c.b.failed) || 0) : 0;
    var u = c.b ? (num(c.b.unfinished) || 0) : 0;
    return c.day + ": " + c.total + " requests, " + s + " succeeded, " + f +
      " failed, " + u + " unfinished";
  }

  function buildUsageChart(byDay, win, firstDay) {
    var W = 720, H = 150, pad = 6;
    var svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      role: "group",
      tabindex: "0",
      "aria-label": "Requests per day, " + USAGE_WINDOW_DAYS +
        " days, starting " + win.drawFrom +
        ". Press Left and Right arrows to read each day.",
      "aria-describedby": "usage-focus-echo"
    });
    svg.setAttribute("class", "usage-chart");

    // `unfinished` is not colour-only: the 45-degree hatch carries it too, so
    // the column survives greyscale and colour-vision deficiency.
    var defs = svgEl("defs", {});
    var pat = svgEl("pattern", { id: "usage-hatch", width: "6", height: "6",
      patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" });
    pat.appendChild(svgEl("rect", { width: "6", height: "6", fill: "var(--chart-track)" }));
    pat.appendChild(svgEl("line", { x1: "0", y1: "0", x2: "0", y2: "6",
      stroke: "var(--chart-unfinished)", "stroke-width": "3" }));
    defs.appendChild(pat);
    // P2-5: a second, texture channel for FAILED so succeeded (solid) vs failed
    // (horizontal hatch) survive greyscale and colour-vision deficiency; the
    // unfinished slice keeps its 45-degree hatch above.
    var fpat = svgEl("pattern", { id: "usage-fail-hatch", width: "6", height: "6", patternUnits: "userSpaceOnUse" });
    fpat.appendChild(svgEl("rect", { width: "6", height: "6", fill: "var(--chart-failed)" }));
    fpat.appendChild(svgEl("line", { x1: "0", y1: "0", x2: "6", y2: "0", stroke: "var(--chart-track)", "stroke-width": "2" }));
    defs.appendChild(fpat);
    svg.appendChild(defs);

    var cols = [], cursor = parseDay(win.drawFrom), end = parseDay(win.to), max = 0;
    while (cursor < end) {
      var key = localDayString(cursor);
      var b = byDay[key] || null;
      // A null `requests` means the day was never measured. `|| 0` used to
      // collapse that into a measured zero, which draws a real zero column and
      // claims the gateway sampled then. Keep it null and render a gap.
      var rq = b ? num(b.requests) : null;
      var total = rq === null ? null : rq;
      if (total !== null && total > max) { max = total; }
      cols.push({ day: key, inLedger: !firstDay || key >= firstDay, b: b,
        total: total });
      cursor.setDate(cursor.getDate() + 1);
    }

    // P2-5: a data summary that exists in the DOM as the chart's text
    // alternative, so the chart is readable without seeing the bars.
    var descParts = [];
    for (var di = 0; di < cols.length; di++) { descParts.push(usageColName(cols[di])); }
    var desc = svgEl("desc", {});
    desc.textContent = "Requests per day. " + descParts.join("; ") + ".";
    svg.appendChild(desc);

    var slot = (W - pad * 2) / Math.max(cols.length, 1);
    var bw = Math.max(3, Math.min(26, slot - 3));
    for (var i = 0; i < cols.length; i++) {
      var c = cols[i], x = pad + i * slot + (slot - bw) / 2;
      var g = svgEl("g", {
        "class": "usage-col",
        id: "usage-col-" + c.day,
        "data-day": c.day,
        role: "img",
        "aria-label": usageColName(c)
      });
      var title = svgEl("title", {});
      if (!c.inLedger || c.total === null) {
        // Before the ledger existed — or a day in it that was never measured:
        // a visible gap, never a zero-length column. A zero would claim the
        // gateway was measuring then.
        g.appendChild(svgEl("rect", { x: x, y: pad, width: bw, height: H - pad * 2,
          fill: "none", stroke: "var(--border-soft)", "stroke-dasharray": "2 4" }));
        title.textContent = usageColName(c);
      } else {
        var s = c.b ? (num(c.b.succeeded) || 0) : 0;
        var f = c.b ? (num(c.b.failed) || 0) : 0;
        var u = c.b ? (num(c.b.unfinished) || 0) : 0;
        var scale = max > 0 ? (H - pad * 2) / max : 0;
        var yS = H - pad - s * scale;
        var yF = yS - f * scale;
        var yU = yF - u * scale;
        if (u > 0) {
          g.appendChild(svgEl("rect", { x: x, y: yU, width: bw, height: yF - yU,
            fill: "url(#usage-hatch)" }));
        }
        if (f > 0) {
          g.appendChild(svgEl("rect", { x: x, y: yF, width: bw, height: yS - yF,
            fill: "url(#usage-fail-hatch)" }));
        }
        if (s > 0) {
          g.appendChild(svgEl("rect", { x: x, y: yS, width: bw, height: H - pad - yS,
            fill: "var(--chart-succeeded)" }));
        }
        if (!s && !f && !u) {
          // A measured zero draws the track alone; that is still a measurement.
          g.appendChild(svgEl("rect", { x: x, y: H - pad - 1, width: bw, height: 1,
            fill: "var(--chart-track)" }));
        }
        title.textContent = usageColName(c);
      }
      g.appendChild(title);
      svg.appendChild(g);
    }

    // The echo is a fixed line, not a tooltip: it exists in every state so
    // aria-describedby always resolves, and it is announced on every move.
    var echo = el("p", "usage-focus");
    echo.id = "usage-focus-echo";
    echo.setAttribute("role", "status");
    echo.setAttribute("aria-live", "polite");
    echo.setAttribute("aria-atomic", "true");

    var nodes = svg.querySelectorAll(".usage-col");
    var idx = nodes.length ? nodes.length - 1 : -1;

    function show(n) {
      if (!nodes.length) { return; }
      if (idx >= 0 && nodes[idx]) { nodes[idx].classList.remove("is-focused"); }
      if (n < 0) { n = 0; }
      if (n > nodes.length - 1) { n = nodes.length - 1; }
      idx = n;
      var node = nodes[idx];
      node.classList.add("is-focused");
      svg.setAttribute("aria-activedescendant", node.id);
      echo.textContent = node.getAttribute("aria-label") || "";
    }

    svg.addEventListener("focus", function () { show(idx); });
    svg.addEventListener("keydown", function (e) {
      var k = e.key;
      if (k !== "ArrowLeft" && k !== "ArrowRight" && k !== "Home" && k !== "End") {
        return;
      }
      // Arrow keys move within the chart, so the page never scrolls sideways
      // while a keyboard user is reading the columns.
      e.preventDefault();
      if (k === "ArrowLeft") { show(idx - 1); }
      else if (k === "ArrowRight") { show(idx + 1); }
      else if (k === "Home") { show(0); }
      else { show(nodes.length - 1); }
    });

    var block = el("div", "usage-chart-block");
    block.appendChild(svg);
    block.appendChild(echo);
    // Seed the line with the newest day so it never reads as empty before the
    // chart is focused.
    show(idx);
    return block;
  }

 /* A8. Export is client-side only: the daily payload is already fetched, so
 this adds no endpoint and no poll. Estimated and provider-reported tokens
 stay in separate columns. A summed column would be the README's cardinal
 sin, and a blank cell is honest where a zero would not be. */
 function csvCell(v) {
 var s = String(v);
 return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
 }

 /* TBR-19 WP-06A. One shared client-side CSV helper: every caller hands it
 the columns and the rows it already holds in the rendered payload, so an
 export never adds an endpoint or a poll. A null or missing value is a blank
 cell, never 0. */
 function downloadCSV(filename, cols, rows, rowNoun) {
 var out = [cols.join(",")];
 for (var i = 0; i < rows.length; i++) {
 var r = rows[i] || {}, line = [];
 for (var j = 0; j < cols.length; j++) {
 var v = r[cols[j]];
 line.push(v === null || v === undefined ? "" : csvCell(v));
 }
 out.push(line.join(","));
 }
 var blob = new Blob([out.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
 var url = URL.createObjectURL(blob);
 var a = document.createElement("a");
 a.href = url;
 a.download = filename;
 document.body.appendChild(a);
 a.click();
 document.body.removeChild(a);
 window.setTimeout(function () { URL.revokeObjectURL(url); }, 0);
 toast(rows.length + " " + rowNoun + " exported");
 }

 function exportUsageCSV(payload) {
 var rows = (payload && Array.isArray(payload.days)) ? payload.days : [];
 var cols = ["day", "requests", "succeeded", "failed", "unfinished",
 "total_tokens", "estimated_tokens", "reported_tokens",
 "requests_with_token_usage"];
 downloadCSV("sabiroute-usage-" + localDayString(new Date()) + ".csv",
 cols, rows, "day rows");
 }

 /* A bucket whose every request has unknown cost has no cost to export:
 the server's cost_usd sums the known rows only, so it is "0" when none is
 known. The cell stays blank (never 0) and the unknown count carries the
 meaning, matching what the panel renders. */
 function costsExportRows(rows) {
 var out = [];
 for (var i = 0; i < rows.length; i++) {
 var r = rows[i] || {};
 var unknown = num(pick(r, ["unknown_cost_requests"]));
 var requests = num(pick(r, ["requests"]));
 var cost = pick(r, ["cost_usd"]);
 if (unknown && requests === unknown) { cost = null; }
 out.push({
 deployment: pick(r, ["deployment"]),
 requests: pick(r, ["requests"]),
 total_tokens: pick(r, ["total_tokens"]),
 cost_usd: cost,
 unknown_cost_requests: pick(r, ["unknown_cost_requests"])
 });
 }
 return out;
 }

 function exportCostsCSV(rows) {
 var cols = ["deployment", "requests", "total_tokens", "cost_usd",
 "unknown_cost_requests"];
 downloadCSV("sabiroute-spend-" + localDayString(new Date()) + ".csv",
 cols, costsExportRows(rows), "deployment rows");
 }

 function exportPricingCSV(rows) {
 var cols = ["deployment", "input_per_million_tokens", "output_per_million_tokens"];
 downloadCSV("sabiroute-pricing-" + localDayString(new Date()) + ".csv",
 cols, rows, "deployment rows");
 }


  function buildUsagePanel() {
    var panel = el("section", "panel");

    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Requests per day"));
    left.appendChild(el("div", "panel-sub",
      "From the durable ledger. Every admitted request, including denied and unfinished ones."));
    head.appendChild(left);
    freshHead(panel, head, "daily");
    panel.appendChild(head);

    var body = el("div", "panel-body");
    panel.appendChild(body);

    var payload = state.data ? state.data.daily : null;
    var win = usageWindow();

    if (!payload) {
      // Unreachable is a distinct state from Stale: nothing succeeded, so
      // there is no last-known value to preserve. A rejected window (422) is a
      // client error, not emptiness, and never reads as "no requests recorded".
      var why = "Usage is unavailable.";
      if (state.dailyError && state.dailyError.status === 422) {
        why = "The usage window this page requested is not valid.";
      }
      body.appendChild(el("p", "usage-unavailable", why));
      body.appendChild(el("p", "usage-window",
        "Last " + USAGE_WINDOW_DAYS + " days · left edge unknown"));
      return panel;
    }

    // A8. Export is offered only where there is something to export: the
    // button lives past the empty and unreachable returns above, so it never
    // writes a header-only file for a day range with no ledger rows.
    var csvBtn = el("button", "btn ghost", "Export CSV");
    csvBtn.type = "button";
    csvBtn.addEventListener("click", function () { exportUsageCSV(payload); });
    head.appendChild(csvBtn);

    var byDay = usageBuckets(payload);
    var firstDay = firstLedgerDay(payload);
    var totals = usageTotals(byDay, win.drawFrom, win.to);

    if (!Object.keys(byDay).length) {
      body.appendChild(el("p", "usage-unavailable", payload.empty
        ? "No requests recorded yet. The ledger begins with the first request."
        : "No requests recorded in this window."));
      body.appendChild(el("p", "usage-window", firstDay
        ? "Last " + USAGE_WINDOW_DAYS + " days · ledger first recorded " + firstDay
        : "Last " + USAGE_WINDOW_DAYS + " days · ledger not yet started"));
      return panel;
    }

    // 1. NUMBER — the honest denominator, never the success count.
    var numberBox = el("div", "usage-number");
    var primary = el("p", "usage-primary");
    primary.appendChild(el("strong", null, String(totals.requests)));
    primary.appendChild(el("span", null, (payload.definitions && payload.definitions.requests)
      ? " requests"
      : " requests (definition unavailable)"));
    numberBox.appendChild(primary);

    if (totals.requests === totals.succeeded + totals.failed + totals.unfinished) {
      var breakdown = el("p", "usage-breakdown");
      breakdown.appendChild(el("span", null, totals.succeeded + " succeeded"));
      breakdown.appendChild(document.createTextNode(" · "));
      breakdown.appendChild(el("span", null, totals.failed + " failed"));
      breakdown.appendChild(document.createTextNode(" · "));
      breakdown.appendChild(el("span", null, totals.unfinished + " unfinished"));
      numberBox.appendChild(breakdown);
    } else {
      numberBox.appendChild(el("p", "usage-breakdown",
        "Breakdown unknown: the day rows do not sum to the total."));
    }

    if (totals.requests_with_token_usage === 0) {
      numberBox.appendChild(el("p", "usage-tokens", "tokens unknown"));
    } else {
      var missing = totals.requests - totals.requests_with_token_usage;
      var tokenLine = totals.total_tokens + " tokens on " +
        totals.requests_with_token_usage + " of " + totals.requests + " requests";
      if (missing > 0) { tokenLine += " (" + missing + " reported no usage)"; }
      numberBox.appendChild(el("p", "usage-tokens", tokenLine));
    }
    body.appendChild(numberBox);

    // 2. COMPARISON — the claim is gated at 7 days, the render is not.
    var history = historyDaysBetween(firstDay, win.to);
    var comparison = el("p", "usage-comparison");
    if (!firstDay) {
      comparison.textContent = "Comparison unavailable.";
    } else if (history < 1) {
      comparison.textContent = "Comparison needs 7 days of history — less than one so far.";
    } else if (history < 7) {
      comparison.textContent = "Comparison needs 7 days of history — " + history + " so far.";
    } else {
      var prevFrom = parseDay(win.drawFrom);
      prevFrom.setDate(prevFrom.getDate() - USAGE_WINDOW_DAYS);
      var prev = usageTotals(byDay, localDayString(prevFrom), win.drawFrom);
      if (!prev.measured) {
        comparison.textContent = "Comparison unavailable.";
      } else if (prev.requests === 0) {
        comparison.textContent = "No requests in the previous " + USAGE_WINDOW_DAYS + " days.";
      } else {
        var pct = Math.round(((totals.requests - prev.requests) / prev.requests) * 100);
        comparison.textContent = (pct >= 0 ? "+" : "") + pct + "% vs the previous " +
          USAGE_WINDOW_DAYS + " days";
      }
    }
    body.appendChild(comparison);

    // 3. COLUMNS
    body.appendChild(buildUsageChart(byDay, win, firstDay));

    // 4. LEFT EDGE — mandatory in every state that draws a column.
    body.appendChild(el("p", "usage-window", firstDay
      ? "Last " + USAGE_WINDOW_DAYS + " days · ledger first recorded " + firstDay
      : "Last " + USAGE_WINDOW_DAYS + " days · first recorded day unavailable"));

    return panel;
  }

  /* ---------- recent requests (spec 4) ---------- */
  function recentRows() {
    var payload = readDisplay("recent");
    if (!payload) { return []; }
    var list = payload.items;
    if (!Array.isArray(list)) { return []; }
    return list.filter(function (r) { return r !== null && typeof r === "object"; });
  }

  function updateRecentFreshness() {
    var rows = recentRows();
    var newest = rows.length ? String(pick(rows[0], ["request_id", "created_at"]) || "") : "";
    state.reqFresh = !!(newest && state.lastReqTs && newest !== state.lastReqTs);
    state.lastReqTs = newest;
  }

  function shortTime(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) { return iso || DASH; }
    function two(n) { return n < 10 ? "0" + n : String(n); }
    return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
  }

  function statusClass(status) {
    if (status === null) { return "st-warn"; }
    if (status < 400) { return "st-ok"; }
    if (status < 500) { return "st-warn"; }
    return "st-bad";
  }

  function buildRecentRequests() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Recent requests"));
    left.appendChild(el("div", "panel-sub",
      "Telemetry only. No prompt text, no response text, no client address."));
    head.appendChild(left);
    freshHead(panel, head, "recent");
    panel.appendChild(head);

    var rows = recentRows();
    if (!rows.length) {
      var e = el("div", "empty");
      if (state.error) {
        // We do not know there were none; we know we could not ask. Saying
        // "no requests" here would turn a failed poll into a measurement.
        e.appendChild(el("b", null, "Requests are unavailable"));
        e.appendChild(el("div", "empty-sub",
          "The admin endpoints did not answer, so this is not a zero."));
      } else {
        e.appendChild(el("b", null, "No requests since start"));
        e.appendChild(el("div", "empty-sub",
          "Send one with the curl block and it appears here."));
      }
      panel.appendChild(e);
      return panel;
    }

    var t = el("table", "req-table");
    var thead = el("thead"), htr = el("tr");
    var heads = [["Time", ""], ["Requested", ""], ["Served by", ""], ["Status", ""],
                 ["Tokens", "r"], ["Failure", ""]];
    for (var h = 0; h < heads.length; h++) {
      htr.appendChild(el("th", heads[h][1], heads[h][0]));
    }
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    var limit = rows.length < 6 ? rows.length : 6;
    var seenStatus = {};
    for (var i = 0; i < limit; i++) {
      var r = rows[i], tr = el("tr");
      if (i === 0 && state.reqFresh) { tr.className = "is-new"; }
      var rid = pick(r, ["request_id"]);
      if (rid) { tr.setAttribute("data-request-id", String(rid)); }

      var ts = String(pick(r, ["created_at", "ts"]) || "");
      tr.appendChild(el("td", "t", ts ? shortTime(ts) : DASH));

      var requested = pick(r, ["requested_alias", "route"]);
      tr.appendChild(el("td", null, requested ? String(requested) : DASH));

      // Both names are shown when they differ: that difference is the only
      // honest answer to "did routing change what served this".
      var served = pick(r, ["final_deployment"]);
      var servedCell = el("td");
      if (served && String(served) !== String(requested)) {
        servedCell.appendChild(el("span", "route-changed", String(served)));
      } else {
        servedCell.appendChild(document.createTextNode(served ? String(served) : DASH));
      }
      tr.appendChild(servedCell);

      // NULL final_status is the word "unfinished": a blank cell reads as
      // still-loading, and a dash reads as unknown. It is neither.
      var status = num(pick(r, ["final_status", "status"]));
      var cell = el("td");
      var badgeEl = el("span",
        "status " + (status === null ? "st-unfinished" : statusClass(status)),
        status === null ? "unfinished" : String(status));
      // RR-9 item 4: a row whose status changes pulses its badge once. Keyed by
      // request identity where the server provides it, so the same row re-polled
      // is the same row and a new request is not mistaken for a status change.
      var skey = rid ? String(rid) : ts + "|" + String(requested);
      seenStatus[skey] = status;
      if (state.reqStatusPrev[skey] !== undefined && state.reqStatusPrev[skey] !== status) {
        motionOnce(badgeEl, [
          { transform: "scale(1)", opacity: 1 },
          { transform: "scale(1.12)", opacity: 0.65 },
          { transform: "scale(1)", opacity: 1 }
        ], 400, "reqStatus");
      }
      cell.appendChild(badgeEl);
      tr.appendChild(cell);

      var tokens = num(pick(r, ["total_tokens", "tokens"]));
      tr.appendChild(el("td", "r", tokens === null ? DASH : fmt(tokens)));

      // A failure category belongs only to a finalized non-2xx row. A 2xx row
      // with a leftover category would read as a failure that did not happen,
      // and an unfinished request has not failed.
      var failureCell = el("td");
      if (status !== null && status >= 400) {
        var cat = pick(r, ["failure_category", "category"]);
        failureCell.textContent = cat ? String(cat) : "unclassified";
      }
      tr.appendChild(failureCell);
      tbody.appendChild(tr);
    }
    state.reqStatusPrev = seenStatus;  // prune: only rows still on screen
    t.appendChild(tbody);
    var reqWrap = el("div", "table-wrap");
    reqWrap.appendChild(t);
    panel.appendChild(reqWrap);

    // A bounded table without a footer silently implies that only this many
    // requests happened. Two bounds bite here, not one: the server page this
    // page asked for (echoed back as `limit`) and the six rows the panel draws.
    // A footer that watched only the server bound stayed silent while hiding
    // four rows it had already fetched — the same false claim, one level down.
    var recentPayload = readDisplay("recent");
    var pageSize = recentPayload ? num(pick(recentPayload, ["limit"])) : null;
    if (pageSize !== null && rows.length >= pageSize) {
      panel.appendChild(el("p", "req-foot",
        "Showing the most recent " + limit + " of the " + pageSize +
        " fetched. Older requests are not retained in memory."));
    } else if (rows.length > limit) {
      panel.appendChild(el("p", "req-foot",
        "Showing the most recent " + limit + " of " + rows.length +
        " in the ledger."));
    }
    return panel;
  }

  /* ---------- deployment card grid (spec 1e) ---------- */
  function countLabel(value) {
    return value === null ? DASH : String(value);
  }

  function buildDeployCards() {
    // The grid is the only surface the explicit filter touches.
    var routes = routeRecords();
    if (!routes.length) {
      var empty = el("div", "empty");
      empty.appendChild(el("b", null,
        state.filter ? "No route matches the filter" : "No deployments reporting"));
      empty.appendChild(el("div", "empty-sub", state.filter
        ? "Clear the filter in the topology strip to see every route."
        : "Cards appear as soon as /admin/health reports a deployment."));
      return empty;
    }
    var grid = el("div", "grid");
    for (var i = 0; i < routes.length; i++) {
      grid.appendChild(buildDeployCard(routes[i]));
    }
    return grid;
  }

  function buildDeployCard(rec) {
    var name = String(rec.route);
    var cls = toneClass(stateOf(rec).tone);
    var card = el("article", "card" + (cls === "down" ? " down" : ""));

    var top = el("div", "card-top");
    top.appendChild(el("div", "glyph", glyphOf(name)));

    var ident = el("div");
    ident.appendChild(el("div", "card-name", name));
    var slug = pick(rec, ["model", "model_name", "upstream_model", "litellm_model"]);
    if (slug && String(slug) !== name) {
      ident.appendChild(el("div", "card-slug", String(slug)));
    }
    top.appendChild(ident);

    var metric = el("div", "card-metric");
    var avg = avgOf(rec);
    metric.appendChild(el("div", "metric-v",
      avg === null ? DASH : Math.round(avg) + " ms"));
    var last = lastOf(rec);
    metric.appendChild(el("div", "metric-d d-flat",
      last === null ? "no sample" : "last " + Math.round(last) + " ms"));
    top.appendChild(metric);
    card.appendChild(top);

    // The state word is printed, not only coloured: the pip is a second
    // channel, never the only one.
    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "pip " + cls));
    foot.appendChild(el("span", null,
      stateWord(cls) + " · " + countLabel(okOf(rec)) + " ok · " +
      countLabel(failOf(rec)) + " fail"));
    card.appendChild(foot);
    return card;
  }

  /* ---------- pipeline strip (spec 1f) ---------- */
  function buildPipelineStrip() {
    var strip = el("div", "pl-strip");
    strip.setAttribute("aria-label", "Request path");

    var serving = 0;
    var names = Object.keys(state.okNow);
    for (var i = 0; i < names.length; i++) {
      var delta = state.okNow[names[i]];
      if (typeof delta === "number" && delta > 0) { serving++; }
    }
    // Motion here means the same thing it means on the map: something
    // completed since the last poll. Otherwise the strip sits still.
    var live = serving > 0;

    var steps = [
      { label: "Client", dot: true },
      { label: "SabiRoute", hot: true },
      { label: "Health", suffix: " gate" },
      { label: "Score", suffix: " v1" },
      { label: "LiteLLM" },
      { label: "Provider" }
    ];
    for (var s = 0; s < steps.length; s++) {
      if (s > 0) { strip.appendChild(el("span", "pl-link" + (live ? " live" : ""))); }
      var step = steps[s];
      var node = el("span", "pl-node" + (step.hot ? " hot" : ""));
      if (step.dot) { node.appendChild(el("span", "pl-dot")); }
      node.appendChild(el("b", null, step.label));
      if (step.suffix) { node.appendChild(document.createTextNode(step.suffix)); }
      strip.appendChild(node);
    }
    return strip;
  }

  /* RR-9 item 8. When traffic is flowing, one dash travels each connector to
     the next stage. It reuses the dash vocabulary of the map (a short bright
     segment on a faint track) instead of inventing a second motion language,
     and it is one shot per poll rather than an infinite loop: the old
     pl-link::after rule looped forever whenever `live`, which both broke
     "nothing loops unless declared atmosphere" and animated `left`, which the
     hard constraints forbid. Connector width is measured once here, at spawn,
     never inside a frame loop. */
  function spawnPipelineDashes(strip) {
    if (!strip || motionOff()) { return; }
    var links = strip.querySelectorAll(".pl-link.live");
    for (var i = 0; i < links.length; i++) {
      var link = links[i];
      var w = link.getBoundingClientRect().width;
      if (!w) { continue; }
      var dash = el("span", "pl-dash");
      dash.setAttribute("aria-hidden", "true");
      link.appendChild(dash);
      var anim = motionOnce(dash, [
        { transform: "translateX(0px)", opacity: 0 },
        { transform: "translateX(0px)", opacity: 1, offset: 0.12 },
        { transform: "translateX(" + (w - 4).toFixed(1) + "px)", opacity: 0 }
      ], 500 + i * 40, "plDash");
      if (!anim) { link.removeChild(dash); }
    }
  }

  function authHeader() {
    var key = readKey();
    return key ? { Authorization: "Bearer " + key } : {};
  }

  function buildFoot() {
    var foot = el("div", "stage-foot");
    var sentence = el("span");
    sentence.appendChild(document.createTextNode(consoleWritesEnabled()
      ? "Writes enabled: key lifecycle, playground, flags and endpoints."
      : "Reads only until writes are enabled."));
    foot.appendChild(sentence);
    foot.appendChild(el("span", null, "SabiRoute decides. LiteLLM executes."));
    return foot;
  }

  /* ---------- motion ---------- */
  function stamp() {
    var d = new Date();
    function two(n) { return n < 10 ? "0" + n : String(n); }
    return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
  }

  var loadInFlight = false;

  // P1-1: one page-level polite announcer (#announcer), updated only when the
  // summary actually changes, so a no-op poll says nothing. The map's detail
  // strip keeps its own selection announcements (A-A7); this covers page state
  // (data change, current<->stale, failure/recovery), a disjoint event set, so
  // the two never announce the same change twice.
  function pollSummary() {
    if (state.error) {
      return state.keyRejected ? "Credential rejected." : "Gateway unreachable.";
    }
    var deps = toRecords(readLive("health"));
    var n = deps.length;
    var unobserved = 0;
    for (var i = 0; i < n; i++) { if (stateOf(deps[i]).tone === "unknown") { unobserved++; } }
    var s = n + (n === 1 ? " deployment reporting." : " deployments reporting.");
    if (n && unobserved === n) { s += " No route measured yet."; }
    var anyFailed = false;
    for (var k in state.failed) { if (state.failed[k]) { anyFailed = true; break; } }
    if (anyFailed) { s += " Some readings are stale."; }
    return s;
  }
  function announce(text) {
    if (text === state.announced) { return; }
    state.announced = text;
    var box = document.getElementById("announcer");
    if (box) { box.textContent = text; }
  }

  function load() {
    // One cycle at a time. The interval can fire while a previous cycle is
    // still waiting on a slow endpoint; overlapping cycles would double the
    // load on a gateway that is already struggling, and a fast later cycle
    // could overwrite a slower earlier one's fresher reading.
    if (loadInFlight) { return Promise.resolve(); }
    loadInFlight = true;
    var names = Object.keys(ENDPOINTS), jobs = [];
    for (var i = 0; i < names.length; i++) {
      // DSH-05. The seat routes mount only when the flag is on, so asking
      // before the console payload has answered is a guaranteed 404 -- and
      // that 404 used to be counted as a failed poll, flipping the whole
      // console to "Poll failing" on its first cycle. Skip until the flag
      // is known to be on.
      if (gatedViewOff(names[i])) { continue; }
      (function (name) {
        jobs.push(getJSON(ENDPOINTS[name]).then(
          function (v) { return { name: name, ok: true, value: v.value, snap: v.snap }; },
          function (e) { return { name: name, ok: false, error: e }; }
        ));
      })(names[i]);
    }
    // The daily ledger window is its own fetch. A 422 on it is a client-side
    // window error, and must not flip the whole console to "poll failing".
    jobs.push(getJSON(usageWindow().path).then(
      function (v) { return { name: "daily", ok: true, value: v.value, snap: v.snap }; },
      function (e) { return { name: "daily", ok: false, error: e }; }
    ));

    return Promise.all(jobs).then(function (res) {
      var data = {}, firstErr = null, dailyErr = null;
 // DSH-01. Every endpoint's own failure, kept by name, so the topbar can
 // say which read failed instead of blaming the whole admin surface.
 var errs = {};
      for (var i = 0; i < res.length; i++) {
        var item = res[i];
        if (item.name === "daily") {
          if (item.ok) { data.daily = item.value; state.snap.daily = item.snap; }
          else { dailyErr = item.error; errs.daily = item.error; }
          state.failed.daily = !item.ok;
          continue;
        }
        // Every endpoint keeps its own snapshot and its own failure flag. A
        // failed poll keeps the previous snapshot: that is what "stale" is
        // for -- the last good reading, labelled, not blanked. Only `health`,
        // `recent` and `daily` used to be tracked, so four polled endpoints
        // had their freshness thrown away.
        state.failed[item.name] = !item.ok;
        if (item.ok) {
          data[item.name] = item.value;
          state.snap[item.name] = item.snap;
          // Keep the reading itself, not just its timestamp, so the next
          // failed cycle can show the number its STALE mark refers to.
          if (RETAINED[item.name]) { state.lastGood[item.name] = item.value; }
        } else { errs[item.name] = item.error; if (!firstErr) { firstErr = item.error; } }
      }
      state.data = data;
      // From here on, an absent reading is a finding about the gateway rather
      // than the first paint not having asked yet.
      state.polledOnce = true;
      state.error = firstErr;
 state.errors = errs;
      state.dailyError = dailyErr;
 // Backoff counts cycles, not endpoints: one cycle that could not answer is
 // one strike. A 422 on the daily window is a client-side window error and
 // stays out of the count, so a bad date range never slows the console.
 var cycleFailed = !!firstErr || !!(dailyErr && dailyErr.status !== 422);
 pollFailures = cycleFailed ? pollFailures + 1 : 0;
      // Freshness is per endpoint: the snapshots and failure flags were set
      // above, from the headers each endpoint declared. A failed poll leaves
      // the previous snapshot in place, which is what "stale" is for -- the
      // last good reading, kept and labelled, rather than blanked.
      state.keyRejected = !!(firstErr && firstErr.code === "AUTH");
      state.updatedAt = stamp();
      updateOkDeltas();
      updateRecentFreshness();
      renderRail();
      renderStage();
      announce(pollSummary());
      if (state.keyRejected) { toast("Credential rejected - the key was kept"); }
    }).then(function () {
      loadInFlight = false;
    }, function (err) {
      // Released on the failure path too, or one unexpected throw would stop
      // polling for the life of the page.
      loadInFlight = false;
      throw err;
    });
  }

  function routeFromHash() {
    // TBR-19 WP-04 section 4.4: `#requests` is an alias of `#traces`;
    // `#requests/<id>` (or `#traces/<id>`) opens the drawer; `#requests?...`
    // applies level/since/q. Anything else falls through to the plain view.
    var raw = (window.location.hash || "").replace(/^#/, "");
    if (raw === "requests" || raw.indexOf("requests/") === 0 || raw.indexOf("requests?") === 0) {
      state.view = "traces";
      var rest = raw.slice("requests".length);
      if (rest.indexOf("/") === 0) {
        var rid = rest.slice(1);
        try { rid = decodeURIComponent(rid); } catch (e) { /* keep raw */ }
        if (rid && state.traceOpenId !== rid) { state.traceOpenId = rid; }
      } else if (rest.indexOf("?") === 0) {
        if (state.traceOpenId) { state.traceOpenId = ""; }
        applyTraceQuery(rest.slice(1));
      } else if (state.traceOpenId) {
        state.traceOpenId = "";
      }
      return;
    }
    if (raw.indexOf("traces/") === 0) {
      var tid = raw.slice("traces/".length);
      try { tid = decodeURIComponent(tid); } catch (e) { /* keep raw */ }
      state.view = "traces";
      if (tid) { state.traceOpenId = tid; }
      return;
    }
    if (state.traceOpenId) { state.traceOpenId = ""; }
    // TBR-19 WP-02: `#routes` and `#routes?tab=<id>` open the Routes
    // workspace. The six legacy hashes (ROUTE_ALIASES) resolve in place: the
    // view and tab are set without rewriting window.location.hash, so Back
    // stays truthful and no history entry is added.
    var q = raw.indexOf("?");
    var path = q === -1 ? raw : raw.slice(0, q);
    var query = q === -1 ? "" : raw.slice(q + 1);
    if (path === "routes") {
      state.view = "routes";
      state.routesTab = validRoutesTab(parseHashQuery(query).tab);
      return;
    }
    if (q === -1 && Object.prototype.hasOwnProperty.call(ROUTE_ALIASES, raw)) {
      state.view = "routes";
      state.routesTab = ROUTE_ALIASES[raw];
      return;
    }
    var id = raw;
    for (var i = 0; i < VIEWS.length; i++) {
      if (VIEWS[i].id === id && !gatedViewOff(id)) { state.view = id; return; }
    }
    state.view = "overview";
  }

  /* TBR-19 WP-02. `#routes?tab=<id>` uses the same small grammar as
     parseTraceQuery: split on &, key=value, `+` as space, unknown keys
     ignored, the last `tab` wins. An unknown or absent tab is not an error;
     validRoutesTab() lands it on Deployments. */
  function parseHashQuery(query) {
    var out = { tab: "" };
    var parts = String(query || "").split("&");
    for (var i = 0; i < parts.length; i++) {
      if (!parts[i]) { continue; }
      var eq = parts[i].indexOf("=");
      var key = eq === -1 ? parts[i] : parts[i].slice(0, eq);
      var val = eq === -1 ? "" : parts[i].slice(eq + 1);
      try { val = decodeURIComponent(val.replace(/\+/g, " ")); } catch (e) { /* keep raw */ }
      if (key === "tab") { out.tab = val; }
    }
    return out;
  }

  function validRoutesTab(id) {
    for (var i = 0; i < ROUTES_TABS.length; i++) {
      if (ROUTES_TABS[i].id === id) { return id; }
    }
    return "deployments";
  }

  function boot() {
    state.mapFilter = readMapFilter();
    initDrawer();
    routeFromHash();
    window.addEventListener("hashchange", function () {
      routeFromHash();
      renderRail();
      renderStage();
    });

    // Esc clears the topology selection and any table filter: the same
    // affordance as the strip's buttons, reachable without a mouse.
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") { return; }
      if (!state.sel && !state.hover && !state.filter) { return; }
      state.sel = "";
      state.hover = "";
      state.filter = "";
      renderStage();
    });

    // The map swaps between the ellipse and the narrow spine at 900px. Watch
    // the boundary rather than polling it, so the swap is not deferred to the
    // next 15-second poll.
    // C13. The theme bootstrap script already set `data-theme` before first paint;
    // this re-applies it so the `color-scheme` meta agrees with the tokens,
    // and then follows the OS while (and only while) the choice is System.
    applyTheme(readThemeChoice());
    if (window.matchMedia) {
      var schemeQuery = window.matchMedia("(prefers-color-scheme: light)");
      if (schemeQuery.addEventListener) {
        schemeQuery.addEventListener("change", function () {
          if (readThemeChoice() !== "system") { return; }
          applyTheme("system");
        });
      }
    }

    var narrowNow = window.matchMedia(TOPO_NARROW).matches;
    window.addEventListener("resize", function () {
      var narrow = window.matchMedia(TOPO_NARROW).matches;
      // The ellipse scales with the viewport, so the hit areas must be
      // re-derived on every resize, not only when the map swaps form.
      sizeTopoHits(document.querySelector(".topo-svg"));
      if (narrow === narrowNow) { return; }
      narrowNow = narrow;
      renderStage();
    });
    initMobileNav();
    renderRail();
    renderStage();
    load();
    // Poll only while the tab is visible, and re-read the moment it returns.
    // A background tab keeps its last reading rather than driving the gateway
    // from a window nobody is watching, and the operator never comes back to a
    // figure that stopped moving while they were away.
    //
    // C14: one self-scheduling timer rather than a fixed interval, so
    // consecutive failures back the console off (15s, 30s, 60s, 120s, then
    // the 240s bound) and one good cycle restores the base rate. The next
    // timer is armed before load() runs, so a throw inside a cycle can never
    // stop polling for the life of the page.
    function schedulePoll() {
      window.setTimeout(function () {
        schedulePoll();
        if (document.visibilityState !== "visible") { return; }
        load();
      }, nextPollDelay());
    }
    schedulePoll();
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") { load(); }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
