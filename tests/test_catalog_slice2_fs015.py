"""FS-015 slice 2: proxy derivation + ``seat registry`` catalog section.

Behaviour under test: the bounded catalog loads and renders in
``seat registry``; the catalog is a projection only (FS-015 D-49-D
and the catalog section of the existing ``seat registry`` verb (honest
empty state, flag-off refusal before any catalog load, stable JSON keys,
no secrets). Module under test: ``sabiroute.harness.catalog`` plus the
``_registry`` handler in ``seat_supervisor_cli``. No prior catalog
section test existed (slice 1 covered the loader only).
User instruction: accept FS-015 and continue building non-stop.
"""

from __future__ import annotations

import json
from pathlib import Path

from fs008_support import MODEL, PROJECT, make_harness

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.catalog import (
    CatalogRegistry,
    load_catalog,
    render_catalog_section,
)
from sabiroute.harness.loader import load_registry
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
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

SKILL = """\
format: 1
id: example-skill
kind: skill
name: Example skill
maintainer: Example project
skill:
  path_ref: skills/example
  format: markdown
"""


def _deps(tmp_path: Path, *, enabled: bool = True, catalog=None) -> SeatCliDependencies:
    h = make_harness(tmp_path, enabled=enabled)
    return SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=enabled, registry_paths=[]),
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / PROJECT,
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
        catalog=catalog,
    )


def _registry(tmp_path: Path, deps: SeatCliDependencies, *extra: str) -> tuple[int, str]:
    lines: list[str] = []
    code = run_supervisor_verb(
        ["registry", *extra],
        SupervisorCliDependencies(deps=deps, stdout=lines.append),
    )
    return code, "\n".join(lines)



def test_registry_lists_catalog_entries_and_sources(tmp_path: Path) -> None:
    (tmp_path / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    (tmp_path / "b.catalog.yaml").write_text(SKILL, encoding="utf-8")
    catalog = load_catalog([tmp_path], builtin_dir=tmp_path / "none")
    code, out = _registry(tmp_path, _deps(tmp_path, catalog=catalog))
    assert code in (0, 3)  # degraded registry reads still succeed (exit 3)
    assert "CATALOG" in out
    assert "example-fs mcp-server user feeds=example-fs" in out
    assert "example-skill skill user feeds=—" in out


def test_registry_empty_catalog_honest_state(tmp_path: Path) -> None:
    code, out = _registry(tmp_path, _deps(tmp_path))
    assert code in (0, 3)
    assert "no catalog entries" in out
    assert "all tools allowed" not in out


def test_registry_flag_off_refuses_before_catalog(tmp_path: Path) -> None:
    catalog = CatalogRegistry()
    code, out = _registry(tmp_path, _deps(tmp_path, enabled=False, catalog=catalog))
    assert code == 2
    assert "harness_plane_disabled" in out
    assert "CATALOG" not in out


def test_registry_json_stable_keys_no_secrets(tmp_path: Path) -> None:
    (tmp_path / "a.catalog.yaml").write_text(SERVER, encoding="utf-8")
    catalog = load_catalog([tmp_path], builtin_dir=tmp_path / "none")
    code, out = _registry(tmp_path, _deps(tmp_path, catalog=catalog), "--json")
    assert code in (0, 3)
    payload = json.loads(out[out.index("{") :])
    # _emit dumps with sort_keys=True, so JSON key order is alphabetical
    # regardless of construction order; key SET is the stable contract.
    assert set(payload) == {"badges", "catalog", "problems"}
    entry = payload["catalog"]["entries"][0]
    # Slice 3 adds the derived FS-009 "badge" key per entry (FS-015 §3).
    assert set(entry) == {
        "id", "kind", "name", "maintainer", "homepage",
        "server", "skill", "sha256", "source", "badge",
    }
    assert entry["badge"]["badge"] == "local"  # user-path entry
    assert "env" not in out and "command" not in json.dumps(entry)


def test_render_section_names_quarantined(tmp_path: Path) -> None:
    (tmp_path / "bad.catalog.yaml").write_text(
        SKILL.replace("kind: skill", "kind: bogus"), encoding="utf-8"
    )
    catalog = load_catalog([tmp_path], builtin_dir=tmp_path / "none")
    lines = render_catalog_section(catalog)
    assert any("quarantined" in line and "kind must be" in line for line in lines)
