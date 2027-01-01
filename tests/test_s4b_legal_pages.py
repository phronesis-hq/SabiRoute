"""S4b (WP-06, Phase 85): legal, pricing and disclosure pages.

The pages are gated by owner-approved content records (P-S4B-01): with no
approved record every page is 404 and unlinked. These tests use clearly
labelled *test fixture* records in a temporary ``SABIROUTE_LEGAL_DIR`` to
prove the 200 path, the copy rules and the header/CSP contract; they do not
assert or invent any owner-approved wording. No approved record exists in
``docs/legal/`` at build time.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi import APIRouter
from fastapi.testclient import TestClient

from sabiroute.api.legal import LEGAL_ASSET_PATH, legal_router
from sabiroute.config.models import DeferredFeaturesSettings
from sabiroute.legal import content
from sabiroute.main import CONTENT_SECURITY_POLICY, STRICT_TRANSPORT_SECURITY, create_app

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = ROOT / "src" / "sabiroute" / "legal" / "templates"
LANDING = ROOT / "web" / "dashboard" / "landing.html"
REPO_LEGAL_DIR = ROOT / "docs" / "legal"

SERVED_PAGES = ("terms", "refunds", "privacy", "subprocessors", "pricing")
PATHS = {
    "terms": "/legal/terms",
    "refunds": "/legal/refunds",
    "privacy": "/legal/privacy",
    "subprocessors": "/legal/subprocessors",
    "pricing": "/pricing",
}

#: Test-fixture bodies — marked FIXTURE so no reader mistakes them for owner text.
FIXTURE_BODIES = {
    "terms": (
        "FIXTURE (test only). SabiRoute is a routing and governance gateway. "
        "Prices are in USD. Paystack is the payment processor at checkout.\n\n"
        "Governing law: [owner text required]. Contact: [owner text required]."
    ),
    "refunds": (
        "FIXTURE (test only). Refunds and chargebacks are made only as manual, "
        "audited adjustments to the wallet ledger. Send a request from your "
        "account.\n\nA superseding adjustment row is recorded; no ledger row is edited."
    ),
    "privacy": (
        "FIXTURE (test only). The service stores account data, routing telemetry "
        "and cost provenance. Prompt content is not stored by default.\n\n"
        "Data region: default region only. See /legal/subprocessors and /legal/terms."
    ),
    "subprocessors": (
        "FIXTURE (test only). Paystack - payment processor - billing contact and "
        "transaction reference, never card data.\n\n"
        "Email provider - reserved, unnamed until owner approval (none at launch)."
    ),
    "pricing": (
        "FIXTURE (test only). Pricing, USD list price.\n\n"
        "Free / self-host: $0, MIT licence, unlimited.\n\n"
        "Starter: $5/month flat. Top-ups never expire. No expiring credits, "
        "no percentage-of-inference fee. Inference is passed through at cost "
        "with zero token markup. Payment processor fees are disclosed separately "
        "and passed through separately. Paystack at checkout (Nigeria, "
        "converting at checkout)."
    ),
    "receipt": (
        "FIXTURE (test only). Top-up reference, amount in USD, date, payment "
        "status, processor fee as a separate line."
    ),
}

#: Approved header used by fixtures (never written to docs/legal/ by tests).
APPROVED = {
    "status": "approved",
    "approved_by": "owner",
    "approved_on": "2026-12-22",
    "approvals_ref": "APPROVALS.md - test fixture",
}


def write_record(
    directory: Path,
    page: str,
    body: str | None = None,
    *,
    header: dict[str, str] | None = None,
    raw: str | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{page}.txt"
    if raw is not None:
        path.write_text(raw, encoding="utf-8")
        return path
    fields = {"page": page, "version": "1", **APPROVED, **(header or {})}
    head = "\n".join(f"{key}: {value}" for key, value in fields.items())
    path.write_text(f"{head}\n\n{body if body is not None else FIXTURE_BODIES[page]}\n", "utf-8")
    return path


def approve_all(directory: Path, pages: tuple[str, ...] = SERVED_PAGES) -> None:
    for page in pages:
        write_record(directory, page)


def _state() -> Any:
    from sabiroute.gateway import build_gateway_state

    return build_gateway_state(
        config=make_config().model_copy(
            update={"deferred_features": DeferredFeaturesSettings(legal=True)}
        ),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


def _client() -> TestClient:
    return TestClient(create_app(state=_state()))


@pytest.fixture
def approved_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "legal"
    approve_all(directory)
    monkeypatch.setenv("SABIROUTE_LEGAL_DIR", str(directory))
    return directory


# --- copy rules (the copy test, shared by the content tests below) -------------

_PROHIBITED = (
    (re.compile(r"sendly|brewkeg|openrouter|paddle|lemon squeezy"), "unapproved vendor name"),
    (re.compile(r"\bteam\b|\benterprise\b"), "Team/Enterprise pricing row"),
    (re.compile(r"\bsla\b"), "SLA claim"),
    (re.compile(r"\d+(?:\.\d+)?\s*%"), "percentage figure or percentage fee"),
    (re.compile(r"instant refund|no refunds?\b|guaranteed? refund"), "refund claim"),
    (
        re.compile(r"\bsoc ?2\b|\biso ?27001\b|\bgdpr compliant|hipaa|certified|certification"),
        "certification claim",
    ),
    (re.compile(r"us-east|eu-west|ap-south|data cent(?:er|re)"), "regional hosting claim"),
    (re.compile(r"unlimited frontier"), "unlimited frontier tokens claim"),
    (re.compile(r"margin (?:of|is|:)"), "published margin figure"),
)

_REQUIRED: dict[str, tuple[tuple[str, str], ...]] = {
    "terms": (
        (r"routing", "routing"),
        (r"gateway", "gateway"),
        (r"\bUSD\b", "USD"),
        (r"Paystack", "Paystack at checkout"),
        (r"governing law", "governing-law slot"),
        (r"contact", "contact slot"),
    ),
    "refunds": (
        (r"manual", "manual adjustments"),
        (r"adjust", "adjustment"),
        (r"audit", "audited"),
        (r"ledger", "ledger rows"),
        (r"request", "how to request"),
    ),
    "privacy": (
        (r"account data", "account data"),
        (r"routing telemetry", "routing telemetry"),
        (r"cost provenance", "cost provenance"),
        (r"not stored by default", "prompt content not stored by default"),
        (r"default region only", "default region only"),
        (r"/legal/subprocessors", "link to subprocessors"),
        (r"/legal/terms", "link to Terms"),
    ),
    "subprocessors": (
        (r"Paystack", "payment processor row"),
        (r"never card data", "no card data"),
        (r"email", "email row"),
        (r"reserved|unnamed|none at launch", "email row reserved/unnamed"),
    ),
    "pricing": (
        (r"\bUSD\b", "USD"),
        (r"\$0", "Free $0"),
        (r"\bMIT\b", "MIT licence"),
        (r"\$5\s*/\s*month", "$5/month"),
        (r"never expire", "never-expiring top-ups"),
        (r"no expiring credits", "no expiring credits"),
        (r"zero token markup", "zero token markup"),
        (r"no percentage-of-inference fee", "no percentage-of-inference fee"),
        (r"processor fees? (?:is|are) disclosed separately", "processor fees disclosed separately"),
        (r"Paystack", "Paystack at checkout"),
    ),
}

#: The only numbers allowed in served body text (D02 amounts $0 and $5).
_ALLOWED_NUMBERS = frozenset({"0", "5"})


def copy_findings(page: str, text: str) -> list[str]:
    """Everything the copy contract forbids or requires and ``text`` lacks."""
    findings: list[str] = []
    lowered = text.lower()
    for pattern, label in _PROHIBITED:
        if pattern.search(lowered):
            findings.append(f"prohibited: {label}")
    for match in re.finditer(r"expiring credits?", lowered):
        if not lowered[: match.start()].rstrip().endswith("no"):
            findings.append("prohibited: expiring credits claim")
    for number in re.findall(r"\d+", text):
        if number not in _ALLOWED_NUMBERS:
            findings.append(f"prohibited: number {number!r} (only $0 and $5 allowed)")
    for pattern, label in _REQUIRED.get(page, ()):
        if not re.search(pattern, text, flags=re.IGNORECASE):
            findings.append(f"missing: {label}")
    return findings


def visible_text(markup: str) -> str:
    """Text a reader sees: comments and tags stripped."""
    without_comments = re.sub(r"<!--.*?-->", "", markup, flags=re.DOTALL)
    return re.sub(r"<[^>]+>", " ", without_comments)


def body_text(markup: str) -> str:
    """The rendered approved body only (not the 'Last approved' date line)."""
    inner = markup.split('<div class="legal-body">', 1)[1].split("</div>", 1)[0]
    return visible_text(inner)


# --- blueprint-named tests -----------------------------------------------------


def test_terms_refunds_privacy_pricing_return_200_and_are_linked_from_checkout(
    approved_dir: Path,
) -> None:
    write_record(approved_dir, "receipt")
    with _client() as client:
        pages = {}
        for path in PATHS.values():
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.headers["content-type"].startswith("text/html"), path
            assert response.headers["cache-control"] == "no-store", path
            assert "Last approved: 2026-12-22" in response.text, path
            pages[path] = response.text
        # Every served page links the other published pages (the checkout leg:
        # the checkout surfaces are Compass C-WP-06, not built; the receipt
        # record is owned here for it and is never a route).
        for path, body in pages.items():
            for other in PATHS.values():
                assert f'href="{other}"' in body, (path, other)
        assert client.get("/legal/receipt").status_code == 404
        assert client.get("/receipt").status_code == 404
    assert content.is_published(content.load_record(approved_dir, "receipt"), "receipt")
    links = [href for href, _ in content.published_links(approved_dir)]
    assert links == list(PATHS.values())


def test_copy_asserts_d02_facts_only(approved_dir: Path) -> None:
    with _client() as client:
        for page, path in PATHS.items():
            response = client.get(path)
            assert response.status_code == 200, path
            body = body_text(response.text)
            assert copy_findings(page, body) == [], (page, copy_findings(page, body))
    assert copy_findings("pricing", "FIXTURE USD $5/month only") != []


def test_no_percentage_fee_or_expiring_credit_claim() -> None:
    assert copy_findings("pricing", "We charge a 5.5% fee on inference.") != []
    assert copy_findings("pricing", "Credits expire after one month.") != []
    assert "prohibited: expiring credits claim" in copy_findings(
        "pricing", "Top-ups: expiring credits are offered."
    )
    # The accepted D02 phrase "no expiring credits" itself is allowed.
    assert "prohibited: expiring credits claim" not in copy_findings(
        "pricing", "Top-ups never expire. No expiring credits."
    )


def test_subprocessor_list_present_and_owner_approved_marker(approved_dir: Path) -> None:
    with _client() as client:
        response = client.get("/legal/subprocessors")
        assert response.status_code == 200
        assert "Paystack" in response.text
        assert "reserved, unnamed" in response.text
        assert "Last approved: 2026-12-22" in response.text
    assert copy_findings("subprocessors", "Paystack and Sendly.") != []
    assert copy_findings("subprocessors", FIXTURE_BODIES["subprocessors"]) == []


# --- approval gate (P-S4B-01) --------------------------------------------------


def test_unapproved_page_returns_404_and_is_not_linked(tmp_path: Path) -> None:
    empty = tmp_path / "empty-legal"
    empty.mkdir()
    with _client() as client:
        for path in PATHS.values():
            response = client.get(path)
            assert response.status_code == 404, path
            assert response.json()["detail"]["error"]["type"] == "not_found", path
        landing = client.get("/admin/dashboard/landing.html")
        assert landing.status_code == 200
        assert "/legal/" not in visible_text(landing.text)
        assert 'href="/pricing"' not in landing.text
    assert content.published_links(empty) == []
    assert content.footer_nav_html(content.published_links(empty)) == ""


def test_repo_legal_dir_publishes_nothing_until_owner_text_is_recorded() -> None:
    # No approved record exists at build: every page in the repository's own
    # docs/legal is either absent or fails the approval predicate.
    assert REPO_LEGAL_DIR.is_dir()
    for page in SERVED_PAGES:
        record = content.load_record(REPO_LEGAL_DIR, page)
        assert not content.is_published(record, page), page
    for tx in sorted(REPO_LEGAL_DIR.glob("*.txt")):
        record = content.load_record(REPO_LEGAL_DIR, tx.stem)
        assert record is None or not content.is_published(record, tx.stem), tx.name


def test_approved_record_with_owner_ref_returns_200(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    directory = tmp_path / "legal"
    write_record(directory, "terms")
    monkeypatch.setenv("SABIROUTE_LEGAL_DIR", str(directory))
    with _client() as client:
        response = client.get("/legal/terms")
        assert response.status_code == 200
        assert "Terms of service" in response.text
        assert "FIXTURE (test only)" in response.text
        # Pages that are not approved stay 404 and unlinked from the served page.
        assert client.get("/pricing").status_code == 404
        assert 'href="/legal/terms"' in response.text
        assert 'href="/pricing"' not in response.text


def test_draft_or_missing_approval_ref_not_served(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cases: dict[str, dict[str, str]] = {
        "terms": {"status": "draft"},
        "refunds": {"approved_by": "builder"},
        "privacy": {"approvals_ref": ""},
        "subprocessors": {"approved_on": "yesterday"},
        "pricing": {"approved_on": "2026-13-45"},
    }
    for page, overrides in cases.items():
        directory = tmp_path / f"case-{page}"
        write_record(directory, page, header=overrides)
        monkeypatch.setenv("SABIROUTE_LEGAL_DIR", str(directory))
        with _client() as client:
            response = client.get(PATHS[page])
            assert response.status_code == 404, (page, overrides)
    # Wrong page name, empty body, pending status, malformed header: all 404.
    bad = tmp_path / "bad"
    write_record(bad, "terms", header={"page": "privacy"})
    write_record(bad, "refunds", body="   ")
    write_record(bad, "privacy", header={"status": "pending"})
    write_record(bad, "subprocessors", raw="page: subprocessors\nnot a header line\n\nbody")
    write_record(bad, "pricing", raw="page: pricing\nunknown_key: x\n\nbody")
    monkeypatch.setenv("SABIROUTE_LEGAL_DIR", str(bad))
    with _client() as client:
        for path in PATHS.values():
            assert client.get(path).status_code == 404, path


def test_approval_change_needs_new_version_and_keeps_history(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    directory = tmp_path / "legal"
    write_record(directory, "terms")
    monkeypatch.setenv("SABIROUTE_LEGAL_DIR", str(directory))
    with _client() as client:
        first = client.get("/legal/terms").text
        assert "Last approved: 2026-12-22" in first

        history = directory / "history"
        history.mkdir()
        (directory / "terms.txt").rename(history / "terms-v1.txt")
        write_record(
            directory,
            "terms",
            FIXTURE_BODIES["terms"] + "\n\nSecond approved version fixture.",
            header={"version": "2", "approved_on": "2026-12-23"},
        )
        second = client.get("/legal/terms").text
        assert "Last approved: 2026-12-23" in second
        assert "Second approved version fixture" in second
        assert "2026-12-22" not in visible_text(second)

    # History alone never publishes: removing the current record unpublishes.
    (directory / "terms.txt").unlink()
    assert content.load_record(directory, "terms") is None
    assert all(page != "terms" for page, _ in content.published_links(directory))
    assert (history / "terms-v1.txt").is_file()


# --- boundary tests ------------------------------------------------------------


def test_legal_templates_contain_no_numbers_currency_or_claims() -> None:
    templates = sorted(p for p in TEMPLATES_DIR.iterdir() if p.suffix == ".html")
    assert [p.name for p in templates] == ["page.html"]
    for path in templates:
        raw = path.read_text(encoding="utf-8")
        text = visible_text(raw)
        assert not re.search(r"[0-9$%]", text), path.name
        for pattern, label in _PROHIBITED:
            assert not pattern.search(text.lower()), (path.name, label)
        markup = raw.lower()
        for forbidden in (
            "<style",
            "style=",
            "onclick=",
            "onload=",
            "onerror=",
            "http://",
            "https://",
            "<script",
        ):
            assert forbidden not in markup, (path.name, forbidden)
    css = (TEMPLATES_DIR / "legal.css").read_text(encoding="utf-8").lower()
    for forbidden in ("url(", "@import", "http://", "https://", "expression("):
        assert forbidden not in css, forbidden


def test_unknown_legal_slug_404_and_no_directory_listing() -> None:
    with _client() as client:
        for path in (
            "/legal/unknown",
            "/legal",
            "/legal/",
            "/legal/index.html",
            "/legal/receipt",
            "/legal/pricing",
            "/legal/terms/extra",
            "/legal/assets",
        ):
            response = client.get(path)
            assert response.status_code == 404, path
            detail = response.json()["detail"]
            # Router-handled misses use the S1 envelope; a path the router
            # cannot match (``/legal``, ``/legal/``, extra segments) is the
            # framework's plain 404. Neither is a directory listing.
            if isinstance(detail, dict):
                assert detail["error"]["type"] == "not_found", path
            assert "Terms of service" not in response.text, path
        asset = client.get(LEGAL_ASSET_PATH)
        assert asset.status_code == 200
        assert asset.headers["content-type"].startswith("text/css")
        assert "Terms of service" not in asset.text


def test_legal_router_get_only_405_on_post() -> None:
    with _client() as client:
        for path in PATHS.values():
            assert client.get(path).status_code in (200, 404), path
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                response = client.request(method, path)
                assert response.status_code == 405, (method, path)
        schema = client.app.openapi()["paths"]  # type: ignore[attr-defined]
        for path in ("/legal/{slug}", "/pricing"):
            assert set(schema[path]) == {"get"}, path
        assert not any("legal/assets" in p for p in schema)


def test_legal_pages_carry_strict_csp_and_nosniff(approved_dir: Path) -> None:
    with _client() as client:
        for path in (*PATHS.values(), LEGAL_ASSET_PATH):
            response = client.get(path)
            assert response.status_code == 200, path
            assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY, path
            assert response.headers["x-content-type-options"] == "nosniff", path
            assert response.headers["strict-transport-security"] == STRICT_TRANSPORT_SECURITY
        assert client.get("/legal/unknown").headers["content-security-policy"] == (
            CONTENT_SECURITY_POLICY
        )


def test_footer_links_only_published_pages(approved_dir: Path) -> None:
    html = LANDING.read_text(encoding="utf-8")
    footer = html.split("<footer>", 1)[1].split("</footer>", 1)[0]
    published_paths = {path for path, _ in content.published_links(REPO_LEGAL_DIR)}
    for href in re.findall(r'href="([^"]+)"', footer):
        assert href in published_paths, href
    # With nothing published in docs/legal/ the footer carries no legal link
    # and no nav; the generated nav lists exactly the published pages.
    if not published_paths:
        assert "/legal/" not in footer
        assert 'href="/pricing"' not in footer
        assert content.footer_nav_html([]) == ""
    nav = content.footer_nav_html([(PATHS["terms"], "Terms of service")])
    assert nav == (
        '<nav class="legal" aria-label="Legal"><a href="/legal/terms">Terms of service</a></nav>'
    )
    # The approved fixture dir publishes all five, so the generated nav lists all five.
    links = content.published_links(approved_dir)
    assert [href for href, _ in links] == list(PATHS.values())
    assert content.footer_nav_html(links).count("<a ") == 5


def test_flags_off_pages_still_public_and_other_routes_identical(
    approved_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sabiroute.config.models import BillingSettings, CloudAccountSettings

    assert BillingSettings().enabled is False
    assert CloudAccountSettings().enabled is False

    with _client() as client:
        state = client.app.state.gateway  # type: ignore[attr-defined]
        config = getattr(state, "config", None)
        assert getattr(getattr(config, "billing", None), "enabled", False) is False
        assert getattr(getattr(config, "cloud_account", None), "enabled", False) is False
        for path in PATHS.values():
            assert client.get(path).status_code == 200, path

    # The legal router adds only its own three route objects and nothing else
    # changes in the app's route table.
    import sabiroute.main as main_module

    def paths_of(app: Any) -> set[str]:
        # Included routers sit behind wrapper objects that expose the inner
        # routes through ``original_router`` (same flattening as S1's tests).
        found: set[str] = set()

        def walk(routes: Any) -> None:
            for route in routes:
                path = getattr(route, "path", None)
                if isinstance(path, str) and path:
                    found.add(path)
                original = getattr(route, "original_router", None)
                if original is not None:
                    walk(original.routes)

        walk(app.routes)
        return found

    # Routes are registered on startup, so read the table inside the client.
    with TestClient(create_app(state=_state())) as client:
        with_legal = paths_of(client.app)
    monkeypatch.setattr(main_module, "legal_router", APIRouter())
    with TestClient(create_app(state=_state())) as client:
        without_legal = paths_of(client.app)
    added = with_legal - without_legal
    assert added == {"/legal/{slug}", "/pricing", LEGAL_ASSET_PATH}
    assert without_legal - with_legal == set()


def test_legal_router_absent_when_no_web_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    import sabiroute.main as main_module

    monkeypatch.setattr(main_module, "_web_dir", lambda: None)
    with TestClient(create_app(state=_state())) as client:
        paths = set()
        for route in client.app.routes:
            path = getattr(route, "path", None)
            if isinstance(path, str):
                paths.add(path)
            original = getattr(route, "original_router", None)
            if original is not None:
                paths |= {r.path for r in original.routes if isinstance(r.path, str)}
        assert "/legal/{slug}" not in paths
        assert "/pricing" not in paths
        assert client.get("/legal/terms").status_code == 404
        # The static sibling UIs are absent for the same reason.
        assert client.get("/admin/dashboard/").status_code == 404


def test_no_secret_or_account_data_in_served_pages(approved_dir: Path) -> None:
    with _client() as client:
        for path in PATHS.values():
            response = client.get(path)
            assert response.status_code == 200, path
            lowered = response.text.lower()
            for forbidden in (
                "script",
                "bearer",
                "sabi_session",
                "x-sabi-tenant",
                "api_key",
                "api-key",
                "password",
                "secret",
                "sk-",
                "admin",
                "session",
            ):
                assert forbidden not in lowered, (path, forbidden)
            assert "http://" not in lowered and "https://" not in lowered
    for name in ("__init__.py", "content.py"):
        source = (ROOT / "src" / "sabiroute" / "legal" / name).read_text(encoding="utf-8")
        assert "secret" not in source.lower()


# --- content tests -------------------------------------------------------------


def test_pricing_states_d02_facts(approved_dir: Path) -> None:
    with _client() as client:
        text = body_text(client.get("/pricing").text)
    assert copy_findings("pricing", text) == []
    for phrase in (
        "USD",
        "$0",
        "$5/month",
        "never expire",
        "no expiring credits",
        "zero token markup",
        "no percentage-of-inference fee",
        "disclosed separately",
        "Paystack at checkout",
    ):
        assert phrase.lower() in text.lower(), phrase
    # The pricing record must carry D02 facts only: a missing fact is a failure.
    assert "missing: $5/month" in copy_findings("pricing", "Pricing in USD, $0 free.")
    assert copy_findings("pricing", "Team plan: $20/month") != []


def test_terms_do_not_name_unapproved_vendor_or_region(approved_dir: Path) -> None:
    with _client() as client:
        text = visible_text(client.get("/legal/terms").text)
    for name in (
        "Paddle",
        "Lemon Squeezy",
        "OpenRouter",
        "BrewKeg",
        "Sendly",
        "us-east",
        "eu-west",
        "data center",
        "SLA",
    ):
        assert name.lower() not in text.lower(), name
    assert copy_findings("terms", "Terms: Paystack and Paddle. Data region eu-west.") != []


def test_receipt_record_has_no_card_data_fields(approved_dir: Path) -> None:
    write_record(approved_dir, "receipt")
    record = content.load_record(approved_dir, "receipt")
    assert record is not None
    assert content.is_published(record, "receipt")
    text = visible_text(record.body).lower()
    for field in ("top-up reference", "amount in usd", "date", "payment status", "processor fee"):
        assert field in text, field
    for forbidden in ("card number", "cvv", "expiry", "security code", "email"):
        assert forbidden not in text, forbidden
    assert "receipt" not in content.PAGE_PATHS
    assert "receipt" not in content.ROUTES.values()


def test_body_text_is_html_escaped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    directory = tmp_path / "legal"
    body = "FIXTURE $0 and $5/month <script>alert('x')</script> & <b>bold</b>"
    write_record(directory, "terms", body)
    monkeypatch.setenv("SABIROUTE_LEGAL_DIR", str(directory))
    with _client() as client:
        text = client.get("/legal/terms").text
    assert "<script>" not in text
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in text
    assert "&amp; &lt;b&gt;bold&lt;/b&gt;" in text
    assert "<b>bold</b>" not in text


def test_link_order_follows_page_order(approved_dir: Path) -> None:
    links = content.published_links(approved_dir)
    assert [href for href, _ in links] == list(content.PAGE_PATHS.values())
    assert [label for _, label in links] == [
        "Terms of service",
        "Refund and chargeback policy",
        "Privacy disclosure",
        "Subprocessor list",
        "Pricing",
    ]
    assert legal_router is not None
