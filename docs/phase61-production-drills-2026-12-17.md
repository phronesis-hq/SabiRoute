# Phase 61 production drills — run record, 2026-12-17

Runner: `scripts/phase61_production_drills.py`. Both drills ran against
disposable local infrastructure. No provider credential was used and no
external provider was contacted.

## Load drill

The gateway was served by uvicorn on `127.0.0.1` and driven over a real TCP
socket. The provider was a loopback stub reached through the real
`LiteLLMClient`, so the full request path ran: auth, routing, budget and quota
admission, provider call, settlement, and the durable usage ledger.

| Field | Value |
| --- | --- |
| Requests | 1000 |
| Concurrency | 50 |
| Succeeded | 1000 |
| Failed | 0 |
| Success rate | 1.0 |
| p50 latency | 0.761 s |
| p95 latency | 1.172 s |
| Verdict | passed |

An earlier run at 200 requests and concurrency 20 also passed (200/200,
p50 0.301 s, p95 0.408 s). The 1000-request run is the record.

## Backup and restore drill

`pg_dump --format=custom` of the drill database, then `pg_restore --clean`
into a second disposable database, then a comparison of what came back.

| Field | Value |
| --- | --- |
| Tables, source | 20 |
| Tables, restored | 20 |
| `sabiroute_request_usage` rows, source | 1601 |
| `sabiroute_request_usage` rows, restored | 1601 |
| Dump time | 0.111 s |
| Restore time | 0.144 s |
| Verdict | passed |

The row count is the load drill's own traffic, so the restore is verified
against data this run produced rather than an empty schema.

## What this does not prove

The load drill measures the gateway's own request path against a stub that
answers instantly. It does not measure provider latency, provider rate limits,
or behaviour under a slow upstream. The backup drill proves a dump and restore
round-trip on one host with one database. It does not prove a restore into a
different PostgreSQL major version, nor a point-in-time recovery.

## Reproduce

```bash
createdb sabiroute_drill_test
createdb sabiroute_drill_restore_test
DATABASE_URL=postgresql:///sabiroute_drill_test uv run python -m sabiroute.migrate
SABIROUTE_DRILL_PG_URL=postgresql:///sabiroute_drill_test \
SABIROUTE_DRILL_RESTORE_URL=postgresql:///sabiroute_drill_restore_test \
  uv run python scripts/phase61_production_drills.py --requests 1000 --concurrency 50
```
