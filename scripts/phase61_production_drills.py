#!/usr/bin/env python
"""Phase 61 production drills: a real load drill and a real backup/restore.

Both drills run against disposable infrastructure and a loopback stub
provider, so no credential and no external provider is involved. The script
prints a JSON record and writes it to ``--out`` when asked.

Load drill: the gateway is served by uvicorn on 127.0.0.1 and driven over a
real socket by :func:`sabiroute.readiness.run_load_drill`. The provider is a
``kind: local`` deployment pointing at a loopback stub, which is the shipped
shape for a local model and needs no key.

Backup/restore drill: ``pg_dump`` the disposable database, restore it into a
second disposable database, and compare table and row counts. A restore that
opens but is missing rows is a failure, not a pass.

Usage:
    SABIROUTE_DRILL_PG_URL=postgresql:///sabiroute_drill_test \
        uv run python scripts/phase61_production_drills.py --out /tmp/drill.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.providers.litellm_client import LiteLLMClient
from sabiroute.readiness import run_load_drill
from sabiroute.security.keys import issue_api_key
from sabiroute.security.store import PostgresApiKeyStore

PG_ENV = "SABIROUTE_DRILL_PG_URL"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _stub_completion(request: Any) -> JSONResponse:
    """A loopback provider: fixed body, no credential, no network."""
    return JSONResponse(
        {
            "id": "chatcmpl-drill",
            "object": "chat.completion",
            "model": "drill-local",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        }
    )


def _stub_app() -> Starlette:
    return Starlette(
        routes=[Route("/v1/chat/completions", _stub_completion, methods=["POST"])]
    )


def _serve(app: Any, port: int) -> uvicorn.Server:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError(f"server on port {port} did not start")
    return server


def _drill_config() -> SabiRouteConfig:
    """One chat deployment. The provider is the injected loopback client."""
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "drill-local",
                        "capabilities": {"chat": True, "streaming": True},
                        "litellm_params": {
                            "model": "openai/drill-local",
                            "api_key": "os.environ/DRILL_PROVIDER_KEY",
                        },
                    }
                ]
            }
        )
    )


def run_load_drill_record(
    *, requests: int, concurrency: int, pg_url: str
) -> dict[str, Any]:
    provider_port = _free_port()
    provider = _serve(_stub_app(), provider_port)
    gateway_port = _free_port()
    store = PostgresApiKeyStore(pg_url)
    try:
        state = build_gateway_state(
            config=_drill_config(),
            client=LiteLLMClient(base_url=f"http://127.0.0.1:{provider_port}"),
            key_store=store,
        )
        _, plaintext = issue_api_key(
            store, project_id="drill-project", name="phase61 drill key"
        )
        gateway = _serve(create_app(state=state), gateway_port)
        base = f"http://127.0.0.1:{gateway_port}"
        headers = {"Authorization": f"Bearer {plaintext}"}
        body = {
            "model": "drill-local",
            "messages": [{"role": "user", "content": "drill"}],
        }

        async def probe() -> bool:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{base}/v1/chat/completions", json=body, headers=headers
                )
                return response.status_code == 200

        report = asyncio.run(
            run_load_drill(probe, requests=requests, concurrency=concurrency)
        )
        record = report.as_dict()
        record["requests"] = requests
        record["concurrency"] = concurrency
        record["provider"] = "loopback stub behind the real LiteLLM client, no credential"
        record["transport"] = "real TCP socket on 127.0.0.1"
        gateway.should_exit = True
        provider.should_exit = True
        return record
    finally:
        store.close()


def _psql(url: str, sql: str) -> str:
    result = subprocess.run(
        ["psql", url, "-tAc", sql], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def run_backup_restore_record(*, pg_url: str, restore_url: str) -> dict[str, Any]:
    """Dump the drill database, restore it, and compare what came back."""
    dump_path = Path("/tmp") / f"phase61-drill-{os.getpid()}.dump"
    started = time.perf_counter()
    subprocess.run(
        ["pg_dump", "--format=custom", "--file", str(dump_path), pg_url],
        check=True,
        capture_output=True,
    )
    dump_seconds = time.perf_counter() - started
    started = time.perf_counter()
    subprocess.run(
        ["pg_restore", "--clean", "--if-exists", "--dbname", restore_url, str(dump_path)],
        check=True,
        capture_output=True,
    )
    restore_seconds = time.perf_counter() - started

    tables_sql = (
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'public'"
    )
    source_tables = int(_psql(pg_url, tables_sql))
    restored_tables = int(_psql(restore_url, tables_sql))
    rows_sql = "SELECT count(*) FROM sabiroute_request_usage"
    source_rows = int(_psql(pg_url, rows_sql))
    restored_rows = int(_psql(restore_url, rows_sql))
    dump_path.unlink(missing_ok=True)
    return {
        "source_tables": source_tables,
        "restored_tables": restored_tables,
        "source_request_usage_rows": source_rows,
        "restored_request_usage_rows": restored_rows,
        "dump_seconds": round(dump_seconds, 3),
        "restore_seconds": round(restore_seconds, 3),
        "passed": (
            source_tables == restored_tables
            and source_rows == restored_rows
            and source_tables > 0
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--restore-url", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    pg_url = os.environ.get(PG_ENV)
    if not pg_url:
        sys.stderr.write(f"{PG_ENV} is not set; refusing to run a drill\n")
        return 2
    restore_url = args.restore_url or os.environ.get("SABIROUTE_DRILL_RESTORE_URL")
    if not restore_url:
        sys.stderr.write(
            "SABIROUTE_DRILL_RESTORE_URL is not set; the restore target must be "
            "a second disposable database\n"
        )
        return 2

    record = {
        "phase": 61,
        "load_drill": run_load_drill_record(
            requests=args.requests, concurrency=args.concurrency, pg_url=pg_url
        ),
        "backup_restore_drill": run_backup_restore_record(
            pg_url=pg_url, restore_url=restore_url
        ),
    }
    text = json.dumps(record, indent=2, sort_keys=True)
    sys.stdout.write(text + "\n")
    if args.out:
        Path(args.out).write_text(text + "\n")
    return 0 if record["load_drill"]["passed"] and record["backup_restore_drill"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
