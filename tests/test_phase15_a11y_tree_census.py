"""Wire the accessibility-tree census into the test suite.

`scripts/phase15_a11y_tree_verify.mjs` is the only census of every focusable
control on the console — names, roles and states as a screen reader reads them.
Nothing in `tests/` invoked it, so a green suite said nothing about it
(a11y-test-attack-2026-12-04 §2).

This test serves the real application on an ephemeral port, drives a real
Chromium against it, and requires the census to exit 0. The census enumerates
focusables from the accessibility tree with computed boxes — not from a class
selector list — and asserts its own expected record count, so a check that
silently disappears turns this red instead of leaving it green.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "phase15_a11y_tree_verify.mjs"

ADMIN_KEY = "phase15-census-not-a-real-credential"
DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _require(name: str, path: str) -> str:
    """Resolve a dependency, failing rather than skipping.

    A skipped accessibility test is indistinguishable from one that never ran,
    which is how the browser runs went unnoticed in CI. Skipping is opt-in via
    SABIROUTE_ALLOW_NO_CHROME so a deliberate local run is still possible.
    """
    if path:
        return path
    if os.environ.get("SABIROUTE_ALLOW_NO_CHROME") == "1":
        pytest.skip(f"no {name}; skipping deliberately")
    pytest.fail(
        f"no {name} found ({path!r}). Set PHASE15_CHROME to a Chrome/Chromium "
        "binary, or set SABIROUTE_ALLOW_NO_CHROME=1 to skip this deliberately."
    )


def test_accessibility_tree_census() -> None:
    node = shutil.which("node")
    if node is None:
        _require("node", "")
    if not SCRIPT.exists():
        pytest.fail(f"census script missing: {SCRIPT}")

    chrome = os.environ.get("PHASE15_CHROME", "")
    if not chrome and Path(DEFAULT_CHROME).exists():
        chrome = DEFAULT_CHROME
        os.environ["PHASE15_CHROME"] = chrome
    _require("chrome", chrome)

    # imported late so a missing dependency fails this test, not collection
    import uvicorn
    from conftest import with_deferred_features

    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    port = _free_port()
    previous_key = os.environ.get("SABIROUTE_ADMIN_KEY")
    os.environ["SABIROUTE_ADMIN_KEY"] = ADMIN_KEY

    # TBR-19 WP-04 (A18). The census test starts the app without the
    # phase15_browser_verify harness, so the trace ring would be empty and the
    # drawer check would have no row to open. Record the same three FIXTURE
    # rows the harness seeds (seed_traces() only calls REQUEST_LOG.record in
    # this process; no write route and no state change).
    import importlib.util

    _spec = importlib.util.spec_from_file_location(
        "phase15_browser_verify", ROOT / "scripts" / "phase15_browser_verify.py"
    )
    assert _spec is not None and _spec.loader is not None
    _harness = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_harness)
    _harness.seed_traces()

    from dataclasses import replace

    state = build_gateway_state()
    app = create_app(
        state=replace(
            state,
            config=with_deferred_features(
                state.config, admin_extensions=True, mcp=True
            ),
        )
    )
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        deadline = time.time() + 30
        while time.time() < deadline and not server.started:
            time.sleep(0.1)
        if not server.started:
            pytest.fail("the application did not start within 30s")

        # TBR-19 WP-07 (A22). The census app has no key store (DATABASE_URL is
        # unset), so the Keys view would have no active row to expand. Give it
        # the harness's in-memory store and seed the same one FIXTURE key the
        # browser harness seeds (seed_keys writes FIXTURE data only).
        from conftest import InMemoryApiKeyStore

        app.state.gateway.key_store = InMemoryApiKeyStore()
        _harness.seed_keys(app.state.gateway)

        proc = subprocess.run(
            [node, str(SCRIPT), "--url", f"http://127.0.0.1:{port}/admin/dashboard/"],
            capture_output=True,
            text=True,
            timeout=600,
            env={**os.environ, "PHASE15_ADMIN_KEY": ADMIN_KEY, "PHASE15_CHROME": chrome},
        )

        if proc.returncode == 2 and "SKIP" in proc.stdout:
            _require("chrome", "")
        if proc.returncode != 0:
            failures = [ln for ln in proc.stdout.splitlines() if ln.startswith("FAIL")]
            pytest.fail(
                "accessibility-tree census failed\n"
                + "\n".join(failures)
                + f"\n--- stdout ---\n{proc.stdout[-3000:]}"
            )
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if previous_key is None:
            os.environ.pop("SABIROUTE_ADMIN_KEY", None)
        else:
            os.environ["SABIROUTE_ADMIN_KEY"] = previous_key
