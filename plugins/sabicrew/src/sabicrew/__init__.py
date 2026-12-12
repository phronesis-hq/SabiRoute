"""SabiCrew standalone distribution (SC-T7-01).

This package is the physically extracted harness plane. It contains no
gateway imports: every host capability (config, key issuance, evidence)
arrives through the injected :mod:`sabicrew.host_shim` protocols, which
the gateway adapter (``sabiroute.seat_host``) implements. Installed into
a fresh venv it provides the ``sabicrew`` console script and registers
itself under ``sabiroute.harness_plugins``.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0"
