"""Subcommand dispatch for `sabiroute config ...` and `sabiroute setup ...`.

Kept out of `main.py` so the server entry point stays a server entry point, and
so these paths can be exercised without importing uvicorn's runtime.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from .policy import PolicyError
from .setup_cli import SetupError, run_doctor, setup_dry_run, setup_write

EXIT_OK = 0
EXIT_POLICY = 2
EXIT_USAGE = 64


def _usage() -> str:
    return (
        "usage:\n"
        "  sabiroute config validate --file <path>\n"
        "  sabiroute config diff --file <path> --against <path>\n"
        "  sabiroute config apply --file <path> [--write]\n"
        "  sabiroute setup <client> [--write <path>] [--base-url <url>]\n"
        " sabiroute outcomes export\n"
        " sabiroute eval run --corpus <name> --route <id> [--route <id> ...]\n"
        " sabiroute eval report <run-id> [--json] [--compare <run-id>]\n"
        " sabiroute queue status\n"
        " sabiroute queue drain [--limit N] [--concurrency K] [--dry-run]\n"
        " sabiroute queue purge --expired\n"
        " sabiroute registry list|get|verify ...\n"
    )


def _option(args: list[str], name: str) -> str | None:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _refusal_code(exc: Exception) -> str:
    """The stable code naming why a start would refuse this config."""
    code = getattr(exc, "code", None)
    if code is not None:
        return str(code)
    from .config.loader import CODE_CONFIG_SCHEMA

    return CODE_CONFIG_SCHEMA


def dispatch(argv: list[str]) -> int:
    command = argv[0]
    rest = argv[1:]

    if command == "setup":
        return _setup(rest)
    if command == "doctor":
        return _doctor(rest)
    if command == "config":
        return _config(rest)
    if command == "outcomes":
        return _outcomes(rest)
    if command == "eval":
        return _eval(rest)
    if command == "queue":
        return _queue(rest)
    if command == "registry":
        from .registry_cli import run_registry_command

        return run_registry_command(rest)

    print(_usage(), file=sys.stderr)
    return EXIT_USAGE


def _outcomes(args: list[str]) -> int:
    """`sabiroute outcomes export` -- metadata-only JSON lines (FS-011)."""
    if not args or args[0] != "export":
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is required for outcomes export", file=sys.stderr)
        return EXIT_POLICY
    from sqlalchemy import create_engine

    from . import outcomes

    engine = create_engine(url)
    try:
        sys.stdout.write(outcomes.export_jsonl(engine))
    except Exception as exc:  # noqa: BLE001 - a CLI reports, it does not trace
        print(f"export failed: {exc}", file=sys.stderr)
        return EXIT_POLICY
    finally:
        engine.dispose()
    return EXIT_OK


def _setup(args: list[str]) -> int:
    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    client = args[0]
    base_url = _option(args, "--base-url") or "http://127.0.0.1:8000"
    write_to = _option(args, "--write")

    try:
        if write_to is None:
            # Dry run is the default: print and start nothing.
            sys.stdout.write(setup_dry_run(client, base_url))
            return EXIT_OK

        result = setup_write(client, base_url, Path(write_to))
        print(f"wrote {result['written']}")
        if result["backup"]:
            print(f"backup {result['backup']}")
        print(f"template {result['provenance']}")
        print("next: restart the service, then point your client at the base URL")
        return EXIT_OK
    except (SetupError, OSError) as exc:
        print(f"setup failed: {exc}", file=sys.stderr)
        return EXIT_POLICY


def _doctor(args: list[str]) -> int:
    """PL16-T3-03: `sabiroute doctor <path> [--against <path>] [--pack <path>] [--json]`."""
    import json as _json

    file_target = _option(args, "--file")
    if not args and file_target is None:
        print(
            "usage: sabiroute doctor <path> [--against <path>] [--pack <path>] [--json]",
            file=sys.stderr,
        )
        return EXIT_USAGE
    target = file_target or args[0]
    if target.startswith("-"):
        print(
            "usage: sabiroute doctor <path> [--against <path>] [--pack <path>] [--json]",
            file=sys.stderr,
        )
        return EXIT_USAGE
    against = _option(args, "--against")
    pack = _option(args, "--pack")
    report = run_doctor(
        Path(target),
        against=Path(against) if against else None,
        pack=Path(pack) if pack else None,
    )
    if "--json" in args:
        print(_json.dumps(report.as_dict(), sort_keys=True))
    else:
        sys.stdout.write(report.render_text())
    return report.exit_code


def _config(args: list[str]) -> int:
    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    action = args[0]
    if action == "doctor":
        # Alias of top-level `sabiroute doctor` (PL16-T3-03): stand-alone
        # validation, no cross-check load required.
        return _doctor(args[1:])
    path = _option(args, "--file")
    if path is None:
        print("--file is required", file=sys.stderr)
        return EXIT_USAGE

    from .gateway import DEFAULT_ROUTES_PATH
    from .policy import (
        config_routing_table,
        policy_routing_table,
        shipped_policy_names,
    )
    from .setup_cli import config_apply, config_diff, config_validate

    # Cross-check inputs, loaded the way a real start loads them. Without these
    # the subcommand was blind to every code that needs config.yaml to decide:
    # unknown_alias, unknown_policy, missing_deployment and conflict.
    try:
        from .config.loader import ConfigLoadError, load_config

        # A start reads SABIROUTE_CONFIG_PATH when it is set (gateway.py:231),
        # so the cross-check must read the same file the service would.
        payload = load_config(os.environ.get("SABIROUTE_CONFIG_PATH") or None)
        base = config_routing_table(payload)
        cross = {
            "config_aliases": set(base),
            "known_deployments": set(base.values()),
            "known_policies": shipped_policy_names(Path(DEFAULT_ROUTES_PATH)),
        }
    except (ConfigLoadError, PolicyError) as exc:
        # The same refusal a start gives: a clean code and exit 2, not a
        # traceback. A bad SABIROUTE_POLICY_FILE lands here.
        print(f"{_refusal_code(exc)}: {exc}", file=sys.stderr)
        return EXIT_POLICY

    try:
        if action == "validate":
            loaded = config_validate(Path(path), **cross)
            # The merge itself is what raises `conflict`, and a start performs
            # it, so validation must perform it too.
            policy_routing_table(loaded, base)
            print(
                f"ok  {loaded.document.policy_name}@"
                f"{loaded.document.schema_version}  "
                f"{len(loaded.document.routes)} routes  0 warnings"
            )
            print(f"digest {loaded.digest}")
            return EXIT_OK

        if action == "diff":
            against_path = _option(args, "--against")
            against: dict[str, str] = {}
            if against_path:
                against = config_validate(Path(against_path), **cross).routing_table
            loaded, lines = config_diff(Path(path), against, base=base, **cross)
            for line in lines:
                print(line)
            print(f"digest {loaded.digest}")
            return EXIT_OK

        if action == "apply":
            loaded, (outcome, target) = config_apply(
                Path(path), write="--write" in args, base=base, **cross
            )
            state = {
                "written": f"written to {target}",
                "present": f"already in place, nothing written ({target})",
                "checked": "check-only, nothing written",
                "nowhere": "no destination resolved, nothing written",
            }[outcome]
            print(
                f"ok  {loaded.document.policy_name}@"
                f"{loaded.document.schema_version}  {len(loaded.document.routes)} routes"
                f"  {state}"
            )
            print(f"digest {loaded.digest}")
            if outcome == "written":
                print("restart the service to load the new policy")
            elif outcome != "present":
                print("pass --write to apply, then restart the service")
            return EXIT_OK
    except PolicyError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return EXIT_POLICY

    print(_usage(), file=sys.stderr)
    return EXIT_USAGE


def _eval(args: list[str]) -> int:
    """FS-012: synthetic shadow evaluation. Off the request path by design."""
    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    action = args[0]
    if action == "run":
        return _eval_run(args[1:])
    if action == "report":
        return _eval_report(args[1:])
    print(_usage(), file=sys.stderr)
    return EXIT_USAGE


def _queue(args: list[str]) -> int:
    """FS-013: the offline queue's operator verbs. Manual by default (D-6)."""
    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    action = args[0]

    from .config.loader import load_config
    from .queue.store import QueueError, QueueStore

    settings = load_config().queue
    store = QueueStore(settings.path)

    if action == "status":
        # Status stays readable with the flag off: entries already on disk are
        # not deleted by a rollback (§8).
        try:
            status = store.status()
        except QueueError as exc:
            print(f"queue {exc.kind}: {exc.detail}", file=sys.stderr)
            return EXIT_POLICY
        print(f"state: {status['state']}")
        print(f"path: {status['path']}")
        for state, count in status["counts"].items():
            print(f"  {state}: {count}")
        print(f"duplicate_risk: {status['duplicate_risk']}")
        return EXIT_OK

    if not settings.enabled:
        print("queue_disabled", file=sys.stderr)
        return EXIT_POLICY

    if action == "purge":
        if "--expired" not in args:
            print(_usage(), file=sys.stderr)
            return EXIT_USAGE
        try:
            result = store.purge()
        except QueueError as exc:
            print(f"queue {exc.kind}: {exc.detail}", file=sys.stderr)
            return EXIT_POLICY
        print(f"marked_expired: {result['marked_expired']}")
        print(f"deleted: {result['deleted']}")
        return EXIT_OK

    if action == "drain":
        if "--limit" in args and args.index("--limit") + 1 >= len(args):
            print("queue drain: --limit requires a value", file=sys.stderr)
            return EXIT_USAGE
        limit_text = _option(args, "--limit")
        limit: int | None = None
        if limit_text is not None:
            try:
                limit = int(limit_text)
            except ValueError:
                print(
                    f"queue drain: --limit must be an integer, got {limit_text!r}",
                    file=sys.stderr,
                )
                return EXIT_USAGE
            if limit < 1:
                print("queue drain: --limit must be at least 1", file=sys.stderr)
                return EXIT_USAGE
        dry_run = "--dry-run" in args
        concurrency: int | None = None
        if "--concurrency" in args:
            if args.index("--concurrency") + 1 >= len(args):
                print("queue drain: --concurrency requires a value", file=sys.stderr)
                return EXIT_USAGE
            try:
                concurrency = int(_option(args, "--concurrency") or "")
            except ValueError:
                print(
                    f"queue drain: --concurrency must be an integer, "
                    f"got {_option(args, '--concurrency')!r}",
                    file=sys.stderr,
                )
                return EXIT_USAGE
            if concurrency < 1:
                print("queue drain: --concurrency must be at least 1", file=sys.stderr)
                return EXIT_USAGE
        if concurrency is not None and not dry_run:
            # Phase 55 (P-7 slice 2): bounded-concurrency replay through the
            # BatchScheduler. Each worker runs the scheduler's own drain
            # bookkeeping via a single-entry drain, so state transitions,
            # attempts and expiry stay exactly as store.drain defines them.
            from .queue.jobs import JobFacade
            from .queue.scheduler import BatchScheduler, SchedulerConfig

            facade = JobFacade(store)
            scheduler = BatchScheduler(
                facade,
                config=SchedulerConfig(
                    max_concurrency=concurrency,
                    max_jobs_per_run=limit,
                ),
            )

            def _scheduled_replay(entry: Any) -> bool:
                # F4: claim + expiry + stranded recovery live in the store
                # (drain_one), identical to the serial drain. Two concurrent
                # schedulers cannot both claim the same entry.
                from .queue.store import DELIVERED as _DELIVERED

                result_state = store.drain_one(
                    entry.queue_id,
                    _replay_entry,
                    max_attempts=settings.max_attempts,
                )
                return result_state == _DELIVERED

            report = scheduler.run_pending(_scheduled_replay)
            print(f"replayed: {report.attempted}")
            print(f"delivered: {report.delivered}")
            print(f"failed: {report.failed}")
            print(f"refused: {len(report.refused)}")
            print(f"max_concurrency: {concurrency}")
            return EXIT_OK
        try:
            drained: dict[str, Any] = store.drain(
                _replay_entry,
                limit=limit,
                dry_run=dry_run,
                max_attempts=settings.max_attempts,
            )
        except QueueError as exc:
            print(f"queue {exc.kind}: {exc.detail}", file=sys.stderr)
            return EXIT_POLICY
        if drained["dry_run"]:
            print(f"would_replay: {len(drained['would_replay'])}")
            for entry in drained["would_replay"]:
                print(f"  {entry['queue_id']} {entry['idempotency_key']}")
            print(f"would_expire: {len(drained['would_expire'])}")
            return EXIT_OK
        print(f"replayed: {drained['replayed']}")
        print(f"delivered: {len(drained['delivered'])}")
        print(f"retained: {len(drained['retained'])}")
        print(f"failed: {len(drained['failed'])}")
        print(f"expired: {len(drained['expired'])}")
        return EXIT_OK

    print(_usage(), file=sys.stderr)
    return EXIT_USAGE


def _eval_settings() -> object:
    from .config.loader import load_config

    return load_config().shadow_eval


def _eval_run(args: list[str]) -> int:
    from .eval import CorpusError, load_corpus, render_report, run, write_run
    from .eval.runner import BudgetError

    corpus_name = _option(args, "--corpus")
    routes = [args[i + 1] for i, arg in enumerate(args) if arg == "--route" and i + 1 < len(args)]
    if corpus_name is None or not routes:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE

    settings = _eval_settings()
    if not getattr(settings, "enabled", False):
        # Flag off: no corpus is read, no call is made, no report is written.
        print("shadow_eval_disabled", file=sys.stderr)
        return EXIT_POLICY

    try:
        corpus = load_corpus(corpus_name)
    except CorpusError as exc:
        print(f"400 {exc.kind}: {exc.detail}", file=sys.stderr)
        return EXIT_POLICY

    from .eval.executor import litellm_executor

    try:
        report = run(
            corpus=corpus,
            routes=routes,
            executor=litellm_executor(),
            max_cost_usd=float(getattr(settings, "max_cost_usd", 0.0)),
            max_requests=int(getattr(settings, "max_requests", 0)),
            timeout_s=float(getattr(settings, "timeout_s", 0.0)),
        )
    except BudgetError as exc:
        print(f"400 {exc.kind}: {exc.detail}", file=sys.stderr)
        return EXIT_POLICY

    path = write_run(report)
    sys.stdout.write(render_report(report) + "\n")
    print(f"written: {path}")
    return EXIT_OK


def _eval_report(args: list[str]) -> int:
    import json

    from .eval import render_report
    from .eval.report import compare_corpora, load_run

    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    run_id = args[0]
    try:
        report = load_run(run_id)
    except FileNotFoundError:
        print(f"no such run: {run_id}", file=sys.stderr)
        return EXIT_POLICY
    except ValueError:
        print(f"invalid run id: {run_id}", file=sys.stderr)
        return EXIT_POLICY

    if "--json" in args:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        sys.stdout.write(render_report(report) + "\n")

    other = _option(args, "--compare")
    if other is not None:
        try:
            print(compare_corpora(report, load_run(other)))
        except FileNotFoundError:
            print(f"no such run: {other}", file=sys.stderr)
            return EXIT_POLICY
        except ValueError:
            print(f"invalid run id: {other}", file=sys.stderr)
            return EXIT_POLICY
    return EXIT_OK


def _replay_entry(entry: object) -> bool:
    """Replay one queued request through the gateway's own client.

    Returns ``True`` when the provider accepted it. A provider that already
    saw the idempotency key is a delivery, not a duplicate: the entry is
    marked delivered without a second call.

    The replay is the request that was stored (F44-1): every field the
    provider would have received — ``tools``, ``tool_choice``,
    ``response_format``, sampling parameters — is forwarded, not just the
    model and messages. The client's ``Idempotency-Key`` travels with it
    (F44-2), so a provider that honours it deduplicates the replay; one that
    does not is the duplicate risk ``queue status`` already states.
    """
    import asyncio
    import json

    from .providers.protocol import EngineError, build_default_engine
    from .routing.router import RouteDecision

    body = json.loads(getattr(entry, "body", "{}"))
    model = body.pop("model", None) or "default"
    messages = body.pop("messages", None) or []
    temperature = body.pop("temperature", None)
    max_tokens = body.pop("max_tokens", None)
    # A client-supplied extra_headers in the stored body must not collide
    # with the explicit parameter below (duplicate-kwarg TypeError).
    stored_headers = body.pop("extra_headers", None)
    idempotency_key = getattr(entry, "idempotency_key", None)
    extra_headers: dict[str, str] = {}
    if isinstance(stored_headers, dict):
        extra_headers.update({str(k): str(v) for k, v in stored_headers.items()})
    if idempotency_key:
        extra_headers["Idempotency-Key"] = str(idempotency_key)
    client = build_default_engine()
    try:
        asyncio.run(
            client.chat_completion(
                RouteDecision(deployment=str(model), provider="litellm"),
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                extra_headers=extra_headers or None,
                **body,
            )
        )
    except EngineError:
        return False
    return True
