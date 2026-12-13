"""PL-14 Tier 3 reporting + Tier 5 retention: result, explanation, artifacts.

T3-01 (proof gate: "JSON result is stable"): ``pack_report`` renders a
:class:`~sabiroute.benchmarks.routing_packs.PackVerdict` plus the observed
outcomes from a run into a single JSON-stable dict, and ``render_json``
serialises it canonically (sorted keys, fixed float discipline via
``json``'s default ``repr`` of the copied router scores). The same pack,
baseline and registry therefore produce byte-identical JSON across runs.

T3-02 (proof gate: "Score and fallback reasons are visible"):
``render_text`` renders one human route explanation per scenario --
selected deployment (or typed refusal), selection/fallback reason, ranked
candidates with their scores, and every exclusion (capability-denied with
reasons, unhealthy/cooling, attempted) -- copied from the router's own
``RouteExplanation`` captured by the runner. Nothing is re-scored or
re-derived here; a scenario whose run predates explanation capture renders
as "explanation unavailable", never an invented reason.

T3-03 (proof gate: "Runs are reproducibly named"): ``artifact_name``
derives a run's artifact filename from pinned content only -- pack name
and version, baseline policy version, and a short digest of the report
body. No wall-clock timestamp enters the name (a run has no meaningful
"when" beyond the scenario clock; inventing one would break
reproducibility and the no-invented-timestamps rule).

This module performs no routing and no provider execution; it only renders
results the T1 runner already produced, plus ``run_and_report`` which runs
the T2-checked runner and renders in one call.

Tier 5 hardening lives here at the artifact boundary: ``run_and_report``
enforces the same per-pack wall-clock budget as the T1 runner, and
``prune_artifacts`` implements the T5-03 retention policy -- only files
matching this module's own ``artifact_name`` shape are ever considered
for deletion, the newest ``keep`` runs are retained, and the pinned pack
file itself is never touched.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..providers.registry import ProviderRegistry
    from .routing_packs import ObservedOutcome, PackManifest, PackVerdict

__all__ = [
    "REPORT_SCHEMA_VERSION",
    "artifact_name",
    "pack_report",
    "prune_artifacts",
    "render_json",
    "render_text",
    "run_and_report",
]

#: Report document version. Bump only on an incompatible report shape.
REPORT_SCHEMA_VERSION = 1


def _scenario_report(verdict: Any, observed: ObservedOutcome | None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "scenario_id": verdict.scenario_id,
        "status": "pass" if verdict.passed else "fail",
        "reasons": list(verdict.reasons),
        "observed_outcome": observed.outcome if observed is not None else None,
        "observed_deployment": observed.deployment if observed is not None else None,
        "capability_states": (
            dict(sorted(observed.capability_states)) if observed is not None else {}
        ),
        "explanation": observed.explanation if observed is not None else None,
    }
    return entry


def pack_report(
    manifest: PackManifest,
    verdict: PackVerdict,
    observed: Mapping[str, ObservedOutcome],
) -> dict[str, Any]:
    """T3-01: the stable machine-readable result for one pack run.

    Identity comes from the manifest + verdict pins, never from the wall
    clock. ``content_sha256`` is included when the pack carries a pin so a
    report is attributable to the exact fixture content that produced it.
    """
    scenarios = [
        _scenario_report(scenario_verdict, observed.get(scenario_verdict.scenario_id))
        for scenario_verdict in verdict.scenario_verdicts
    ]
    passed = sum(1 for entry in scenarios if entry["status"] == "pass")
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "pack": manifest.name,
        "pack_version": manifest.version,
        "source": manifest.source,
        "baseline_policy_version": verdict.baseline_policy_version,
        "baseline_pin": verdict.baseline_pin,
        "content_sha256": manifest.content_sha256,
        "status": "pass" if verdict.passed else "fail",
        "summary": {
            "total": len(scenarios),
            "passed": passed,
            "failed": len(scenarios) - passed,
        },
        "scenarios": scenarios,
    }


def render_json(report: Mapping[str, Any]) -> str:
    """Canonical JSON rendering: sorted keys, deterministic across runs."""
    return json.dumps(report, sort_keys=True, separators=(",", ":"))


def report_digest(report: Mapping[str, Any]) -> str:
    return hashlib.sha256(render_json(report).encode("utf-8")).hexdigest()


def artifact_name(report: Mapping[str, Any]) -> str:
    """T3-03: reproducibly named artifact for a run.

    ``<pack>-<version>--<baseline_policy_version>--<digest12>.json`` where
    the digest covers the whole canonical report body. Same run => same
    name; any content, verdict or pin change => a different name.
    """
    digest = report_digest(report)[:12]
    return (
        f"{report['pack']}-{report['pack_version']}"
        f"--{report['baseline_policy_version']}--{digest}.json"
    )


def _fmt_scores(explanation: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    for score in explanation.get("candidate_scores") or []:
        rendered = "unscored" if score.get("score") is None else f"score={score['score']}"
        lines.append(
            f"    {score['deployment']}: {rendered}"
            f" success_rate={score.get('success_rate')}"
            f" avg_latency_ms={score.get('average_latency_ms')}"
        )
    return lines


def render_text(report: Mapping[str, Any]) -> str:
    """T3-02: human-readable route explanation per scenario.

    Shows, for every scenario: pass/fail with verdict reasons, the
    selected deployment or typed refusal, the selection reason, the
    scoring fallback reason, ranked candidates with scores, and every
    exclusion with its reason. All values are copied from the captured
    router explanation; missing explanations are labelled unavailable.
    """
    lines: list[str] = [
        f"Pack {report['pack']} v{report['pack_version']} "
        f"(baseline {report['baseline_policy_version']} {report['baseline_pin']})",
        f"Status: {report['status']} "
        f"({report['summary']['passed']}/{report['summary']['total']} scenarios passed)",
    ]
    for entry in report["scenarios"]:
        lines.append("")
        lines.append(f"Scenario {entry['scenario_id']}: {entry['status']}")
        for reason in entry["reasons"]:
            lines.append(f"  verdict: {reason}")
        explanation = entry.get("explanation")
        if explanation is None:
            lines.append("  explanation unavailable (run predates T3 capture)")
            continue
        if explanation.get("selected") is not None:
            lines.append(f"  selected: {explanation['selected']}")
        else:
            lines.append(
                f"  refused: {explanation.get('refusal')}"
                f" ({explanation.get('refusal_detail', '')})"
            )
        if explanation.get("selection_reason"):
            lines.append(f"  selection: {explanation['selection_reason']}")
        if explanation.get("scoring_fallback_reason"):
            lines.append(f"  scoring fallback: {explanation['scoring_fallback_reason']}")
        if explanation.get("scoring_policy_version"):
            lines.append(f"  scoring policy: {explanation['scoring_policy_version']}")
        ranked = explanation.get("ranked_candidates") or []
        if ranked:
            lines.append(f"  ranked: {', '.join(ranked)}")
        lines.extend(_fmt_scores(explanation))
        excluded = explanation.get("capability_excluded_deployments") or {}
        for name in sorted(excluded):
            lines.append(f"  excluded {name}: {', '.join(excluded[name])}")
        for name in explanation.get("unhealthy_deployments") or []:
            lines.append(f"  unhealthy/cooling: {name}")
        lines.append(
            "  eligible: " + ", ".join(explanation.get("eligible_deployments") or [])
        )
    return "\n".join(lines) + "\n"



def prune_artifacts(directory: str | Path, *, keep: int = 10) -> list[str]:
    """T5-03: retention for run artifacts in ``directory``.

    Deletes all but the newest ``keep`` artifact files (by mtime) whose
    names match the ``artifact_name`` shape
    (``<pack>-<version>--<baseline>--<digest12>.json`` and its ``.txt``
    companion). Files that do not match the shape -- including the pinned
    pack YAML -- are never deleted. Returns the deleted file names.
    Temporary data follows policy: nothing outside the artifact naming
    scheme is cleanup's business.
    """
    # ``keep`` is a retention count; refuse nonsense rather than deleting all.
    if keep < 1:
        raise ValueError("keep must be >= 1")
    shape = re.compile(r"^[A-Za-z0-9._-]+--[A-Za-z0-9._-]+--[0-9a-f]{12}\.(json|txt)$")
    root = Path(directory)
    if not root.is_dir():
        return []
    artifacts = [
        path for path in root.iterdir() if path.is_file() and shape.match(path.name)
    ]
    artifacts.sort(key=lambda path: (path.stat().st_mtime, path.name), reverse=True)
    deleted: list[str] = []
    for path in artifacts[keep:]:
        path.unlink()
        deleted.append(path.name)
    return sorted(deleted)

def run_and_report(
    manifest: PackManifest,
    registry: ProviderRegistry,
    *,
    baseline_policy_version: str,
    computed_baseline_sha256_hex: str | None = None,
) -> tuple[dict[str, Any], str, str]:
    """Run the T2-checked pack once; return (report, json_text, artifact_name).

    Refusals from the integrity gate raise before any replay, exactly as
    ``run_pack_checked`` does. One replay total: the observed outcomes are
    collected here and verdicted via T0 ``verdict_for_pack`` (the same call
    the T1 runner makes), so explanations in the report are the very
    outcomes the verdict judged -- never a second, re-derived replay.
    """
    from .routing_pack_integrity import validate_pack_for_run
    from .routing_pack_runner import MAX_RUN_SECONDS, replay_one
    from .routing_packs import PackError, verdict_for_pack

    validate_pack_for_run(manifest)
    observed: dict[str, Any] = {}
    started = time.perf_counter()
    for fixture in manifest.scenarios:
        observed[fixture.id] = replay_one(fixture, registry)
        if time.perf_counter() - started > MAX_RUN_SECONDS:
            raise PackError(
                "limit",
                f"Pack run exceeded {MAX_RUN_SECONDS:.0f}s budget (PL14-T5-01); refused.",
            )
    verdict = verdict_for_pack(
        manifest,
        baseline_policy_version=baseline_policy_version,
        observed=observed,
        computed_baseline_sha256_hex=computed_baseline_sha256_hex,
    )
    report = pack_report(manifest, verdict, observed)
    return report, render_json(report), artifact_name(report)
