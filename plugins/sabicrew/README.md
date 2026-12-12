# SabiCrew (standalone distribution)

Physically extracted harness plane (SC-T7-01). Installs into a fresh venv:

```bash
pip install ./plugins/sabicrew
sabicrew --version
```

Host contact is exactly two seams, both severed here:

1. **Dispatch** — ``sabicrew_main`` (console script) and the
   ``sabiroute.harness_plugins`` entry point. No host config is loaded
   at import time.
2. **Host shim** — ``sabicrew.host_shim`` protocols (key issuance,
   evidence, plane settings). The gateway adapter
   (``sabiroute.seat_host``) implements them and calls
   ``configure()``; until then host-dependent verbs refuse closed with
   ``host_not_configured``.

The full seat implementation ships in ``sabiroute.harness`` in the
gateway repo today; this distribution is its installable shell. The
folder catalogue (Tier 2) lists this folder as ``registered`` once
installed.
