"""R-DB-01: the phase-13 placeholders refuse imports instead of doing nothing.

These four modules were zero bytes. A zero-byte module imports cleanly and
then has no attributes, so ``from sabiroute.intelligence.classifier import
classify`` failed with a bare "cannot import name" that read like a typo
rather than an unbuilt phase -- and any scan that counted files counted them
as surface that exists.

They are still placeholders: CLAUDE.md section 12 keeps them empty until
their phase opens, and phase 13.3 training stays blocked. What changed is
that they now say so.
"""

from __future__ import annotations

import importlib

import pytest

PLACEHOLDERS = [
    ("sabiroute.intelligence.classifier", "phase 13.2"),
    ("sabiroute.intelligence.scorer", "phase 13.2"),
    ("sabiroute.intelligence.selector", "phase 13.2"),
    ("sabiroute.routing.intelligent", "phase 13.3"),
]


@pytest.mark.parametrize(("module_name", "phase"), PLACEHOLDERS)
def test_placeholder_imports_and_names_its_phase(module_name: str, phase: str) -> None:
    module = importlib.import_module(module_name)

    assert module.PHASE == phase
    assert module.PURPOSE
    assert module.__all__ == []


@pytest.mark.parametrize(("module_name", "phase"), PLACEHOLDERS)
def test_importing_a_name_raises_with_the_reason(module_name: str, phase: str) -> None:
    module = importlib.import_module(module_name)

    with pytest.raises(NotImplementedError) as excinfo:
        _ = module.classify

    message = str(excinfo.value)
    assert module_name in message
    assert phase in message
    assert "CLAUDE.md" in message


@pytest.mark.parametrize(("module_name", "_phase"), PLACEHOLDERS)
def test_dunder_probes_still_work(module_name: str, _phase: str) -> None:
    """The import machinery probes dunders; refusing those would break import."""

    module = importlib.import_module(module_name)

    assert module.__name__ == module_name
    assert hasattr(module, "__all__")
