# Quickstart prompt — paste to the next implementation agent

You are taking over SabiRoute as implementation agent. Read `docs/business/README.md`, then `D02`, `D04`, `D04a`,
`D04c`, `D08`, `D10`, `D12` and `docs/planning/README.md` before changing anything.

## Settled decisions — do not re-litigate

- Two products: Self-Host (Python, open-core line as accepted) and Cloud (BYOK-first; customer key, aggregator
  key, and SabiRoute-purchased credits at cost with no token markup).
- Launch aggregator: OpenRouter, recorded in `D12`. Direct BYOK providers stay equal first-class paths; add a
  second aggregator before any single-aggregator share becomes material.
- Python remains the implementation language through Phase 20. ADR-002 triggers A/C/D decide any change.
- SabiRoute owns the plane↔engine contract. `tests/test_engine_boundary_imports.py` guards it (3 tests pass).
- D06 is provisional (four leadership seats only); D07 is deliberately unwritten until the D06 trigger.
- Do not edit protected files or status lines; only the owner changes `APPROVALS.md` and ADR statuses.

## First task — D04c, on the owner's machine

Local-only configs are already staged: `config/litellm-mock.yaml`, `config/sabiroute-mock.yaml`, and
`config/mock-routes/mock.yaml`. Follow `docs/business/D04c-loadtest-runbook.md` exactly:

1. `python3 -I scripts/mock_provider.py --port 8081 --ttft-ms 300`
2. `uv run litellm --config config/litellm-mock.yaml --port 4000`
3. Start SabiRoute with `SABIROUTE_CONFIG_PATH=config/sabiroute-mock.yaml`,
   `SABIROUTE_ROUTES_PATH=config/mock-routes`, `SABIROUTE_LITELLM_URL=http://127.0.0.1:4000`, plus
   `MOCK_PROVIDER_KEY=mock-not-a-secret` in `.env`.
4. Issue a key via `POST /admin/api-keys` with the admin bearer token.
5. Run `scripts/loadtest_stream.py --rungs 1,10,100 --per-rung 50`, then annotate the JSON artifact with trigger
   A/C/D verdicts using D04a's thresholds.

Report the artifact path, `status_counts`, `ok/requests` per rung, and `overhead_p99_ms` per rung. Label results
**VERIFIED BY RUNTIME** and state that they measure SabiRoute's overhead against a synthetic provider only.
Do not put numbers in README or marketing. Never edit `config/config.yaml` for this run.

## Then

Write D07 only after the D06 trigger; keep all other business documents as-is. Ask the owner before committing
anything or before changing an accepted decision.
