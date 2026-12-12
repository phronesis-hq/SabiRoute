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

## Registry submission checklist (SC-T7-03)

Marketplace/registry listing metadata, ready to submit without code changes:

- **Name / version:** `sabicrew` `0.1.0` (`plugin.json`, `pyproject.toml`)
- **Description:** SabiCrew standalone distribution: seat harness connector (SC-T7-01)
- **Entry points:** `sabicrew` console script; `sabiroute.harness_plugins` → `sabicrew.plugin:sabicrew_plugin` (API v1)
- **Host contract:** two severed seams — dispatch + `sabicrew.host_shim` protocols; gateway adapter `sabiroute.seat_host`
- **Index:** `plugins/index.json` (generated, drift-checked — `sabiroute plugins index --check`)
- **Install:** `pip install ./plugins/sabicrew` (fresh-venv verified, zero host imports)
- **Publish:** `.github/workflows/plugin-publish.yml` (dry-run default; staged, immutable, hashed plans)
