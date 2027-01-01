"""ADR-002.3 guard: the plane does not depend on the engine implementation.

The engine today is LiteLLM, reached over HTTP through ``providers.litellm_client``.
The plane is everything else. If a plane module starts importing the engine client
(or the LiteLLM package itself), the plane has grown a direct dependency on the
engine and the engine is no longer replaceable behind an owned contract.

This test is deliberately structural: it reads source text rather than import
graphs, so it does not execute anything and cannot be defeated by lazy imports.

Amended by ADR-002 ``Accepted`` 2026-12-05 (O1): a short, explicit allowlist
documents existing coupling. The allowlist may only shrink without a new owner
decision; adding to it requires an ADR-002 amendment.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "sabiroute"

# Modules permitted to import the engine client or the LiteLLM package.
ALLOWED = {
    # Anywhere inside the engine adapter package itself.
    "providers",
}

# Where the plane may name engine types: the composition points that wire the
# adapter into the request path. Everything else must see only plane-owned types.
#
# "api" was the original assumption and is wrong — nothing under api/ imports the
# client. The single composition point is ``gateway.py`` (the app factory and the
# state object the api layer receives an already-built client from).
#
# Measured 2026-12-05, ADR-002.3 P1: with this set, violations are zero. That is
# the tightening baseline. Removing an entry needs a new owner decision; adding
# one needs an ADR-002 amendment. The next tightening step is to give the plane a
# protocol type in ``providers/base.py`` so ``gateway.py`` can drop this entry too.
COMPOSITION_FILES = {
    "gateway.py",
}

ENGINE_CLIENT_MODULE = "sabiroute.providers.litellm_client"
ENGINE_PACKAGE = "litellm"


def _plane_modules() -> list[Path]:
    modules = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC)
        if rel.parts and rel.parts[0] in ALLOWED:
            continue
        modules.append(path)
    return modules


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level and module:
                # Relative import: resolve against the file's package.
                package = path.relative_to(SRC).parent.parts
                base = ".".join(("sabiroute", *package)) if package else "sabiroute"
                module = ".".join(filter(None, [base, module]))
            names.add(module)
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def _is_engine(name: str) -> bool:
    return (
        name == ENGINE_PACKAGE
        or name.startswith(ENGINE_PACKAGE + ".")
        or name == ENGINE_CLIENT_MODULE
        or name.startswith(ENGINE_CLIENT_MODULE + ".")
    )


def test_plane_does_not_import_the_engine_outside_composition_roots() -> None:
    violations: list[str] = []
    for path in _plane_modules():
        rel = path.relative_to(SRC)
        if rel.parts and "/".join(rel.parts) in COMPOSITION_FILES:
            continue
        for name in sorted(_imports(path)):
            if _is_engine(name):
                violations.append(f"{rel}: imports {name}")
    assert not violations, (
        "Plane modules imported the engine directly:\n  "
        + "\n  ".join(violations)
        + "\nADR-002.3: route engine access through the owned contract."
    )


def _documented_empties() -> set[str]:
    """Placeholders CLAUDE.md section 12 names as deliberately empty.

    ``__init__.py`` files and the two documented utility stubs are included
    because they are empty by design, not by accident. Any other zero-byte
    plane module is a finding, not a placeholder.
    """
    return {
        "__init__.py",
        "security/permissions.py",
        "intelligence/classifier.py",
        "intelligence/scorer.py",
        "intelligence/selector.py",
        "routing/intelligent.py",
        "utils/logging.py",
        "utils/time.py",
    }


def test_engine_adapter_package_is_the_only_provider_of_engine_types() -> None:
    providers = SRC / "providers"
    assert (providers / "litellm_client.py").is_file(), (
        "The engine adapter moved. Update ADR-002.3's contract location before "
        "changing this test."
    )


def test_litellm_proxy_extra_is_not_installed_as_a_sabi_route_dependency() -> None:
    root = Path(__file__).resolve().parents[1]
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    lock = (root / "uv.lock").read_text(encoding="utf-8")

    assert '"litellm>=1.110.2"' in pyproject
    assert 'litellm[proxy,extra_proxy]' not in pyproject
    assert 'litellm[proxy,extra-proxy]' not in pyproject
    assert 'extra = ["extra-proxy", "proxy"]' not in lock
    assert 'name = "orjson"' not in lock
    assert importlib.util.find_spec("orjson") is None


def test_no_plane_module_is_empty_by_accident() -> None:
    """Empty files must be the documented placeholders from CLAUDE.md section 12."""
    unexpected = [
        str(path.relative_to(SRC)).replace("\\", "/")
        for path in _plane_modules()
        if path.stat().st_size == 0
        and str(path.relative_to(SRC)).replace("\\", "/") not in _documented_empties()
    ]
    assert not unexpected, f"Empty, undocumented modules: {unexpected}"
