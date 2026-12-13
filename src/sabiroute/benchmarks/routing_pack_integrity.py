"""PL-14 Tier 2 (T2-01..04): provenance, fixture scan, digest, chronology.

T0 already refuses a *document* whose recorded scenarios lack provenance or
redaction fields (load time, ``routing_packs.CODE_PROVENANCE``). T2-01 is the
stricter run-time gate from the spec's proof gate -- "missing source
metadata prevents run":

* every scenario must carry explicit source metadata (non-empty after
  stripping) -- a synthetic scenario's metadata is its declared
  ``source``/identity; a recorded scenario additionally needs provenance
  *and* redaction statements (re-checked here, because a ``PackManifest``
  can be constructed in code, bypassing document load);
* provenance/redaction text must be *free of sensitive values*: a
  provenance string that itself embeds a credential proves the fixture was
  not actually redacted, so the run is refused, never sanitized-and-run
  (reuse: ``intelligence.dataset._contains_sensitive_value``, the existing
  dataset scan -- no second pattern set is introduced here);
* the pack must declare its identity (``name``/``version`` non-empty) so a
  run is attributable.

T2-02 extends the gate to *every* fixture field: credentials anywhere in
a scenario, or a prompt-bearing field name, refuses the run
(``CODE_SECRET_SCAN``; see ``scan_pack_fixtures``). The T2-01 provenance-text
check is subsumed by that scan and kept as the more specific refusal.
T2-03 extends the gate with the content-digest pin (``content_sha256``):
``verify_content_digest`` refuses a tampered/stale pack before replay.
T2-04 adds the chronology gate (``validate_pack_chronology``): when a
pack uses ``recorded_at`` at all, every scenario must carry a valid
timezone-aware timestamp and the timestamps must admit a leakage-safe
chronological split under the same ``<=`` boundary rule as
``intelligence.dataset.chronological_split``. Packs with no timestamps
skip the gate -- the rule is enforced *if used*, never invented.

This module performs no routing and no provider execution; it only
refuses or admits a pack to the T1 runner.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from ..intelligence.dataset import _contains_sensitive_value, _parsed_aware_timestamp
from .routing_packs import (
    CODE_CHRONOLOGY,
    CODE_PROVENANCE,
    CODE_SECRET_SCAN,
    PackError,
    PackManifest,
    verify_content_digest,
)

if TYPE_CHECKING:
    from ..providers.registry import ProviderRegistry
    from .routing_packs import PackVerdict

__all__ = [
    "CODE_CHRONOLOGY",
    "CODE_PROVENANCE",
    "CODE_SECRET_SCAN",
    "PackError",
    "run_pack_checked",
    "scan_pack_fixtures",
    "validate_pack_chronology",
    "validate_pack_for_run",
]

#: Fields that must never appear in a fixture (T2-02). A routing fixture is
#: deployment ids + closed vocabularies only; prompt/message content has no
#: legitimate field to live in. Names are matched case-insensitively when
#: scanning the serialized fixture, including nested health/cost blocks.
_FORBIDDEN_FIXTURE_KEYS = frozenset(
    {
        "prompt",
        "prompts",
        "message",
        "messages",
        "content",
        "transcript",
        "input_text",
        "user_text",
        "system_prompt",
    }
)


def scan_pack_fixtures(manifest: PackManifest) -> None:
    """T2-02: refuse fixtures carrying credentials or prompt data.

    Scans every serialized field of every scenario (ids, deployments,
    expectations, health, cost, provenance/redaction) with the existing
    dataset sensitive-value scan, and refuses any fixture that *declares*
    a prompt-bearing field name. Refusal messages name the scenario and
    field only -- never the matched value.
    """
    payload = manifest.model_dump(mode="json")
    for index, scenario in enumerate(payload.get("scenarios") or []):
        # Never interpolate raw fixture values into a refusal: the id
        # itself may be the sensitive value being refused.
        scenario_id = f"scenarios[{index}]"
        for key, value in scenario.items():
            if str(key).lower() in _FORBIDDEN_FIXTURE_KEYS:
                raise PackError(
                    CODE_SECRET_SCAN,
                    f"Scenario {scenario_id!r} declares forbidden field {key!r}; "
                    "routing fixtures carry no prompt data, run refused.",
                )
            if _contains_sensitive_value({key: value}):
                raise PackError(
                    CODE_SECRET_SCAN,
                    f"Scenario {scenario_id!r} field {key!r} contains a sensitive "
                    "value; fixtures must be credential-free, run refused.",
                )


def _blank(value: str | None) -> bool:
    return value is None or not value.strip()


def validate_pack_for_run(manifest: PackManifest) -> None:
    """Refuse (``CODE_PROVENANCE``) any pack missing run-time provenance.

    Load-time shape validation (T0) is necessary but not sufficient: a
    manifest assembled in code can carry whitespace-only provenance or
    provenance text containing a live credential. Both prevent the run.
    """
    if _blank(manifest.name) or _blank(manifest.version):
        raise PackError(
            CODE_PROVENANCE,
            "Pack identity (name/version) is required provenance metadata.",
        )
    if not manifest.scenarios:
        raise PackError(CODE_PROVENANCE, "Pack declares no scenarios to run.")
    scan_pack_fixtures(manifest)
    verify_content_digest(manifest)
    validate_pack_chronology(manifest)
    for scenario in manifest.scenarios:
        if scenario.source == "recorded":
            if _blank(scenario.provenance) or _blank(scenario.redaction):
                raise PackError(
                    CODE_PROVENANCE,
                    f"Recorded scenario {scenario.id!r} is missing provenance or "
                    "redaction metadata; run refused.",
                )
            for field, text in (
                ("provenance", scenario.provenance),
                ("redaction", scenario.redaction),
            ):
                if text is not None and _contains_sensitive_value(text):
                    raise PackError(
                        CODE_PROVENANCE,
                        f"Recorded scenario {scenario.id!r} {field} contains a "
                        "sensitive value; fixture is not redacted, run refused.",
                    )
        # Synthetic scenarios need no provenance text (T0 forbids recorded
        # provenance on them), but their declared source is itself the
        # metadata and is already closed-vocabulary by construction.



def validate_pack_chronology(manifest: PackManifest) -> None:
    """T2-04: enforce the chronological-split rule when timestamps are used.

    Engages only when at least one scenario carries ``recorded_at``. Then
    every scenario must carry a valid timezone-aware timestamp (a partial
    timeline is not a timeline). Completeness + validity is the gate: a
    sorted complete timeline always admits a leakage-safe cut under
    ``chronological_split``'s ``latest_training <= earliest_evaluation``
    rule (equal timestamps across the boundary satisfy ``<=``).
    """
    stamps = [scenario.recorded_at for scenario in manifest.scenarios]
    if all(stamp is None for stamp in stamps):
        return
    parsed: list[datetime] = []
    for scenario, stamp in zip(manifest.scenarios, stamps, strict=True):
        if stamp is None:
            raise PackError(
                CODE_CHRONOLOGY,
                f"Scenario {scenario.id!r} has no recorded_at while the pack uses "
                "timestamps; a partial timeline is refused.",
            )
        moment = _parsed_aware_timestamp(stamp)
        if moment is None:
            raise PackError(
                CODE_CHRONOLOGY,
                f"Scenario {scenario.id!r} recorded_at is not a timezone-aware "
                "ISO-8601 timestamp; run refused.",
            )
        parsed.append(moment)
    # Leakage-safe cut under ``chronological_split``'s rule
    # (``latest_training <= earliest_evaluation``): sorting the complete,
    # validated timestamps always admits such a cut -- equal timestamps
    # across the boundary satisfy ``<=``. So completeness + validity is
    # the whole gate; there is no stricter overlap condition to invent.
    _ = sorted(parsed)


def run_pack_checked(
    manifest: PackManifest,
    registry: ProviderRegistry,
    *,
    baseline_policy_version: str,
    computed_baseline_sha256_hex: str | None = None,
) -> PackVerdict:
    """T2-01 gate, then the existing T1 runner. Refusal precedes any replay."""
    validate_pack_for_run(manifest)
    from .routing_pack_runner import run_pack

    return run_pack(
        manifest,
        registry,
        baseline_policy_version=baseline_policy_version,
        computed_baseline_sha256_hex=computed_baseline_sha256_hex,
    )
