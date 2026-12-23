# Lantern Chrome visual check — 2026-12-23 (CSP close-out run)

Runtime evidence for the Phase 15 dashboard on the seeded review harness (PG :55433, Redis :56379,
harness :8098). Script: `../chrome-check.mjs` (headless Chrome via CDP, `Page.startScreencast` for
motion, `Fetch` interception for the controlled positive-delta poll). This file supersedes the
earlier run that recorded 40 console events (9 CSP + 22 x 401 + 9 x 404 favicon).

## Commands

```
# services (throwaway, stopped after the run)
LC_ALL=C pg_ctl -D "$(cat /tmp/lantern-pgdir)" -l /tmp/lantern-pg.log -o "-p 55433 -k /tmp" start
redis-server --port 56379 --save "" --appendonly no --daemonize yes
DATABASE_URL=postgresql://postgres@127.0.0.1:55433/sabiroute REDIS_URL=redis://127.0.0.1:56379/0 PYTHONPATH=src \
SABIROUTE_ADMIN_KEY=lantern-review-throwaway-key SABIROUTE_P15_PORT=8098 \
./.venv/bin/python scripts/phase15_browser_verify.py

# visual run (exit 0)
node artifacts/phase15-lantern-remediation-2026-12-23/chrome-check.mjs \
--url http://127.0.0.1:8098/admin/dashboard/ --key lantern-review-throwaway-key \
--out artifacts/phase15-lantern-remediation-2026-12-23/chrome-check

# post-edit checks
node --check web/dashboard/dashboard.js && node --check web/dashboard/theme-boot.js # OK
./.venv/bin/python -m pytest -q <17 targeted dashboard/a11y/contract files> # 211 passed
PHASE15_ADMIN_KEY=lantern-review-throwaway-key node scripts/phase15_a11y_tree_verify.mjs \
  --url http://127.0.0.1:8098/admin/dashboard/ # 26/26, exit 0
PHASE15_ADMIN_KEY=lantern-review-throwaway-key node scripts/phase15_console_table_probe.mjs \
  --url http://127.0.0.1:8098/admin/dashboard/ # 12/12, exit 0
./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py # see report
```

## What changed since the previous run (VERIFIED BY RUNTIME / INSPECTION)

- `web/dashboard/index.html`: inline C13 theme `<script>` removed; replaced by synchronous
  same-origin `<script src="theme-boot.js?v=18"></script>` before `dashboard.css?v=18`. Added
  `<link rel="icon" href="data:,>` so the console no longer requests `/favicon.ico`.
- `web/dashboard/theme-boot.js`: new 935 B file carrying the guarded `sabiroute.theme` read and
  `data-theme` set (same logic, same pre-paint position, allowed by `script-src 'self'`).
- `web/dashboard/dashboard.css`: dead `plFlood`/`plBreath`/`plTick` keyframes removed;
  `.node:focus-visible rect` gains `vector-effect: non-scaling-stroke` so the focus ring stays
  2 CSS px at every map scale.
- `web/dashboard/dashboard.js`: hub-ring breath and held-route cooldown arc SMIL are now gated by
  `motionOff()` / `motionReduced()`, so reduced motion has zero animations even on a positive poll.
- `tests/test_phase15_dashboard_static.py`: C13 test now pins the external boot script (before the
  stylesheet, no defer/async); new `test_dashboard_shell_has_no_inline_script`; preference test
  reads `matchMedia` from `theme-boot.js`.

## What `report.json` records (VERIFIED BY RUNTIME)

- **Console / CSP**: `events: 0` (0 CSP violations, 0 JS exceptions, 0 failed-resource logs).
  The script pre-seeds the admin credential for every new document, so no pre-auth 401 noise.
- **Freshness**: served vs disk identical for `dashboard.css` (`ec025f77d80b4dcb`, 77,090 B),
  `dashboard.js` (`8dc3a8be7790cc54`, 295,806 B), `theme-boot.js` (`80d6c86f61aa029a`, 935 B);
  each view loaded by a cache-bypassed `Page.reload`. `inlineScripts: 0` on all 12 probes;
  `scriptSrcs: ["theme-boot.js?v=18", "dashboard.js?v=18"]`; `favicon: "data:,"`.
- **Combos**: dark/light x 1440/390 on overview, latency, routes (12 probes). `pageOverflow` 0 on
  all 12; ep-chip failed admin reads 0.
- **Topology**: light up node fill `rgb(27,36,48)` vs unknown `rgb(85,85,78)`; up edge
  `rgb(76,122,11)` op 1, unknown `rgb(110,110,102)` op 1 (solid). 390 spine labels light up
  `rgb(27,36,48)` vs unknown `rgb(85,85,78)`; `legendSvgOverlap: false`.
- **Requests-per-day / Recent requests**: `.home-row.two` top-aligned; req table inside
  `.table-wrap` — 1440 no scroll, 390 `356 vs 560`, `scrolls: true`.
- **Quickstart**: no horizontal overflow; real click `Copy curl` -> `Copied`, clipboard holds the
  curl command.
- **Routes header / Map filter / Latency**: no overlap; MAP FILTER is a `FIELDSET` legend with 3
  radios, min height 44 px; Latency `unknownBadges: 0`, `dashCells: 10`, 14 rows.
- **Focus**: 44-Tab walk; main controls `solid 2px rgb(138,180,255)`; every topology node
  (`g.node`, indices 40-43) matches `:focus-visible` and both node rects compute
  `stroke: rgb(138, 180, 255)`, `stroke-width: 2px`, `vector-effect: non-scaling-stroke`
  (visible ring drawn by stroke; `outline` is `none` on SVG groups by design).
  Screenshot: `shots/dark-1440-node-focus.png`.
- **ARIA**: 0 unnamed buttons, 0 images without alt, landmarks `["MAIN"]`, inputs labelled,
  `lang` + `title` present.
- **Motion (entrance)**: 40 frames over ~673 ms after reload in `motion/frame-00..39.png`,
  `motion/motion-overview-1440-dark.gif`, `.mp4`; after settle only `pulse@dot` is infinite.
- **Motion (positive delta)**: CDP `Fetch` intercepted the next `/admin/health` poll and added
  +2 `total_successes` to `sabiroute-groq` (next poll rendered `spoke-5` glow):
  `.pulse-travel` 2, `.pulse-ghost` 2, `.hub-echo` 1, `.pl-link.live` 5, `.pl-dash` 5, 4 SMIL
  travel `<animate>`; only infinite animation remains `pulse@dot`. 60 frames in
  `motion/delta-dark-1440/`, clip `motion/delta-dark-1440.gif` / `.mp4`.
- **Reduced motion**: `matched: true`, 0 animations on a plain load (live dot `none 0.001s 1`,
  edge glow `none`, spoke opacity 1). On the same +2 delta poll with reduce active:
  `pulses 0, ghosts 0, echoes 0, plDash 0, travelSmil 0, animationsTotal 0`; only the static
  `spoke-glow` class is applied.

## Defects still visible

1. Node focus ring is drawn by rect stroke (computed `outline: none` on SVG `<g>`), not an outline;
   verified visible at 2 CSS px in both node rects and in `shots/dark-1440-node-focus.png`.
2. Full pytest excluding `tests/test_harness_conformance_r2b.py` on the final tree:
   7 failed, 5456 passed, 11 skipped in 273.35s. Failures: `test_fs003_key_lifecycle.py` (2,
   422 vs 200), `test_g_wp05b_routes.py::test_polar_webhook_missing_or_tampered_signature_401_no_write`,
   `test_s4a_checkout.py` (3, intent `expired` vs `pending`), `test_sc_t7_02_plugin_index.py`
   (1, checked-in index). None touch `web/dashboard/` and none were changed by this task.
3. No other console/CSP errors, no stale bundle, no failed admin reads.

## Files

- `report.json` — raw probe results (this run).
- `shots/{dark,light}-{1440,390}-{overview,latency,routes}.png` — 12 state shots.
- `shots/dark-1440-overview-copied.png`, `shots/light-1440-overview-reduced-motion.png`,
  `shots/dark-1440-node-focus.png`.
- `motion/frame-00..39.png`, `motion/motion-overview-1440-dark.gif`, `.mp4`.
- `motion/delta-dark-1440/frame-00..59.png`, `motion/delta-dark-1440.gif`, `.mp4`.
- `a11y-tree-after-css.log` (26/26), `table-probe-after-css.log` (12/12).
