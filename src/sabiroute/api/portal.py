"""C-WP-02 customer portal: the static customer console served at ``/portal/``.

The mount is a secret-free static shell, exactly like the operator dashboard
at ``/admin/dashboard``: it holds no credential and adds no API path. The data
it requests stays behind the tenant auth/org routers, which are registered
only when ``cloud_account.enabled`` is true. Per the accepted P-CWP02-02
option A the mount is always served; when the flag is off the shell sees the
tenant routes absent (404) and renders the honest disabled state.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

PORTAL_MOUNT_PATH = "/portal"
PORTAL_MOUNT_NAME = "customer-portal"


def portal_dir(web_dir: Path | None) -> Path | None:
    """Return the customer console asset directory, or ``None`` when absent."""
    if web_dir is None:
        return None
    candidate = web_dir / "compass"
    return candidate if candidate.is_dir() else None


def mount_portal(app: FastAPI, web_dir: Path | None) -> bool:
    """Mount the customer console under ``/portal``.

    Returns ``True`` when the mount was added. The mount is unauthenticated on
    purpose: the page is static and secret-free, and every data request it
    makes still passes through the tenant session cookie and the
    ``cloud_account.enabled`` gate on the API side.
    """
    directory = portal_dir(web_dir)
    if directory is None:
        return False
    app.mount(
        PORTAL_MOUNT_PATH,
        StaticFiles(directory=directory, html=True),
        name=PORTAL_MOUNT_NAME,
    )
    return True
