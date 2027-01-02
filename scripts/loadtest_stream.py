#!/usr/bin/env python3
"""Streaming load test for SabiRoute (ADR-002 triggers A, C, D).

Runs a concurrency ladder against a base URL, measuring *observed* gateway
overhead and recording the rung table as an evidence artefact.

Requirements:
  * A running SabiRoute instance pointed at the mock provider
    (``python3 -I scripts/mock_provider.py``), so no live provider spend occurs.
  * ``httpx`` (already a project dependency).
  * Env: SABIROUTE_BASE_URL, SABIROUTE_API_KEY, SABIROUTE_MODEL (optional),
    SABIROUTE_MOCK_TTFT_MS (the delay configured on the mock, for overhead math).

Trigger B (event-loop lag) is NOT measurable from the client process and is not
reported here; it needs an in-process sampler (separate slice).

Usage:
    python3 -I scripts/loadtest_stream.py --rungs 1,10,100 --per-rung 50

Exit code is 0 when the run completes, regardless of pass/fail per rung; the
artefact records the verdict. A gate that fails should fail loudly in review,
not in CI.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

try:
    import httpx
except ModuleNotFoundError:  # pragma: no cover - environment check
    print("httpx is required: run with `uv run python scripts/loadtest_stream.py`", file=sys.stderr)
    raise SystemExit(2) from None


def _git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip()
    except Exception:  # noqa: BLE001 - evidence best effort
        return "unknown"


async def _one_stream(client: httpx.AsyncClient, url: str, key: str, model: str) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "load test"}],
        "stream": True,
    }
    started = time.perf_counter()
    first_byte_ms = None
    chunks = 0
    error = None
    status = None
    try:
        async with client.stream(
            "POST", url, json=body, headers={"authorization": f"Bearer {key}"}
        ) as response:
            status = response.status_code
            async for line in response.aiter_lines():
                if first_byte_ms is None and line.startswith("data:"):
                    first_byte_ms = (time.perf_counter() - started) * 1000.0
                if line.startswith("data:"):
                    chunks += 1
    except Exception as exc:  # noqa: BLE001 - classify, never swallow silently
        error = f"{type(exc).__name__}: {exc}"
    total_ms = (time.perf_counter() - started) * 1000.0
    return {
        "status": status,
        "total_ms": total_ms,
        "ttfb_ms": first_byte_ms,
        "chunks": chunks,
        "error": error,
    }


def _pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(p * (len(ordered) - 1)))))
    return ordered[index]


def _rss_mb() -> float | None:
    """Best-effort current-process RSS; for trigger D read the *server's* RSS."""
    try:
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    except Exception:  # noqa: BLE001
        return None


async def run_rung(url: str, key: str, model: str, concurrency: int, total: int) -> dict:
    limits = httpx.Limits(
        max_connections=concurrency + 20,
        max_keepalive_connections=concurrency + 20,
    )
    timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=60.0)
    semaphore = asyncio.Semaphore(concurrency)
    results: list[dict] = []

    async with httpx.AsyncClient(limits=limits, timeout=timeout) as client:
        async def worker() -> None:
            async with semaphore:
                results.append(await _one_stream(client, url, key, model))

        started = time.perf_counter()
        await asyncio.gather(*(worker() for _ in range(total)))
        elapsed = time.perf_counter() - started

    ok = [r for r in results if r["error"] is None and r["status"] == 200]
    totals = [r["total_ms"] for r in ok]
    ttfb = [r["ttfb_ms"] for r in ok if r["ttfb_ms"] is not None]
    status_counts: dict[str, int] = {}
    for r in results:
        key = str(r["status"]) if r["error"] is None else "transport-error"
        status_counts[key] = status_counts.get(key, 0) + 1
    return {
        "concurrency": concurrency,
        "requests": total,
        "ok": len(ok),
        "failed": len(results) - len(ok),
        "status_counts": dict(sorted(status_counts.items())),
        "errors": sorted({r["error"] for r in results if r["error"]})[:5],
        "total_p50_ms": round(statistics.median(totals), 1) if totals else None,
        "total_p99_ms": round(_pct(totals, 0.99), 1) if totals else None,
        "ttfb_p50_ms": round(statistics.median(ttfb), 1) if ttfb else None,
        "ttfb_p99_ms": round(_pct(ttfb, 0.99), 1) if ttfb else None,
        "throughput_rps": round(len(ok) / elapsed, 2) if elapsed else None,
        "wall_s": round(elapsed, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="SabiRoute streaming load test")
    parser.add_argument("--rungs", default="1,10,100", help="comma-separated concurrency levels")
    parser.add_argument("--per-rung", type=int, default=50, help="requests per rung")
    parser.add_argument(
        "--out", default="", help="evidence path (default artifacts/loadtest-<sha>-<ts>.json)"
    )
    args = parser.parse_args()

    base = os.environ.get("SABIROUTE_BASE_URL", "http://127.0.0.1:8000")
    key = os.environ.get("SABIROUTE_API_KEY", "")
    model = os.environ.get("SABIROUTE_MODEL", "mock-model")
    mock_ttft = int(os.environ.get("SABIROUTE_MOCK_TTFT_MS", "300"))
    if not key or "..." in key or key.startswith("<"):
        print(
            "SABIROUTE_API_KEY is required and must be a real dev key, quoted.\n"
            "  SABIROUTE_API_KEY='sk-...' uv run python scripts/loadtest_stream.py\n"
            "Unquoted <...> is read by zsh as input redirection, not as a value.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    url = base.rstrip("/") + "/v1/chat/completions"

    # Preflight: fail with an actionable message instead of a wall of connection errors.
    # Any HTTP answer counts as "up" — SabiRoute's public health route is /health, but the
    # point of this probe is reachability, not route conformance.
    try:
        with httpx.Client(timeout=5.0) as probe:
            probe.get(base.rstrip("/") + "/health")
    except Exception as exc:  # noqa: BLE001 - preflight only
        print(
            f"no SabiRoute answering at {base} ({type(exc).__name__}).\n"
            "Start it first, in another terminal, pointed at the mock:\n"
            "  uv run uvicorn sabiroute.main:app --port 8000\n"
            "and confirm the config routes your test model to http://127.0.0.1:8081.",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    sha = _git_sha()
    stamp = time.strftime("%Y%m%dT%H%M%S")
    out_path = Path(args.out or f"artifacts/loadtest-{sha}-{stamp}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rungs = [int(x) for x in args.rungs.split(",") if x.strip()]
    rows = []
    for concurrency in rungs:
        row = asyncio.run(run_rung(url, key, model, concurrency, args.per_rung))

        # Systematic failure is a diagnostic, not a measurement. Stop and say why.
        if row["ok"] == 0 and concurrency == rungs[0]:
            codes = ", ".join(f"{k}×{v}" for k, v in row["status_counts"].items())
            print(
                f"every request failed at concurrency {concurrency} (status: {codes}).\n"
                "This run measures nothing. Usual causes, in order:\n"
                "  401/403 -> the key is not in the key store of the instance on that port,\n"
                "             or SABIROUTE_ADMIN_KEY / auth mode differs.\n"
                "  404     -> wrong base URL path; expected /v1/chat/completions.\n"
                "  400     -> SABIROUTE_MODEL is not a configured deployment.\n"
                "  429/402 -> budget or rate limit rejected the request (a real finding, but\n"
                "             re-run with one key reserved for load testing).\n"
                "Also confirm nothing else is already bound to 8000.",
                file=sys.stderr,
            )
            raise SystemExit(3)
        if row["ttfb_p50_ms"] is not None:
            row["overhead_p50_ms"] = round(max(0.0, row["ttfb_p50_ms"] - mock_ttft), 1)
        if row["ttfb_p99_ms"] is not None:
            row["overhead_p99_ms"] = round(max(0.0, row["ttfb_p99_ms"] - mock_ttft), 1)
        rows.append(row)
        print(json.dumps(row), flush=True)

    baseline = next((r for r in rows if r["concurrency"] == 1 and r.get("overhead_p99_ms")), None)
    for row in rows:
        if baseline and row.get("overhead_p99_ms"):
            row["within_2x_baseline"] = row["overhead_p99_ms"] <= 2 * baseline["overhead_p99_ms"]

    artefact = {
        "kind": "sabiroute-loadtest",
        "date": stamp,
        "commit": sha,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "base_url": base,
        "mock_ttft_ms": mock_ttft,
        "note": "Local synthetic run. Not a provider benchmark. Trigger B is not measured here.",
        "rows": rows,
    }
    out_path.write_text(json.dumps(artefact, indent=2) + "\n", encoding="utf-8")
    print(f"evidence written: {out_path}", flush=True)


if __name__ == "__main__":
    main()
