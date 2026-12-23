# Wave 4 visual review

Samples inspected (VERIFIED BY INSPECTION of the PNGs): `shots/light-1440-keys-expanded.png`,
`shots/dark-1440-routes-providers-credential.png`, `shots/light-1440-latency-percentiles.png`;
full set `shots/` = 104 images (26 cells × dark/light × 1440/390), `live-report.json`
consoleErrors 0, failedAdminRequests 0 (VERIFIED BY RUNTIME).

| State | What the sample shows | Notes / risk |
|---|---|---|
| Keys expanded (light 1440) | Details column with a focused "Hide" button (focus ring visible), expanded row with Budget / Rate limit / Recent usage facts, a small usage table (request id, When), a Refresh button; the write form is absent ("Reads only until writes are enabled.") | "When" cell appeared empty in the 1440 sample for the one fixture row (time-only formatter); the request id is shown. Budget uses the existing `budgetSummary` text ("$1.000000000/day") — pre-existing formatting. "1 recorded requests" is plain plural. Minor; no honesty issue. |
| Providers credential header (dark 1440) | "Credential status" heading above the radar providers table; table named Provider credential status with Provider / Credential variable / Status columns, env-var names in code text, `set` words; page copy "Names and set/empty only. No credential value is read into this page." | A provider declaring two env references (openai: OPENAI_API_KEY and POLLINATION_API_KEY) lists two rows, one per (provider, env) pair. |
| Latency percentiles (light 1440) | Table header shows P50 and P95 columns beside AVG; values from the seeded tracker (e.g. 0.16 / 5.9 / 640) | The Avg bar ring still scales on deployment averages; the sub-title names the p50/p95 columns as per-deployment request percentiles. |

Not reviewed by a human screen reader; a11y evidence is the automated tree inspection (26/26).
