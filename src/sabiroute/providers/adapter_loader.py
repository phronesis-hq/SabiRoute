"""PL-13 T1-01/T1-02 — explicit, fail-closed adapter loading + credentials.

An adapter pack is loaded only when a caller explicitly passes its
manifest *and* opts in with ``allow`` (an allowlist of manifest names).
There is no discovery scanning, no entry-point enumeration, and no
implicit import of community code anywhere in this module:

* ``load_adapter`` validates the manifest first (T0-01 schema; unknown
  fields fail), then checks the allowlist, then imports exactly the
  declared ``module:Class`` entrypoint, then requires the resulting
  object to satisfy the ``EngineClient`` protocol at runtime.
* Verification status is *not* a loading input in T1: conformance runs
  (T2/T3) produce badges; loading is gated by the operator's allowlist
  until a later tier binds the two. Untrusted-until-verified stays the
  lifecycle rule (spec section 12) — this loader records provenance on
  the returned handle so callers can see what they loaded.

Credentials (T1-02) follow the existing mechanism only:
``os.environ/NAME`` references resolved via
``providers.base._resolve_env_reference`` semantics, reimplemented here
to keep the loader import-light. The resolved secret is returned to the
caller for injection into an engine client and is never stored on the
manifest, the handle, or any log line. Failures raise
``AdapterLoadError`` (configuration-error class) or
``MissingCredentialError`` (from ``base``) — never a provider failure.

Callers: ``tests/test_pl13_adapter_loading.py``; later, the T2
conformance runner and an operator-facing composition point (not wired
into ``gateway.py`` by this tier).
"""

from __future__ import annotations

import importlib
import inspect
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .adapter_manifest import AdapterManifest, parse_adapter_manifest
from .base import MissingCredentialError
from .protocol import EngineClient

_ENV_PREFIX = "os.environ/"


class AdapterLoadError(RuntimeError):
    """An adapter could not be loaded. Configuration/plugin-error class."""


@dataclass(frozen=True, slots=True)
class LoadedAdapter:
    """Provenance record for one loaded adapter. Holds no secret."""

    manifest: AdapterManifest
    engine: EngineClient = field(compare=False, repr=False)

    @property
    def name(self) -> str:
        return self.manifest.name

    def __repr__(self) -> str:
        return f"LoadedAdapter(name={self.manifest.name!r}, version={self.manifest.version!r})"


def resolve_adapter_credential(reference: str | None) -> str | None:
    """Resolve an ``os.environ/NAME`` credential reference (T1-02).

    ``None`` passes through (keyless/local deployments); a literal value
    is *rejected* — adapter credentials must come from the environment,
    never from a manifest or config literal. The resolved secret is
    returned for injection only; it is never logged here.
    """
    if reference is None:
        return None
    if not reference.startswith(_ENV_PREFIX):
        raise AdapterLoadError(
            "adapter credential must be an os.environ/NAME reference, "
            "never a literal secret"
        )
    name = reference.removeprefix(_ENV_PREFIX).strip()
    if not name:
        raise AdapterLoadError("adapter credential reference names no variable")
    resolved = os.environ.get(name)
    if resolved is None:
        raise MissingCredentialError(f"Environment variable '{name}' is not set.")
    return resolved


def _is_engine_client(obj: object) -> bool:
    """Runtime protocol check: both operations present and callable."""
    return isinstance(obj, EngineClient) and all(
        inspect.iscoroutinefunction(getattr(obj, op, None))
        for op in ("chat_completion", "start_chat_completion_stream")
    )


def load_adapter(
    raw_manifest: Mapping[str, object],
    *,
    allow: frozenset[str] | set[str],
) -> LoadedAdapter:
    """Load one adapter pack explicitly, failing closed at every step.

    Raises ``AdapterLoadError`` for: invalid manifest, name not in
    ``allow``, unimportable entrypoint, entrypoint not a class, class
    construction failure, or a product that does not satisfy
    ``EngineClient``.
    """
    manifest = parse_adapter_manifest(dict(raw_manifest))
    if manifest.name not in allow:
        raise AdapterLoadError(
            f"adapter {manifest.name!r} is not in the operator allowlist; "
            "refusing to load untrusted community code"
        )
    module_name, _, attr = manifest.entrypoint.partition(":")
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise AdapterLoadError(
            f"adapter entrypoint module {module_name!r} is not importable"
        ) from exc
    target: Any = getattr(module, attr, None)
    if not inspect.isclass(target):
        raise AdapterLoadError(
            f"adapter entrypoint {manifest.entrypoint!r} is not a class"
        )
    try:
        engine = target()
    except Exception as exc:  # construction must fail closed, with cause
        raise AdapterLoadError(
            f"adapter {manifest.name!r} entrypoint construction failed: {exc}"
        ) from exc
    if not _is_engine_client(engine):
        raise AdapterLoadError(
            f"adapter {manifest.name!r} does not satisfy the EngineClient "
            "protocol (async chat_completion + start_chat_completion_stream)"
        )
    return LoadedAdapter(manifest=manifest, engine=engine)  # type: ignore[arg-type]


__all__ = [
    "AdapterLoadError",
    "LoadedAdapter",
    "load_adapter",
    "resolve_adapter_credential",
]
