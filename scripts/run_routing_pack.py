#!/usr/bin/env python3
"""Run the pinned PL-14 routing benchmark pack; exit nonzero on any failure.

T4-01 (proof gate: "Regression fail blocks merge"). CI runs this after the
test suite. It loads the committed pack under ``benchmarks/routing/``,
holds it to the T2 integrity gates (provenance, secret scan, content
digest, chronology), replays every scenario through the real Router with
no provider execution, and writes the T3 report artifacts (canonical
JSON + human explanation) beside the pack. A failing verdict, a tampered
or stale pin, or any gate refusal exits 1 -- a regression blocks merge.

The runner registry is the in-memory ``make_config`` shape (same
deployments the tests use) so the pinned pack's candidate deployments
resolve identically locally and in CI. No credentials are read: the
runner never calls a provider.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_SRC = _REPO / "src"
sys.path.insert(0, str(_SRC))
sys.path.insert(0, str(_REPO / "tests"))

from conftest import make_config  # noqa: E402

from sabiroute.benchmarks.routing_pack_report import (  # noqa: E402
    prune_artifacts,
    render_text,
    run_and_report,
)
from sabiroute.benchmarks.routing_packs import load_pack  # noqa: E402
from sabiroute.providers.registry import registry_from_config  # noqa: E402

PACK_DIR = _REPO / "benchmarks" / "routing"
PACK_PATH = PACK_DIR / "routing-regression-v1.yaml"
BASELINE_POLICY_VERSION = "deterministic-v1"
BASELINE_HEX = "a" * 64


def main() -> int:
    pack = load_pack(PACK_PATH)
    registry = registry_from_config(make_config())
    report, json_text, name = run_and_report(
        pack,
        registry,
        baseline_policy_version=BASELINE_POLICY_VERSION,
        computed_baseline_sha256_hex=BASELINE_HEX,
    )
    (PACK_DIR / name).write_text(json_text + "\n", encoding="utf-8")
    (PACK_DIR / (name.removesuffix(".json") + ".txt")).write_text(
        render_text(report), encoding="utf-8"
    )
    prune_artifacts(PACK_DIR, keep=10)
    print(f"{name}: {report['status']} "
          f"({report['summary']['passed']}/{report['summary']['total']})")
    return 0 if report["status"] == "pass" else 1



if __name__ == "__main__":
    raise SystemExit(main())
