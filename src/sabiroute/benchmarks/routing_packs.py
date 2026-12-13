"""PL-14 Tier 0: routing benchmark pack contract (manifest, fixtures, verdict).

Tier 0 freezes *shapes and rules only*. There is deliberately **no runner**
here (that is PL14-T1): nothing in this module executes a scenario, calls a
provider, or trains anything. A future T1 runner consumes these types and
replays :class:`ScenarioFixture` inputs through the existing deterministic
``Router`` (``routing/router.py``), ``HealthRegistry`` and ``CapabilityEvidence``
-- it never re-implements routing.

Boundaries carried over from the PL-14 spec and D13:

* Synthetic and recorded scenarios are explicitly distinguished, per pack and
  per scenario; a recorded scenario is invalid without redaction/provenance
  metadata. No timestamps, labels, propensities or costs are invented here --
  a recorded fixture's timestamps are *copied* from its source record and are
  subject to the existing chronological-split gate in ``intelligence/dataset.py``
  when a pack is ever used to split data (T2-04, not T0).
* ``unknown`` capability stays ``unknown``: expectations use the closed
  three-state vocabulary of ``capabilities.py`` and nothing in validation or
  verdict upgrades an unknown to verified support.
* Cost appears only when calculable: expectations carry a cost solely as a
  ``CostProvenance`` equality with a known source; a null/unknown cost can
  never be expected to equal a number, and unknown never defaults to zero
  (mirrors ``cost.py``).
* Baselines are pinned by ``sha256:`` digest; a malformed pin is a load-time
  refusal, matching the load-before-execution ordering in ``eval/corpus.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..capabilities import Capability
from ..cost import COST_SOURCE_UNKNOWN, CostProvenance

#: Pack document/schema version. Bump only on an incompatible shape change.
PACK_SCHEMA_VERSION = 1

#: PL14-T0-01/02 proof-gate codes. Stable: tests and future tooling branch on
#: these, never on prose (mirrors ``policy.py`` code convention).
CODE_SCHEMA = "schema"
CODE_SCHEMA_VERSION = "schema_version"
CODE_SOURCE = "source"
CODE_BASELINE = "baseline"
CODE_DUPLICATE_SCENARIO = "duplicate_scenario"
CODE_CAPABILITY = "capability"
CODE_COST = "cost"
CODE_PROVENANCE = "provenance"
CODE_SECRET_SCAN = "secret_scan"
CODE_CHRONOLOGY = "chronology"
CODE_LIMIT = "limit"

ScenarioSource = Literal["synthetic", "recorded"]
#: PL14-T5-01: fixture-size bounds. A pack is a reviewable regression
#: fixture, not a data dump: these caps keep load/run memory and time
#: bounded and refuse (``CODE_LIMIT``) before any parsing work scales
#: with document size. Values are generous for real packs (the shipped
#: CI pack has 5 scenarios) and tight enough to refuse abuse.
MAX_PACK_BYTES = 1_048_576  # 1 MiB serialized document, checked pre-parse
MAX_SCENARIOS = 500
MAX_DEPLOYMENTS_PER_SCENARIO = 64
MAX_HEALTH_PER_SCENARIO = 64
MAX_CAPABILITIES_PER_SCENARIO = 32
MAX_BASELINES = 32
MAX_TEXT_FIELD_CHARS = 2_048


#: Closed expected-outcome vocabulary. ``selected`` means the router returns a
#: deployment; the three ``*_unavailable``/exhausted outcomes are the typed
#: router errors of ``routing/router.py`` (NoCapableDeploymentError,
#: NoHealthyDeploymentError, NoRemainingDeploymentError) under D13/CLAUDE.md
#: section 7 failure names -- a provider-side explanation, never a bare
#: "unknown error".
OUTCOME_SELECTED = "selected"
OUTCOME_MODEL_UNAVAILABLE = "model_unavailable"
OUTCOME_ROUTE_UNAVAILABLE = "route_unavailable"
OUTCOME_EXHAUSTED = "exhausted"
OUTCOMES: frozenset[str] = frozenset(
    {OUTCOME_SELECTED, OUTCOME_MODEL_UNAVAILABLE, OUTCOME_ROUTE_UNAVAILABLE, OUTCOME_EXHAUSTED}
)

#: Three-state capability expectation vocabulary (``capabilities.py``):
#: an ``unknown`` expectation asserts the deployment is *not* confirmed --
#: it can never be satisfied by treating unknown as support.
CAP_VERIFIED = "verified"
CAP_UNSUPPORTED = "unsupported"
CAP_UNKNOWN = "unknown"
CAPABILITY_EXPECTATIONS: frozenset[str] = frozenset({CAP_VERIFIED, CAP_UNSUPPORTED, CAP_UNKNOWN})

_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
_SHA256_PIN = re.compile(r"^sha256:[0-9a-f]{64}$")
_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class PackError(ValueError):
    """A pack document that must not be used, with a stable machine code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CostExpectation(_Strict):
    """A calculable-cost expectation. ``cost_usd`` is required and numeric:
    an expectation of a *specific* unknown cost is meaningless, so unknown
    cost is expressed by omitting this block entirely, never by a null that
    could silently compare equal to zero."""

    cost_usd: float = Field(ge=0)
    cost_source: str
    currency: str | None = None
    price_version: str | None = None

    @field_validator("cost_source")
    @classmethod
    def _source_must_be_calculable(cls, value: str) -> str:
        if value == COST_SOURCE_UNKNOWN:
            raise ValueError("cost expectation requires a calculable cost source, not 'unknown'")
        return value

    def to_provenance(self) -> CostProvenance:
        return CostProvenance(
            cost_usd=_decimal(self.cost_usd),
            cost_source=self.cost_source,
            currency=self.currency,
            price_version=self.price_version,
        )


def _decimal(value: float) -> Any:
    from decimal import Decimal

    return Decimal(str(value))


class HealthExpectation(_Strict):
    """Health/cooldown precondition for one scenario candidate.

    ``healthy=None`` means "never measured" (``DeploymentHealth.healthy``
    cold-start state) and is preserved as unknown -- it is not healthy.
    ``in_cooldown`` is an explicit scenario input, evaluated by the T1 runner
    against a fixed scenario clock; T0 only freezes its shape."""

    deployment: str
    healthy: bool | None = None
    in_cooldown: bool = False


class ScenarioFixture(_Strict):
    """PL14-T0-02: one routing scenario with an explicit source.

    ``source`` is mandatory and never inferred: a scenario whose source is
    unstated is refused at load. ``recorded`` scenarios must additionally
    carry ``provenance`` (source decision/record reference + redaction
    statement); ``synthetic`` scenarios must not claim recorded provenance.
    """

    id: str
    source: ScenarioSource
    required_capabilities: tuple[str, ...] = Field(
        default=(), max_length=MAX_CAPABILITIES_PER_SCENARIO
    )
    candidate_deployments: tuple[str, ...] = Field(
        default=(), max_length=MAX_DEPLOYMENTS_PER_SCENARIO
    )
    eligible_deployments: tuple[str, ...] = Field(
        default=(), max_length=MAX_DEPLOYMENTS_PER_SCENARIO
    )
    capability_expectations: dict[str, str] = Field(
        default_factory=dict, max_length=MAX_CAPABILITIES_PER_SCENARIO
    )
    health: tuple[HealthExpectation, ...] = Field(
        default=(), max_length=MAX_HEALTH_PER_SCENARIO
    )
    attempted_deployments: tuple[str, ...] = Field(
        default=(), max_length=MAX_DEPLOYMENTS_PER_SCENARIO
    )
    expected_outcome: str
    expected_deployment: str | None = None
    cost: CostExpectation | None = None
    provenance: str | None = None
    redaction: str | None = None
    #: PL14-T2-04: copied source-record timestamp for recorded scenarios.
    #: Never invented: synthetic scenarios must leave this null, and the
    #: T2 chronology gate only engages when a pack uses timestamps at all.
    recorded_at: str | None = None

    @field_validator("id")
    @classmethod
    def _id_shape(cls, value: str) -> str:
        if not _NAME.match(value):
            raise ValueError(f"Scenario id {value!r} must be a lowercase slug.")
        return value

    @field_validator("required_capabilities", mode="before")
    @classmethod
    def _capabilities_known(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            known = {c.value for c in Capability}
            for item in value:
                if str(item) not in known:
                    raise ValueError(f"Unknown capability {item!r}.")
        return value

    @field_validator("capability_expectations")
    @classmethod
    def _expectations_closed(cls, value: dict[str, str]) -> dict[str, str]:
        known = {c.value for c in Capability}
        for capability, expectation in value.items():
            if capability not in known:
                raise ValueError(f"Unknown capability {capability!r}.")
            if expectation not in CAPABILITY_EXPECTATIONS:
                raise ValueError(
                    f"Capability expectation {expectation!r} for {capability!r} "
                    f"must be one of {sorted(CAPABILITY_EXPECTATIONS)}."
                )
        return value

    @model_validator(mode="after")
    def _cross_checks(self) -> ScenarioFixture:
        if self.expected_outcome not in OUTCOMES:
            raise ValueError(
                f"expected_outcome {self.expected_outcome!r} must be one of {sorted(OUTCOMES)}."
            )
        if self.expected_outcome == OUTCOME_SELECTED and not self.expected_deployment:
            raise ValueError("expected_outcome 'selected' requires expected_deployment.")
        if self.expected_outcome != OUTCOME_SELECTED and self.expected_deployment:
            raise ValueError("expected_deployment is only meaningful when outcome is 'selected'.")
        if self.expected_deployment and self.eligible_deployments and (
            self.expected_deployment not in self.eligible_deployments
        ):
            raise ValueError("expected_deployment must appear in eligible_deployments.")
        if self.source == "recorded":
            if not self.provenance or not self.redaction:
                raise ValueError(
                    "Recorded scenarios require provenance and a redaction statement."
                )
        elif self.provenance or self.redaction:
            # A synthetic scenario claiming recorded provenance would blur the
            # one distinction Tier 0 exists to freeze.
            raise ValueError("Synthetic scenarios must not carry recorded provenance/redaction.")
        for field_name in ("provenance", "redaction", "recorded_at"):
            text = getattr(self, field_name)
            if text is not None and len(text) > MAX_TEXT_FIELD_CHARS:
                raise ValueError(
                    f"{field_name} exceeds {MAX_TEXT_FIELD_CHARS} chars (PL14-T5-01 bound)."
                )
        if self.source == "synthetic" and self.recorded_at is not None:
            raise ValueError(
                "Synthetic scenarios must not carry recorded_at "
                "(no invented timestamps)."
            )
        return self


class PackManifest(_Strict):
    """PL14-T0-01: a versioned benchmark pack pinned to named baselines."""

    schema_version: int = PACK_SCHEMA_VERSION
    name: str
    version: str
    source: ScenarioSource
    baselines: dict[str, str] = Field(default_factory=dict, max_length=MAX_BASELINES)
    #: PL14-T2-03: SHA-256 pin over the scenarios+identity content digest
    #: (baselines and this field itself excluded -- a self-pin would be
    #: circular). Optional at load for T0 packs; the T2 run gate requires
    #: it and refuses any mismatch. Format: bare 64 lower-hex.
    content_sha256: str | None = None
    scenarios: tuple[ScenarioFixture, ...] = Field(default=(), max_length=MAX_SCENARIOS)

    @field_validator("content_sha256")
    @classmethod
    def _content_pin_shape(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("content_sha256 must be 64 lower-hex chars or omitted.")
        return value

    @field_validator("name")
    @classmethod
    def _name_shape(cls, value: str) -> str:
        if not _NAME.match(value):
            raise ValueError(f"Pack name {value!r} must be a lowercase slug.")
        return value

    @field_validator("version")
    @classmethod
    def _version_shape(cls, value: str) -> str:
        if not _SEMVER.match(value):
            raise ValueError(f"Pack version {value!r} must be semver (MAJOR.MINOR.PATCH).")
        return value

    @field_validator("baselines")
    @classmethod
    def _baseline_pins(cls, value: dict[str, str]) -> dict[str, str]:
        for policy_version, pin in value.items():
            if not policy_version.strip():
                raise ValueError("Baseline policy version must not be empty.")
            if not _SHA256_PIN.match(pin):
                raise ValueError(
                    f"Baseline pin for {policy_version!r} must be 'sha256:<64 lower-hex>'."
                )
        return value

    @model_validator(mode="after")
    def _consistency(self) -> PackManifest:
        if self.schema_version != PACK_SCHEMA_VERSION:
            raise ValueError(f"Unsupported pack schema_version {self.schema_version}.")
        ids = [s.id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("Scenario ids must be unique within a pack.")
        if not self.scenarios:
            raise ValueError("A pack must declare at least one scenario.")
        # The pack-level source is the pack's declared provenance; every
        # scenario must agree with it. Mixed-source packs need a new record,
        # not a silent blend (spec: corrections create new records).
        for scenario in self.scenarios:
            if scenario.source != self.source:
                raise ValueError(
                    f"Scenario {scenario.id!r} source {scenario.source!r} disagrees "
                    f"with pack source {self.source!r}."
                )
        return self

    def baseline_pin(self, policy_version: str) -> str | None:
        return self.baselines.get(policy_version)


@dataclass(frozen=True, slots=True)
class ObservedOutcome:
    """What a (future T1) runner observed for one scenario. T0 verdict rules
    consume this shape; producing it is T1's job.

    The reporting fields (PL14-T3-01/02) are optional and additive: verdict
    rules ignore them. ``explanation`` is the router's own
    ``RouteExplanation`` serialised to plain data by the runner -- the
    report layer never re-derives scores or exclusions itself. For a
    refused scenario it carries the evaluation that led to the refusal
    (eligible/excluded/unhealthy/attempted lists) with ``selected`` null
    and a ``refusal`` reason naming the typed router error.
    """

    outcome: str
    deployment: str | None = None
    capability_states: tuple[tuple[str, str], ...] = ()
    cost: CostProvenance | None = None
    explanation: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ScenarioVerdict:
    scenario_id: str
    passed: bool
    reasons: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "status": "pass" if self.passed else "fail",
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class PackVerdict:
    """PL14-T0-03: deterministic pack verdict against a pinned baseline."""

    pack_name: str
    pack_version: str
    baseline_policy_version: str
    baseline_pin: str
    scenario_verdicts: tuple[ScenarioVerdict, ...]

    @property
    def passed(self) -> bool:
        return all(v.passed for v in self.scenario_verdicts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "pack": self.pack_name,
            "pack_version": self.pack_version,
            "baseline_policy_version": self.baseline_policy_version,
            "baseline_pin": self.baseline_pin,
            "status": "pass" if self.passed else "fail",
            "scenarios": [v.as_dict() for v in self.scenario_verdicts],
        }


def evaluate_scenario(fixture: ScenarioFixture, observed: ObservedOutcome) -> ScenarioVerdict:
    """Deterministic pass/fail for one scenario (PL14-T0-03).

    Every mismatch is named in ``reasons``; an empty ``reasons`` is the only
    pass. Unknown-vs-verified capability disagreement is a failure, never an
    upgrade: expecting ``unknown`` and observing ``verified`` (or expecting
    ``verified`` and observing ``unknown``) both fail, because the pack pins
    the evidence state it claims to test.
    """
    reasons: list[str] = []
    if observed.outcome != fixture.expected_outcome:
        reasons.append(
            f"outcome: expected {fixture.expected_outcome!r}, observed {observed.outcome!r}"
        )
    if fixture.expected_outcome == OUTCOME_SELECTED and (
        observed.deployment != fixture.expected_deployment
    ):
        reasons.append(
            f"deployment: expected {fixture.expected_deployment!r}, "
            f"observed {observed.deployment!r}"
        )
    observed_caps = dict(observed.capability_states)
    for capability, expected in sorted(fixture.capability_expectations.items()):
        actual = observed_caps.get(capability, CAP_UNKNOWN)
        if actual != expected:
            reasons.append(
                f"capability {capability}: expected {expected!r}, observed {actual!r}"
            )
    if fixture.cost is not None:
        want = fixture.cost.to_provenance()
        got = observed.cost
        if got is None or got.cost_source == COST_SOURCE_UNKNOWN or got.cost_usd is None:
            reasons.append("cost: expected a calculable cost, observed unknown")
        elif got.cost_usd != want.cost_usd or got.cost_source != want.cost_source:
            reasons.append(
                f"cost: expected {want.cost_usd} via {want.cost_source!r}, "
                f"observed {got.cost_usd} via {got.cost_source!r}"
            )
        elif want.currency is not None and got.currency != want.currency:
            reasons.append(
                f"cost currency: expected {want.currency!r}, observed {got.currency!r}"
            )
    return ScenarioVerdict(fixture.id, not reasons, tuple(reasons))


def verify_baseline_pin(
    manifest: PackManifest, policy_version: str, computed_sha256_hex: str
) -> None:
    """Reject a tampered baseline (proof gate shared with PL14-T2-03's shape).

    The digest *inputs* are frozen by the T1 runner; T0 fixes the pin format
    and the equality rule so a mismatched baseline can never produce a verdict.
    """
    pin = manifest.baseline_pin(policy_version)
    if pin is None:
        raise PackError(CODE_BASELINE, f"No baseline pinned for {policy_version!r}.")
    if not re.fullmatch(r"[0-9a-f]{64}", computed_sha256_hex):
        raise PackError(CODE_BASELINE, "Computed baseline digest must be 64 lower-hex chars.")
    if pin != f"sha256:{computed_sha256_hex}":
        raise PackError(CODE_BASELINE, f"Baseline pin mismatch for {policy_version!r}.")


def pack_digest(manifest: PackManifest) -> str:
    """Stable SHA-256 over the canonical manifest shape (sorted keys)."""
    payload = manifest.model_dump(mode="json")
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def content_digest(manifest: PackManifest) -> str:
    """PL14-T2-03 content digest: identity + scenarios, pins excluded.

    Excludes ``baselines`` and ``content_sha256`` itself, so pinning the
    digest inside the manifest is not circular: editing any scenario,
    identity field, or expectation changes this digest, while (re)pinning
    baselines does not.
    """
    payload = manifest.model_dump(mode="json")
    payload.pop("baselines", None)
    payload.pop("content_sha256", None)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_content_digest(manifest: PackManifest) -> None:
    """T2-03 gate: refuse a pack whose pinned digest is absent or stale.

    ``CODE_BASELINE`` (not a new code): a content-pin mismatch is a
    baseline-integrity failure in the T0 vocabulary.
    """
    pin = manifest.content_sha256
    if pin is None:
        raise PackError(CODE_BASELINE, "Pack declares no content_sha256 pin; run refused.")
    if pin != content_digest(manifest):
        raise PackError(
            CODE_BASELINE,
            "Pack content digest mismatch (tampered or stale pin); run refused.",
        )


def verdict_for_pack(
    manifest: PackManifest,
    *,
    baseline_policy_version: str,
    observed: dict[str, ObservedOutcome],
    computed_baseline_sha256_hex: str | None = None,
) -> PackVerdict:
    """Compose per-scenario verdicts; refuses to verdict an unpinned baseline.

    ``computed_baseline_sha256_hex`` is verified against the pin when given;
    a pack with no pin for ``baseline_policy_version`` always refuses.
    """
    pin = manifest.baseline_pin(baseline_policy_version)
    if pin is None:
        raise PackError(
            CODE_BASELINE, f"No baseline pinned for {baseline_policy_version!r}."
        )
    if computed_baseline_sha256_hex is not None:
        verify_baseline_pin(manifest, baseline_policy_version, computed_baseline_sha256_hex)
    verdicts: list[ScenarioVerdict] = []
    for fixture in manifest.scenarios:
        result = observed.get(fixture.id)
        if result is None:
            verdicts.append(
                ScenarioVerdict(fixture.id, False, (f"no observed outcome for {fixture.id!r}",))
            )
        else:
            verdicts.append(evaluate_scenario(fixture, result))
    return PackVerdict(
        pack_name=manifest.name,
        pack_version=manifest.version,
        baseline_policy_version=baseline_policy_version,
        baseline_pin=pin,
        scenario_verdicts=tuple(verdicts),
    )


def _pack_error_from_validation(exc: ValidationError) -> PackError:
    errors = exc.errors()
    first: dict[str, Any] = dict(errors[0]) if errors else {}
    loc = ".".join(str(part) for part in first.get("loc", ()))
    code = _code_for_loc(loc, str(first.get("msg", "")), str(first.get("type", "")))
    msg = str(first.get("msg", "invalid pack document"))
    return PackError(code, f"{loc}: {msg}" if loc else msg)


def _code_for_loc(loc: str, msg: str, err_type: str = "") -> str:
    low_msg = msg.lower()
    # A missing required field (incl. an unstated scenario source) is a
    # schema refusal; the stricter source/provenance codes are for present-
    # but-wrong values. ``cost`` is checked before ``source`` because the
    # field is literally named ``cost_source``.
    if err_type == "missing":
        return CODE_SCHEMA
    if err_type in ("too_long", "string_too_long"):
        return CODE_LIMIT
    if "schema_version" in loc or "schema_version" in low_msg:
        return CODE_SCHEMA_VERSION
    if "cost" in loc or "calculable cost" in low_msg:
        return CODE_COST
    if "baselines" in loc or "baseline" in low_msg:
        return CODE_BASELINE
    if "provenance" in low_msg or "redaction" in low_msg:
        return CODE_PROVENANCE
    if "capabilit" in loc or "capabilit" in low_msg:
        return CODE_CAPABILITY
    if "disagrees" in low_msg:
        return CODE_SOURCE
    if err_type == "literal_error":
        return CODE_SCHEMA
    if "unique" in low_msg:
        return CODE_DUPLICATE_SCENARIO
    return CODE_SCHEMA


def load_pack_document(document: Any) -> PackManifest:
    """Validate an already-parsed document (mapping). Refuses, never repairs."""
    if not isinstance(document, dict):
        raise PackError(CODE_SCHEMA, "Pack document must be a mapping.")
    try:
        return PackManifest.model_validate(document)
    except ValidationError as exc:
        raise _pack_error_from_validation(exc) from exc


def load_pack(path: str | Path) -> PackManifest:
    """Load and validate a YAML/JSON pack file. Load-time refusal only:
    this function performs no routing, provider call, or training."""
    payload_path = Path(path)
    try:
        text = payload_path.read_text(encoding="utf-8")
        if len(text.encode("utf-8")) > MAX_PACK_BYTES:
            raise PackError(
                CODE_LIMIT,
                f"Pack file {payload_path} exceeds {MAX_PACK_BYTES} bytes (PL14-T5-01 bound).",
            )
    except OSError as exc:
        raise PackError(CODE_SCHEMA, f"Cannot read pack file {payload_path}: {exc}") from exc
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PackError(CODE_SCHEMA, f"Pack file {payload_path} is not valid YAML: {exc}") from exc
    return load_pack_document(document)
