"""S4b (WP-06, Phase 85): public legal, pricing and disclosure pages.

A standalone GET-only router registered beside the dashboard and portal static
mounts (``main.py``, inside the ``web_dir is not None`` block and outside any
``cloud_account``/``billing`` branch). It decides whether a page's text is
owner-approved (:mod:`sabiroute.legal.content`) and returns the rendered page,
or a 404 in the S1 error envelope. No token, no session, no account data, no
flag, no database: the approved-content record is the only input.

Paths (P-S4B-02): ``/legal/terms``, ``/legal/refunds``, ``/legal/privacy``,
``/legal/subprocessors`` and ``/pricing``; any other slug under ``/legal/`` is
404 ``not_found`` (no index page, no directory listing). The same-origin
stylesheet lives at ``/legal/assets/legal.css`` — a template asset, not a
page, because the strict CSP forbids inline style and the static mounts are
all-or-nothing and would publish unapproved drafts.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response

from ..legal import content

legal_router = APIRouter(tags=["legal"])

LEGAL_ASSET_PATH = "/legal/assets/legal.css"
_NO_STORE = {"Cache-Control": "no-store"}


def _not_found(message: str = "Resource not found.") -> HTTPException:
    """The S1 error envelope ``{"detail":{"error":{"type","message"}}}``."""
    return HTTPException(
        status_code=404,
        detail={"error": {"type": "not_found", "message": message}},
    )


@legal_router.get(LEGAL_ASSET_PATH, include_in_schema=False)
def legal_stylesheet() -> Response:
    """Same-origin stylesheet for the legal pages (layout only, no claims)."""
    return Response(
        content=content.stylesheet(),
        media_type="text/css",
        headers=dict(_NO_STORE),
    )


def _serve(path: str) -> HTMLResponse:
    slug = content.ROUTES.get(path)
    if slug is None:
        raise _not_found()
    status, body = content.page_response(slug)
    if status != 200 or body is None:
        raise _not_found()
    return HTMLResponse(content=body, headers=dict(_NO_STORE))


@legal_router.get("/pricing")
def pricing_page() -> HTMLResponse:
    """Pricing page (D02 facts only) when its text is owner-approved, else 404."""
    return _serve("/pricing")


@legal_router.get("/legal/{slug}")
def legal_page(slug: str) -> HTMLResponse:
    """Terms, refunds, privacy or subprocessors when approved; else 404."""
    return _serve(f"/legal/{slug}")
