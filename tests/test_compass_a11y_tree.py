"""C-WP-01/C-WP-02 customer webapp — live accessibility-tree test.

Serves web/compass/ at /portal/ with a test-local FastAPI StaticFiles preview
and runs the customer a11y harness against real Chrome. The test-local app
mounts the accepted S1 tenant routers (which read ``state.tenancy_store`` from
its closure; see ``sabiroute/api/tenant_admin.py``) when the optional
``cloud_account.enabled`` fixture is requested — nothing in ``src/`` is
changed and the repository default stays off.
"""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "compass_a11y_tree_verify.mjs"
COMPASS = ROOT / "web" / "compass"
DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
LOGIN_EMAIL = "owner@example.com"
LOGIN_PASSWORD = "correct horse battery"
INVITATION_EMAIL = "invitee@example.com"
INVITATION_TOKEN = "compass-a11y-invitation-token-7f3a9c2e"

def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _require(name: str, path: str) -> str:
    if path:
        return path
    if os.environ.get("SABIROUTE_ALLOW_NO_CHROME") == "1":
        pytest.skip(f"no {name}; skipping deliberately")
    pytest.fail(f"no {name} found ({path!r})")


def _seed_enabled_app():
    """Build a real app with cloud_account.enabled=True and the Compass mount."""
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    from sabiroute.config.models import CloudAccountSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app
    from sabiroute.security.store import ensure_schema
    from sabiroute.security.tenancy_store import SqlTenancyStore
    from sabiroute.security.tenant_auth import hash_password, token_digest

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    ensure_schema(engine, groups="full")
    store = SqlTenancyStore(engine)
    state = build_gateway_state(
        config=with_deferred_features(
            make_config().model_copy(
                update={"cloud_account": CloudAccountSettings(enabled=True)}
            ),
            admin_extensions=True,
            tenant=True,
        ),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    state.tenancy_store = store  # type: ignore[attr-defined]
    app = create_app(state=state)
    now = _dt.datetime(2026, 12, 22, 12, 0, tzinfo=_dt.UTC)
    org, _default_ws = store.create_organisation("Acme", "acme", now=now)
    member = store.create_member(org.id, LOGIN_EMAIL, now=now)
    store.set_member_password(org.id, member.id, hash_password(LOGIN_PASSWORD))
    store.update_member_status(org.id, member.id, "active")
    store.grant_role(org.id, member.id, "org_owner", now=now)
    store.create_workspace(org.id, "Second", "second", now=now)
    invitation = store.create_invitation(org.id, INVITATION_EMAIL, org_role="org_viewer", now=now)
    assert store.issue_invitation_token(org.id, invitation.id, token_digest(INVITATION_TOKEN))
    return app


def _run_harness(port: int, chrome: str, *, login: bool) -> subprocess.CompletedProcess[str]:
    node = shutil.which("node")
    if node is None:
        _require("node", "")
    if not SCRIPT.exists():
        pytest.fail(f"a11y script missing: {SCRIPT}")
    cmd = [node, str(SCRIPT), "--url", f"http://127.0.0.1:{port}/portal/"]
    out_path = os.environ.get("COMPASS_A11Y_OUT")
    shots_dir = os.environ.get("COMPASS_A11Y_SHOTS_DIR")
    if out_path:
        cmd += ["--out", out_path]
    if shots_dir:
        cmd += ["--shots-dir", shots_dir]
    env = {**os.environ, "COMPASS_CHROME": chrome}
    if login:
        env.update(
            COMPASS_A11Y_LOGIN_EMAIL=LOGIN_EMAIL,
            COMPASS_A11Y_LOGIN_PASSWORD=LOGIN_PASSWORD,
            COMPASS_A11Y_INVITATION_TOKEN=INVITATION_TOKEN,
        )
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=600, env=env)


def test_compass_accessibility_tree_census() -> None:
    chrome = os.environ.get("COMPASS_CHROME") or os.environ.get("PHASE15_CHROME") or ""
    if not chrome and Path(DEFAULT_CHROME).exists():
        chrome = DEFAULT_CHROME
    _require("chrome", chrome)

    import uvicorn

    app = _seed_enabled_app()
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 30
        while time.time() < deadline and not server.started:
            time.sleep(0.1)
        if not server.started:
            pytest.fail("preview server did not start within 30s")

        proc = _run_harness(port, chrome, login=True)
        if proc.returncode == 2 and "SKIP" in proc.stdout:
            _require("chrome", "")
        if proc.returncode != 0:
            failures = [ln for ln in proc.stdout.splitlines() if ln.startswith("FAIL")]
            pytest.fail(
                "customer accessibility-tree census failed\n"
                + "\n".join(failures)
                + f"\n--- stdout ---\n{proc.stdout[-4000:]}\n--- stderr ---\n{proc.stderr[-2000:]}"
            )
        assert "28/28 checks passed" in proc.stdout, proc.stdout
        out_path = os.environ.get("COMPASS_A11Y_OUT")
        if out_path:
            import json

            summary = json.loads(Path(out_path).read_text(encoding="utf-8"))
            assert summary["expectedChecks"] == 28
            assert summary["passed"] == 28
            assert summary["failed"] == 0
    finally:
        server.should_exit = True
        thread.join(timeout=10)
