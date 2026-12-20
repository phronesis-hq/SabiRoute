"""SCIE-09 service: codebase intelligence with recovery (spec §9 SCIE-09).

Off by default: ``CodebaseIntelligenceSettings.enabled`` false returns the
supplied files verbatim (byte-identical passthrough). Enabled, retrieved
symbols carry path + line range + score + text hash; partial symbol sets are
stored through the SCIE-05 recovery store and return a ``recovery_ref`` to
the complete original files. When a file cannot be parsed (or the language
has no adapter) ordinary file retrieval serves it instead and no exception
reaches the request path.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..compression.base import DeterministicOptimizer, TransformOutcome
from ..config import CodebaseIntelligenceSettings
from ..contracts import LossClass, OptimizationContext
from ..recovery.lossy import run_with_recovery
from ..recovery.store import RecoveryStore
from ..retrieval.spans import span_tokens
from .index import CodeIndex, MapResult
from .render import (
    RAW_FILES_OMITTED,
    render_file_hits,
    render_full_snapshot,
    render_symbols,
)


@dataclass(frozen=True)
class CodebaseOutcome:
    content: str
    metadata: dict[str, Any]
    applied: bool
    recovery_ref: str | None
    reason: str
    evidence_preview: str | None = None


class _SymbolExtractor(DeterministicOptimizer):
    """Lossy adapter used through ``run_with_recovery``: the transformed text
    is the rendered symbol evidence; the stored original is the full sources."""

    name = "codebase_intelligence"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"text/plain"})
    recovery_compatibility_version = "1.0.0"

    def __init__(self, rendered: str, selected: int) -> None:
        self._rendered = rendered
        self._selected = selected

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        return isinstance(content, str)

    def _transform(self, context: Any, text: str, *, over_budget: Any) -> TransformOutcome:
        return TransformOutcome(text=self._rendered, facts=(("selected_symbols", self._selected),))


class CodebaseIntelligenceService:
    """Symbol/dependency index + token-budgeted code retrieval."""

    def __init__(
        self,
        settings: CodebaseIntelligenceSettings | None = None,
        *,
        index: CodeIndex | None = None,
        store: RecoveryStore | None = None,
        tenant_id: str | None = None,
        request_id: str = "codebase",
        hooks: Any | None = None,
    ) -> None:
        self.settings = settings or CodebaseIntelligenceSettings()
        self.index = index or CodeIndex()
        self.store = store
        self.tenant_id = tenant_id
        self.request_id = request_id
        # Optional SCIE-12 self-host hook registry; None wires the no-op defaults.
        self.hooks: Any = hooks if hooks is not None else _default_hooks()

    def sync(self, snapshot: Sequence[Any]) -> dict[str, Any]:
        return self.index.sync(snapshot)

    def status(self, snapshot: Sequence[Any] | None = None) -> dict[str, Any]:
        report = self.index.status()
        report["enabled"] = self.settings.enabled
        report["freshness"] = self.index.freshness(snapshot)
        return report

    def repository_map(self, max_tokens: int | None = None) -> MapResult:
        budget = max_tokens or self.settings.map_max_tokens
        return self.index.repository_map(budget)

    def retrieve(
        self,
        request_context: Any,
        *,
        budget_tokens: int | None = None,
        top_k: int | None = None,
    ) -> CodebaseOutcome:
        _notify_hooks(self.hooks, "codebase", self.request_id, self.tenant_id, self.settings)
        snapshot = [
            {"path": rec.path, "text": text}
            for rec in self.index.files()
            for text in [self._file_text(rec.path)]
        ]
        full = render_full_snapshot(snapshot)
        if not self.settings.enabled:
            return CodebaseOutcome(
                content=full, metadata={}, applied=False, recovery_ref=None, reason="disabled"
            )
        budget = min(
            budget_tokens or self.settings.retrieval_max_tokens, self.settings.retrieval_max_tokens
        )
        result = self.index.search_symbols(
            request_context, budget_tokens=budget, top_k=top_k or self.settings.top_k
        )
        metadata = result.metadata()
        metadata["index"] = {
            "files": len(self.index.files()),
            "parse_errors": self.index.status()["parse_errors"],
        }
        if not result.matches:
            # No symbol matched (or the file failed to parse): ordinary file
            # retrieval over the raw text, never raising on the request path.
            file_result = self.index.search_files(request_context, budget_tokens=budget)
            if file_result.hits:
                meta = file_result.metadata()
                meta["index"] = metadata["index"]
                return self._deliver(
                    render_file_hits(file_result), meta, full, "applied_file_fallback", 0
                )
            metadata["no_match"] = True
            return CodebaseOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason="no_match",
            )
        rendered = render_symbols(result)
        # Files the parser could not handle (parse errors, unsupported suffixes)
        # are invisible to the symbol index; their raw text is searched in the
        # same request so a broken file that matches is never silently dropped.
        raw = self.index.search_files(
            request_context,
            budget_tokens=max(1, budget - result.budget_used),
            statuses=frozenset({"parse_error", "unsupported"}),
        )
        if raw.hits:
            rendered = rendered + "\n" + render_file_hits(raw)
        elif raw.not_exhaustive:
            # Matching raw lines existed but none fit the remaining budget: say
            # so in the evidence and in metadata rather than dropping them silently.
            rendered = rendered + "\n" + RAW_FILES_OMITTED
        if raw.hits or raw.not_exhaustive:
            metadata["file_fallback"] = raw.metadata()
            metadata["not_exhaustive"] = bool(result.not_exhaustive or raw.not_exhaustive)
        return self._deliver(rendered, metadata, full, "applied_extracted", len(result.matches))

    def _deliver(
        self, rendered: str, metadata: dict[str, Any], full: str, applied_reason: str, selected: int
    ) -> CodebaseOutcome:
        """Apply rendered evidence only when it is smaller than the complete
        sources and a recovery object for the originals can be stored.

        Symbol blocks and raw line hits both omit source text, so an applied
        result always carries a ``recovery_ref``; when the complete sources
        cannot be stored (no store/tenant) or the evidence is not smaller, the
        full texts are returned with the evidence kept as a preview.
        """

        rendered_tokens = span_tokens(rendered)
        full_tokens = span_tokens(full)
        metadata["rendered_tokens"] = rendered_tokens
        metadata["full_tokens"] = full_tokens
        if rendered_tokens >= full_tokens:
            metadata["not_applied_reason"] = "not_smaller_than_sources"
            return CodebaseOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason="not_smaller_than_sources",
                evidence_preview=rendered,
            )
        metadata["recovery_required"] = True
        if self.store is None or not self.tenant_id:
            metadata["not_applied_reason"] = "recovery_unavailable"
            return CodebaseOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason="recovery_unavailable",
                evidence_preview=rendered,
            )
        selector = _SymbolExtractor(rendered, selected)
        context = OptimizationContext(
            tenant_id=self.tenant_id,
            request_id=self.request_id,
            provider=None,
            model=None,
            workload="codebase_intelligence",
            query=str(metadata.get("query") or ""),
            token_budget=int(metadata.get("budget_tokens") or 0),
            cache_sensitive=True,
            content_type="text/plain",
            metadata={"sources": [r.path for r in self.index.files()]},
        )
        run = run_with_recovery(
            selector,
            context,
            full,
            store=self.store,
            tenant_id=self.tenant_id,
            ttl_seconds=self.settings.ttl_seconds,
        )
        if run.recovery_ref is None:
            recovery_reason = str(run.metadata.get("recovery_reason") or "")
            reason = (
                "not_smaller_than_sources"
                if recovery_reason == "expanded_output"
                else "recovery_unavailable"
            )
            metadata["not_applied_reason"] = reason
            return CodebaseOutcome(
                content=full,
                metadata=metadata,
                applied=False,
                recovery_ref=None,
                reason=reason,
                evidence_preview=rendered,
            )
        metadata["recovery_ref"] = run.recovery_ref
        content = run.content if isinstance(run.content, str) else rendered
        return CodebaseOutcome(
            content=content,
            metadata=metadata,
            applied=True,
            recovery_ref=run.recovery_ref,
            reason=applied_reason,
        )

    def _file_text(self, path: str) -> str:
        return self.index._texts.get(path, "")


def _default_hooks() -> Any:
    from ..control_plane import ControlPlaneHooks

    return ControlPlaneHooks()


def _notify_hooks(
    hooks: Any, service: str, request_id: str, tenant_id: str | None, settings: Any
) -> None:
    try:
        from ..control_plane.integration import notify_hooks

        platform = settings.model_dump() if hasattr(settings, "model_dump") else {}
        notify_hooks(
            hooks,
            service=service,
            request_id=request_id,
            scope_id=tenant_id,
            platform_settings=platform,
        )
    except Exception:  # noqa: BLE001 - observation never breaks the request
        pass
