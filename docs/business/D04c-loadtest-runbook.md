# D4c — Load-test runbook: pointing SabiRoute at the mock provider

**Date:** 2026-12-06 · **Purpose:** the one missing step between "harness built" and "triggers A/C/D measured".
**Status:** Instructions for you to execute. Nothing here has been run against a live gateway.

---

## The topology, and why it needs three processes

```
loadtest_stream.py → SabiRoute (:8000) → LiteLLM proxy (:4000) → mock_provider.py (:8081)
```

SabiRoute does not call providers directly. `providers/litellm_client.py` posts to
`{base_url}/v1/chat/completions`, defaulting to `http://127.0.0.1:4000`. So the mock must sit behind a LiteLLM
proxy, not in front of SabiRoute. Skipping this step is why earlier runs returned nothing useful.

Local-only config files are already in the repo; do not change `config/config.yaml` or `litellm-test.yaml`:

| File | Purpose |
|---|---|
| `config/litellm-mock.yaml` | LiteLLM proxy → mock provider on 8081 |
| `config/sabiroute-mock.yaml` | SabiRoute deployment `mock-model` |
| `config/mock-routes/mock.yaml` | Minimal route so startup does not validate production routes |

---

## Step 1 — start the mock (already done, keep it running)

```
python3 -I scripts/mock_provider.py --port 8081 --ttft-ms 300
```

## Step 2 — point LiteLLM at the mock

```
uv run litellm --config config/litellm-mock.yaml --port 4000
```

Verify it answers before going further:

```
curl -sS http://127.0.0.1:4000/v1/chat/completions \
  -H "content-type: application/json" \
  -d '{"model":"mock-model","messages":[{"role":"user","content":"hi"}]}'
```

You should get a JSON body with `"model": "mock-model"` and a usage block. If this fails, stop — the load test
will not work either.

## Step 3 — start SabiRoute with the mock config

Add `MOCK_PROVIDER_KEY=mock-not-a-secret` to `.env` (a dummy value; no real credential). Then start SabiRoute
with these environment variables:

```
SABIROUTE_CONFIG_PATH=config/sabiroute-mock.yaml
SABIROUTE_ROUTES_PATH=config/mock-routes
SABIROUTE_LITELLM_URL=http://127.0.0.1:4000
```

`SABIROUTE_LITELLM_URL` defaults to port 4000 already; the variable name is `SABIROUTE_LITELLM_URL`, not
`SABIROUTE_LITELLM_BASE_URL`. The route file is needed because production routes reference deployments that do
not exist in the mock config, which makes `PolicyRegistry.from_directory` fail at startup.

**Do not copy mock settings into `config/config.yaml`.** These are local test files; keep them uncommitted.

## Step 4 — issue a fresh key

```
curl -sS -X POST http://127.0.0.1:8000/admin/api-keys \
  -H "Authorization: Bearer $SABIROUTE_ADMIN_KEY" \
  -H "content-type: application/json" \
  -d '{"project_id":"loadtest","name":"loadtest"}'
```

## Step 5 — run

```
SABIROUTE_BASE_URL=http://127.0.0.1:8000 \
SABIROUTE_API_KEY='<the sr_live_ key>' \
SABIROUTE_MODEL=mock-model \
SABIROUTE_MOCK_TTFT_MS=300 \
uv run python scripts/loadtest_stream.py --rungs 1,10,100 --per-rung 50
```

`SABIROUTE_MODEL` defaults to `mock-model`; set it explicitly if your alias differs.

---

## What counts as success

| Signal | Expected | Meaning |
|---|---|---|
| `ok` equals `requests` at every rung | Yes | Requests completed end-to-end |
| `overhead_p99_ms` at concurrency 1 | Small, single-digit ms | Baseline for trigger A |
| `overhead_p99_ms` growth across rungs | Modest until saturation | Where capacity actually binds |
| `status_counts` shows only `200` | Yes | No silent failures |

If `overhead_p99_ms` is large at concurrency 1, that is a finding about your hot path, not about concurrency —
and per ADR-002.2 it does **not** justify a language change. It justifies moving CPU work off the request path.

## Recording the result

The script writes `artifacts/loadtest-<sha>-<ts>.json`. Per CLAUDE.md §2, label it **VERIFIED BY RUNTIME** and
state plainly that it measures *your plane's overhead against a synthetic provider*, not provider latency and not
a production benchmark. Do not put the numbers in README or marketing.

## If it fails

| Symptom | Cause | Fix |
|---|---|---|
| 401 | Wrong or placeholder key | Re-issue; confirm length matches `sr_live_…` format |
| 400 / no healthy deployment | `mock-model` not in config, or routes path not set | Step 3 |
| Connection refused on 4000 | LiteLLM proxy not running | Step 2 |
| Startup error about invalid deployment in route `cheap` | Production routes loaded against mock config | Set `SABIROUTE_ROUTES_PATH=config/mock-routes` |
| Every request ~300 ms but no stream frames | Mock not streaming, or `stream` not passed through | Check the mock log and the request body |
| Numbers look impossible | `SABIROUTE_MOCK_TTFT_MS` mismatched with `--ttft-ms` | They must match exactly |
