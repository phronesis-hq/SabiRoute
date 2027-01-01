"""C-WP-02 customer portal mount and cloud_account.enabled gate."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sabiroute.api.portal import (
    PORTAL_MOUNT_NAME,
    PORTAL_MOUNT_PATH,
    mount_portal,
    portal_dir,
)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def test_portal_dir_and_mount_helper(tmp_path: Path) -> None:
    assert portal_dir(None) is None
    assert portal_dir(tmp_path) is None
    compass = tmp_path / "compass"
    compass.mkdir()
    assert portal_dir(tmp_path) == compass
    (compass / "index.html").write_text("<!doctype html><title>portal</title>", encoding="utf-8")
    app = FastAPI()
    assert mount_portal(app, tmp_path) is True
    mounted = [r for r in app.routes if getattr(r, "name", None) == PORTAL_MOUNT_NAME]
    assert len(mounted) == 1
    assert getattr(mounted[0], "path", None) == PORTAL_MOUNT_PATH
    client = TestClient(app)
    r = client.get("/portal/")
    assert r.status_code == 200
    assert "portal" in r.text
    app2 = FastAPI()
    assert mount_portal(app2, tmp_path / "missing") is False


def _portal_mounted(app: FastAPI) -> bool:
    return any(getattr(r, "name", None) == PORTAL_MOUNT_NAME for r in app.routes)


def _app(enabled: bool) -> FastAPI:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    from sabiroute.config.models import CloudAccountSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app
    from sabiroute.security.store import ensure_schema
    from sabiroute.security.tenancy_store import SqlTenancyStore

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    ensure_schema(engine, groups="full")
    state = build_gateway_state(
        config=with_deferred_features(
            make_config().model_copy(
                update={"cloud_account": CloudAccountSettings(enabled=enabled)}
            ),
            admin_extensions=True,
            tenant=enabled,
        ),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    state.tenancy_store = SqlTenancyStore(engine)  # type: ignore[attr-defined]
    return create_app(state=state)


def test_real_app_flag_off_serves_shell_without_tenant_routes() -> None:
    app = _app(False)
    assert _portal_mounted(app)
    client = TestClient(app, base_url="https://testserver")
    r = client.get("/portal/")
    assert r.status_code == 200
    assert "Customer console" in r.text
    assert "/admin/auth/me" not in r.text
    for path in ("/admin/auth/me", "/admin/auth/login", "/admin/org/org", "/admin/org/workspaces"):
        assert client.get(path).status_code in (404, 405), path
    assert client.post("/admin/auth/login", json={}).status_code in (404, 405)
    paths = {getattr(x, "path", "") for x in app.routes}
    assert "/admin/dashboard" in paths
    assert "/app" in paths


def test_real_app_flag_on_registers_tenant_routes_and_portal() -> None:
    from sabiroute.api.tenant_admin import tenant_auth_router, tenant_org_router

    app = _app(True)
    assert _portal_mounted(app)
    client = TestClient(app, base_url="https://testserver")
    r = client.get("/portal/")
    assert r.status_code == 200
    assert "Customer console" in r.text
    tenant_paths = (
        {getattr(r, "path", None) for r in app.routes}
        | {getattr(r, "path", None) for r in tenant_auth_router.routes}
        | {getattr(r, "path", None) for r in tenant_org_router.routes}
    )
    assert "/admin/auth/me" in tenant_paths
    assert "/admin/auth/login" in tenant_paths
    assert "/admin/org/workspaces" in tenant_paths
    assert client.get("/admin/auth/me").status_code == 401


def test_portal_assets_have_no_secret_or_token_in_url() -> None:
    index = (WEB / "compass" / "index.html").read_text(encoding="utf-8")
    js = (WEB / "compass" / "compass.js").read_text(encoding="utf-8")
    for text in (index, js):
        assert "SABIROUTE_ADMIN_KEY" not in text
        assert "sr_live_" not in text
        assert "document.cookie" not in text
    assert "token=" not in js
    assert "/v1/" not in js and "/admin/dashboard" not in js


def test_mount_portal_with_temp_web_dir(tmp_path: Path) -> None:
    with tempfile.TemporaryDirectory() as d:
        web = Path(d)
        (web / "compass").mkdir()
        (web / "compass" / "index.html").write_text(
            "<!doctype html><p>portal-shell</p>", encoding="utf-8"
        )
        (web / "compass" / "compass.js").write_text("// shell", encoding="utf-8")
        app = FastAPI()
        assert mount_portal(app, web) is True
        client = TestClient(app)
        assert client.get("/portal/").status_code == 200
        assert client.get("/portal/compass.js").status_code == 200
        assert client.get("/portal/nope.js").status_code == 404
