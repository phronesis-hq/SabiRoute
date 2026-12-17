"""Placeholder for phase 13.3: intelligent routing (training is blocked).

R-DB-01. This module was zero bytes. A zero-byte module imports cleanly and
then does nothing, so `from sabiroute.routing.intelligent import classify` failed with
a bare "cannot import name" that read like a typo rather than an unbuilt
phase, and any scan that counted files counted this one as surface that
exists. It is still a placeholder -- CLAUDE.md section 12 keeps it empty
until its phase opens -- but it now says so: importing a name from it raises
NotImplementedError naming the phase, instead of silently succeeding with
nothing.
"""

from __future__ import annotations

from typing import NoReturn

#: The phase that will fill this module.
PHASE = "phase 13.3"

#: What the phase will put here.
PURPOSE = "intelligent routing (training is blocked)"


def __getattr__(name: str) -> NoReturn:
    """Refuse every public attribute with the reason, not a bare ImportError."""

    if name.startswith("__") and name.endswith("__"):
        # The import machinery probes dunders (``__path__``, ``__all__``);
        # answering those with NotImplementedError would break the import.
        raise AttributeError(name)
    raise NotImplementedError(
        f"sabiroute.routing.intelligent.{name} is not implemented: {PURPOSE} "
        f"({PHASE}). This module is a deliberate placeholder; see "
        f"CLAUDE.md section 12."
    )


__all__: list[str] = []
