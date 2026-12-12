"""FS-015 slice 3: catalog badges (FS-009 derivation, reused) + acceptance.

Behaviour under test: ``build_catalog_badges`` derives verified/stale/
untested/local per catalog entry from conformance records keyed by
entry id and content-addressed by the entry sha256 — the FS-009 rule
that evidence, never a claim, earns ``verified``. Also covers the
``seat registry`` text/JSON badge rendering and the proxy-sole-path
assertion (acceptance 6/10). Fact-forcing: module under test is
``sabiroute.harness.catalog`` (``build_catalog_badges``) reusing
``sabiroute.harness.badges.derive_badge``; no prior catalog-badge test
file existed (slices 1-2 tested loader/derivation/section rendering).
User instruction: accept FS-015 and continue building non-stop.
"""

from __future__ import annotations

import json
from pathlib import Path

from fs008_support import MODEL, PROJECT, make_harness

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.badges import (
    BADGE_LOCAL,
    BADGE_STALE,
    BADGE_UNTESTED,
    BADGE_VERIFIED,
)
from sabiroute.harness.catalog import (
    CatalogRegistry,
    build_catalog_badges,
    load_catalog,
)
from sabiroute.harness.loader import load_registry
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
)
from sabiroute.security.tool_firewall_proxy import (
    REASON_SERVER_UNKNOWN,
    FirewallPolicy,
    InMemoryAuditSink,
    ServerSpec,
    ToolCallProxy,
)

SERVER = """\
format: 1
id: example-fs
kind: mcp-server
name: Example filesystem server
maintainer: Example project
homepage: https://example.invalid/
server:
  transport: stdio
  policy_ref: example-fs
"""


def _catalog(tmp_path: Path, *, source_dir: Path | None = None) -> CatalogRegistry:
    src = source_dir or tmp_path
    return load_catalog([src], builtin_dir=tmp_path / "none")


def _write_record(records_dir: Path, entry_id: str, sha256: str, **over: object) -> None:
    record = {
        "format": 1,
        "manifest_id": entry_id,
        "manifest_sha256": sha256,
        "harness_version": "1.0",
        "completed": True,
        "ran_at": "2026-12-10T10:00:00Z",
        "evidence_sha256": "c" * 64,
    }
    record.update(over)
    target = records_dir / entry_id
    target.mkdir(parents=True, exist_ok=True)
    (target / f"{sha256}.json").write_text(json.dumps(record), encoding="utf-8")


def _builtin_catalog(tmp_path: Path) -> CatalogRegistry:
    builtin = tmp_path / "builtin"
    builtin.mkdir(exist_ok=True)
    (builtin / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    return load_catalog((), builtin_dir=builtin)


# --- acceptance 7: badge derivation -----------------------------------------

def test_matching_record_is_verified(tmp_path: Path) -> None:
    catalog = _builtin_catalog(tmp_path)
    entry = catalog.get("example-fs")
    assert entry is not None and entry.source == "builtin"
    records = tmp_path / "records"
    _write_record(records, "example-fs", entry.sha256)
    badges, problems = build_catalog_badges(catalog, records_dir=records)
    assert badges["example-fs"].badge == BADGE_VERIFIED
    assert not problems


def test_edited_entry_is_stale(tmp_path: Path) -> None:
    catalog = _builtin_catalog(tmp_path)
    records = tmp_path / "records"
    _write_record(records, "example-fs", "b" * 64)
    badges, _ = build_catalog_badges(catalog, records_dir=records)
    assert badges["example-fs"].badge == BADGE_STALE
    assert "changed since" in badges["example-fs"].detail


def test_no_record_is_untested_never_rounds_up(tmp_path: Path) -> None:
    catalog = _builtin_catalog(tmp_path)
    badges, _ = build_catalog_badges(catalog, records_dir=tmp_path / "missing")
    assert badges["example-fs"].badge == BADGE_UNTESTED


def test_user_path_entry_is_local(tmp_path: Path) -> None:
    (tmp_path / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    catalog = _catalog(tmp_path)
    entry = catalog.get("example-fs")
    assert entry is not None
    records = tmp_path / "records"
    _write_record(records, "example-fs", entry.sha256)
    badges, _ = build_catalog_badges(catalog, records_dir=records)
    assert badges["example-fs"].badge == BADGE_LOCAL


def test_incomplete_record_is_stale(tmp_path: Path) -> None:
    catalog = _builtin_catalog(tmp_path)
    entry = catalog.get("example-fs")
    assert entry is not None
    records = tmp_path / "records"
    _write_record(records, "example-fs", entry.sha256, completed=False)
    badges, _ = build_catalog_badges(catalog, records_dir=records)
    assert badges["example-fs"].badge == BADGE_STALE


# --- registry rendering -------------------------------------------------------

def _deps(tmp_path: Path, catalog: CatalogRegistry) -> SeatCliDependencies:
    h = make_harness(tmp_path)
    return SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=True, registry_paths=[]),
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / PROJECT,
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
        catalog=catalog,
    )


def test_registry_text_shows_badge(tmp_path: Path) -> None:
    (tmp_path / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    catalog = _catalog(tmp_path)
    lines: list[str] = []
    code = run_supervisor_verb(
        ["registry"],
        SupervisorCliDependencies(deps=_deps(tmp_path, catalog), stdout=lines.append),
    )
    assert code in (0, 3)
    assert any(
        "example-fs mcp-server user feeds=example-fs badge=local" in line
        for line in lines
    )


def test_registry_json_shows_badge(tmp_path: Path) -> None:
    (tmp_path / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    catalog = _catalog(tmp_path)
    lines: list[str] = []
    code = run_supervisor_verb(
        ["registry", "--json"],
        SupervisorCliDependencies(deps=_deps(tmp_path, catalog), stdout=lines.append),
    )
    assert code in (0, 3)
    out = "\n".join(lines)
    payload = json.loads(out[out.index("{") :])
    entry = payload["catalog"]["entries"][0]
    assert entry["badge"]["badge"] == BADGE_LOCAL
    assert entry["badge"]["id"] == "example-fs"


# --- acceptance 6/10 (amended D-49-D): proxy stays sole path; catalog never widens it ---

def test_catalogued_server_callable_uncatalogued_refused(tmp_path: Path) -> None:
    (tmp_path / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    loaded = _catalog(tmp_path)
    assert "example-fs" in loaded.entries  # catalogued, yet not an allowlist source
    # Config is the allowlist source (D-49-D amended: projection-only).
    # The catalog entry existing does not widen it; the operator
    # configures the same name explicitly.
    allow = frozenset({"example-fs"})
    sink = InMemoryAuditSink()
    proxy = ToolCallProxy(
        enabled=True,
        servers=(ServerSpec(name="example-fs", command="mcp-server"),),
        policy=FirewallPolicy(allow=allow),
        audit=sink,
        project_id="p1",
        seat_id="s1",
    )
    # Catalogued server: the call is decided (allow-list name present).
    decision, _ = proxy.call("example-fs", "example-fs")
    assert decision.allowed is True
    # Uncatalogued server: refused with the stable vocabulary, recorded.
    refused, result = proxy.call("not-catalogued", "read_file")
    assert refused.allowed is False
    assert refused.reason == REASON_SERVER_UNKNOWN
    assert result is None
    assert len(sink.rows) == 2
