"""PL-13 T4/T5 — ecosystem tiers: curation, verification import, sandbox, cooldown.

* **T4-01 reference community adapter** — :class:`ReferenceCommunityAdapter`
  is a third-party-*style* fixture engine written against only the public
  ``EngineClient`` surface (``providers/protocol.py``). It lives in-tree as
  the conformance exemplar a community pack must match; it is never
  auto-discovered (loading stays explicit via T1 ``load_adapter``).
* **T4-02 curated cloud set** — :class:`CuratedAdapterSet` pins a set of
  pack manifests that differ *only* in verification/hosting provenance
  (``hosting``). Load/conformance code paths are shared with every other
  adapter; curation grants no bypass parameter anywhere in this module.
* **T4-03 verification report import** — :func:`import_verification_report`
  renders a provider-verification report into capability *evidence
  candidates* but can never upgrade a claim: a report line only evidences
  the capabilities it names, and claims remain unknown until the adapter's
  own manifest records evidence (T2-01 stays the gate). The protected
  ``reports/provider_verification.json`` is never read by this module;
  callers pass parsed data in.
* **T5-01 sandbox decision** — :func:`decide_adapter_isolation` reuses the
  ADR-005 isolation lattice (``harness.isolation``) for adapter execution:
  the declared level is chosen by threat posture, and loading/conformance
  refuse when the declaration exceeds the host evidence — never a silent
  downgrade.
* **T5-02 timeout/cooldown integration** — :func:`record_adapter_failure`
  maps an ``EngineError`` through the frozen error classes (T2 runner) and
  records it on the existing ``HealthRegistry`` with the classified reason
  word, so repeated adapter timeouts trip the gateway's own cooldown
  exactly like native provider failures.

Nothing here imports community code, touches the network, or reads
credentials. Callers: ``tests/test_pl13_adapter_ecosystem.py``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..harness.isolation import IsolationLevel
from ..routing.health import HealthRegistry
from ..routing.router import RouteDecision
from .adapter_loader import LoadedAdapter
from .adapter_manifest import AdapterManifest
from .conformance_runner import ConformanceReport, error_class_for, run_conformance
from .protocol import EngineClient, EngineError

# --------------------------------------------------------------------------
# T4-01: reference community adapter (third-party-style fixture engine)
# --------------------------------------------------------------------------


class _RecordedStream:
    """Stream surface mirroring the recorded-fixture shape in T1 tests."""

    def __init__(self, frames: tuple[bytes, ...]) -> None:
        self._frames = frames
        self.closed = False

    async def events(self) -> AsyncIterator[bytes]:
        for frame in self._frames:
            yield frame

    async def aclose(self) -> None:
        self.closed = True


class ReferenceCommunityAdapter:
    """Exemplar community adapter: public-protocol-only, recorded fixtures.

    A community pack passes T4-01 by being interchangeable with this class
    under ``load_adapter`` + ``run_conformance``. It records every call so
    tests can assert the engine boundary was the only path taken.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def chat_completion(
        self,
        decision: RouteDecision,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra_headers: Mapping[str, str] | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "deployment": decision.deployment,
                "messages": [dict(m) for m in messages],
            }
        )
        return {
            "choices": [{"message": {"content": "reference-ok"}}],
            "usage": {"total_tokens": 3},
        }

    async def start_chat_completion_stream(
        self,
        decision: RouteDecision,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra_headers: Mapping[str, str] | None = None,
        **extra: Any,
    ) -> _RecordedStream:
        self.calls.append(
            {
                "deployment": decision.deployment,
                "messages": [dict(m) for m in messages],
                "stream": True,
            }
        )
        return _RecordedStream((b'data: {"delta":1}\n\n', b"data: [DONE]\n\n"))


#: The reference adapter satisfies the engine protocol by construction.
_REFERENCE_ADAPTER_PROTOCOL_CHECK: EngineClient = ReferenceCommunityAdapter()  # type: ignore[assignment]

# --------------------------------------------------------------------------
# T4-02: curated cloud set (verification/hosting differ, never bypass)
# --------------------------------------------------------------------------


class HostingKind(StrEnum):
    """Where a curated pack is verified/hosted. Provenance only."""

    FIRST_PARTY = "first_party"
    CLOUD_HOSTED = "cloud_hosted"
    COMMUNITY_PINNED = "community_pinned"


@dataclass(frozen=True, slots=True)
class CuratedAdapter:
    """One curated pack: manifest + provenance. No execution privileges."""

    manifest: AdapterManifest
    hosting: HostingKind

    @property
    def name(self) -> str:
        return self.manifest.name


@dataclass(frozen=True, slots=True)
class CuratedAdapterSet:
    """A pinned curated set. Membership is data, not authority."""

    entries: tuple[CuratedAdapter, ...]

    def __post_init__(self) -> None:
        names = [e.name for e in self.entries]
        if len(set(names)) != len(names):
            raise ValueError("curated set contains duplicate adapter names")

    def get(self, name: str) -> CuratedAdapter | None:
        for entry in self.entries:
            if entry.name == name:
                return entry
        return None

    def names(self) -> tuple[str, ...]:
        return tuple(e.name for e in self.entries)


def curated_differences_only_provenance(
    a: CuratedAdapter, b: CuratedAdapter
) -> bool:
    """T4-02 proof shape: two curated entries differ at most in hosting.

    Manifests are compared field-by-field excluding nothing — curation may
    not launder a different manifest under the same name. This helper is
    the testable statement of "differs only in verification/hosting".
    """
    if a.manifest.name != b.manifest.name:
        return False
    other = b.manifest.model_dump(mode="json")
    other.pop("name", None)
    mine = a.manifest.model_dump(mode="json")
    mine.pop("name", None)
    return mine == other


# --------------------------------------------------------------------------
# T4-03: provider verification report import (cannot upgrade evidence)
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VerificationImport:
    """Result of importing a verification report for one adapter.

    ``evidenced_capabilities`` are capabilities the report *names* for this
    adapter. They are candidates for evidence only: the manifest's own
    ``evidence`` tuple remains the T2-01 gate, so an import can never turn
    an ``unknown`` claim into a verified one by itself.
    """

    adapter_name: str
    evidenced_capabilities: tuple[str, ...]
    report_refs: tuple[str, ...]

    def upgrades_claim(self, manifest: AdapterManifest, capability: str) -> bool:
        """A claim is upgraded only by manifest evidence, never by import."""
        if capability not in {c.value for c in manifest.capability_claims}:
            return False
        # An import names candidates only; upgrade requires manifest
        # evidence adjudicated by T2-01, so this is always False here.
        return False


def import_verification_report(
    report: Mapping[str, Any], adapter_name: str
) -> VerificationImport:
    """Render report rows for ``adapter_name`` into evidence candidates.

    Expected report shape (already-parsed data passed in by the caller;
    this module reads no files): ``{"providers": {name: {"capabilities":
    [...], "refs": [...]}}}`` or a ``{name: {...}}`` mapping directly.
    Unknown adapters yield an empty import, never an exception and never
    an upgrade.
    """
    providers: Any = report.get("providers", report)
    if not isinstance(providers, Mapping):
        return VerificationImport(adapter_name, (), ())
    row = providers.get(adapter_name)
    if not isinstance(row, Mapping):
        return VerificationImport(adapter_name, (), ())
    caps_raw = row.get("capabilities", ())
    caps = (
        tuple(str(c) for c in caps_raw) if isinstance(caps_raw, (list, tuple)) else ()
    )
    refs_raw = row.get("refs", ())
    refs = tuple(str(r) for r in refs_raw) if isinstance(refs_raw, (list, tuple)) else ()
    return VerificationImport(
        adapter_name=adapter_name,
        evidenced_capabilities=caps,
        report_refs=refs,
    )


# --------------------------------------------------------------------------
# T5-01: sandbox decision (ADR-005 lattice, fail-closed)
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdapterIsolationDecision:
    declared: IsolationLevel
    detected: IsolationLevel
    allowed: bool
    reason: str | None = None


def decide_adapter_isolation(
    declared: IsolationLevel,
    *,
    detected: IsolationLevel,
    evidence: tuple[str, ...] = (),
) -> AdapterIsolationDecision:
    """T5-01: refuse when the declared level exceeds host evidence.

    Threat posture chooses ``declared``; the host's evidenced level caps
    it. Exceeding evidence is a refusal, never a downgrade — the same
    declare-and-refuse rule seats use (ADR-005), applied to adapter runs.
    """
    from ..harness.isolation import ISOLATION_LEVELS

    strength = {name: rank for rank, name in enumerate(ISOLATION_LEVELS)}
    if declared not in strength:
        allowed = False
        reason = f"unknown isolation level {declared!r}"
    elif detected not in strength:
        allowed = False
        reason = f"unknown detected isolation level {detected!r}"
    elif strength[declared] <= strength[detected]:
        allowed = True
        reason = None
    else:
        allowed = False
        reason = (
            f"declared isolation {declared!r} exceeds detected {detected!r}"
            + (f"; evidence: {'; '.join(evidence)}" if evidence else "")
        )
    return AdapterIsolationDecision(
        declared=declared, detected=detected, allowed=allowed, reason=reason
    )


def require_adapter_isolation(
    loaded: LoadedAdapter, decision: AdapterIsolationDecision
) -> None:
    """Raise when the isolation decision refuses this adapter's execution."""
    if not decision.allowed:
        raise AdapterIsolationRefused(
            f"adapter {loaded.manifest.name!r}: {decision.reason}"
        )


class AdapterIsolationRefused(RuntimeError):
    """Adapter execution refused by the T5-01 isolation decision."""


async def run_conformance_isolated(
    loaded: LoadedAdapter,
    decision: AdapterIsolationDecision,
    *,
    health: HealthRegistry | None = None,
    record_error: EngineError | None = None,
) -> ConformanceReport:
    """T5-01: gate conformance execution on the isolation decision.

    Refusal happens *before* the adapter is touched, so a declaration
    above host evidence can never execute and can never be downgraded
    to a weaker level to make the run proceed.
    """
    require_adapter_isolation(loaded, decision)
    return await run_conformance(loaded, health=health, record_error=record_error)


# --------------------------------------------------------------------------
# T5-02: timeout/cooldown integration via the existing HealthRegistry
# --------------------------------------------------------------------------


def record_adapter_failure(
    health: HealthRegistry, deployment: str, exc: EngineError
) -> str:
    """Record one adapter failure on the gateway health registry.

    The failure class word comes from the frozen T0/T2 error mapping, so a
    timeout records ``timeout`` and trips the registry's own cooldown
    after ``failure_threshold`` consecutive failures — no adapter-local
    health state exists. Returns the class word recorded.
    """
    failure_class = error_class_for(exc).value
    health.mark_failure(deployment, failure_class=failure_class)
    return failure_class


def record_adapter_success(health: HealthRegistry, deployment: str) -> None:
    """Record one adapter success (clears cooldown/failure budget)."""
    health.mark_success(deployment)


__all__ = [
    "AdapterIsolationDecision",
    "AdapterIsolationRefused",
    "CuratedAdapter",
    "CuratedAdapterSet",
    "HostingKind",
    "ReferenceCommunityAdapter",
    "VerificationImport",
    "curated_differences_only_provenance",
    "decide_adapter_isolation",
    "import_verification_report",
    "record_adapter_failure",
    "record_adapter_success",
    "require_adapter_isolation",
    "run_conformance_isolated",
]
