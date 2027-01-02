"""S0 (WP-01, Phase 58) account-persistence tests.

Accepted scope: ``docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`` §8.
Every test here runs on SQLite; the PostgreSQL-only path is opt-in through
``SABIROUTE_TEST_PG_URL`` and skips when the variable is unset, matching the
existing Postgres integration pattern.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

import pytest
import sqlalchemy
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from sabiroute.config.models import CloudAccountSettings, ConsoleSettings
from sabiroute.security import store as store_module
from sabiroute.security.store import (
    _API_KEYS,
    _INVITATIONS,
    _MEMBER_ROLES,
    _MEMBERS,
    _ORGANISATIONS,
    _WORKSPACES,
    CORE_TABLES,
    SCHEMA_MIGRATIONS,
    _group_tables,
    _migrate_api_key_ownership_columns,
    _schema_tables,
    applied_schema_revisions,
    check_schema,
    ensure_schema,
)
from sabiroute.security.tenancy_store import (
    ROLE_VOCABULARY,
    SqlTenancyStore,
    TenancyConflictError,
    TenancyError,
    normalise_email,
    normalise_slug,
)

S0_TABLES = {
    "sabiroute_organisations",
    "sabiroute_workspaces",
    "sabiroute_members",
    "sabiroute_member_roles",
    "sabiroute_invitations",
}
PG_URL_ENV = "SABIROUTE_TEST_PG_URL"


def _engine() -> Any:
    engine = create_engine("sqlite:///:memory:")
    ensure_schema(engine, groups="full")
    return engine


def _store(engine: Any) -> SqlTenancyStore:
    return SqlTenancyStore(engine)


# ---------------------------------------------------------------------------
# Migrations: revisions 0010 and 0011, recorded once, idempotent re-run
# ---------------------------------------------------------------------------


def test_s0_revisions_are_appended_after_0009_in_order() -> None:
    revisions = [revision for revision, _ in SCHEMA_MIGRATIONS]
    assert revisions[-10:] == [
        "0010-s0-account-tenancy",
        "0011-s0-api-key-ownership",
        "0012-wp02-sessions-and-tenant-audit",
        "0013-wp03-api-key-tenant-extensions",
        "0014-wp04-workspace-budgets",
        "0015-wp05-wallet-ledger",
        "0016-wp05-checkout-payments",
        "0017-wp05b-dual-gateway-fx",
        "0018-wp-idem-batch-a",
        "0019-wp-idem-07a-s4rb",
    ]
    assert revisions.index("0009-fs006-memory-injected") < revisions.index(
        "0010-s0-account-tenancy"
    )
    assert len(revisions) == len(set(revisions))


def test_revisions_0010_and_0011_recorded_once_and_second_run_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    ensure_schema(engine, groups="full")
    first = applied_schema_revisions(engine)
    assert first.count("0010-s0-account-tenancy") == 1
    assert first.count("0011-s0-api-key-ownership") == 1

    ensure_schema(engine, groups="full")
    second = applied_schema_revisions(engine)
    assert second.count("0010-s0-account-tenancy") == 1
    assert second.count("0011-s0-api-key-ownership") == 1
    assert sorted(second) == sorted(first)
    engine.dispose()


def test_migrate_api_key_ownership_columns_idempotent_sqlite_and_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The defensive ALTER adds only what is missing, per dialect, and re-runs cleanly."""
    sqlite_engine = create_engine("sqlite:///:memory:")
    ensure_schema(sqlite_engine, groups="full")
    before = {c["name"] for c in inspect(sqlite_engine).get_columns(_API_KEYS.name)}
    with sqlite_engine.begin() as connection:
        _migrate_api_key_ownership_columns(connection, sqlite_engine)
    after = {c["name"] for c in inspect(sqlite_engine).get_columns(_API_KEYS.name)}
    assert {"organisation_id", "workspace_id", "owner_member_id"} <= before
    assert after == before
    sqlite_engine.dispose()

    statements: list[str] = []

    class _Conn:
        dialect = type("D", (), {"name": "postgresql"})()

        def exec_driver_sql(self, sql: str) -> None:
            statements.append(sql)

    class _Eng:
        dialect = type("D", (), {"name": "postgresql"})()

    monkeypatch.setattr(
        sqlalchemy,
        "inspect",
        lambda _c: type(
            "I",
            (),
            {"get_columns": lambda self, _name: [{"name": "key_id"}]},
        )(),
    )
    _migrate_api_key_ownership_columns(_Conn(), _Eng())  # type: ignore[arg-type]
    assert [s for s in statements if "ADD COLUMN" in s] == [
        "ALTER TABLE sabiroute_api_keys ADD COLUMN IF NOT EXISTS organisation_id VARCHAR(36)",
        "ALTER TABLE sabiroute_api_keys ADD COLUMN IF NOT EXISTS workspace_id VARCHAR(36)",
        "ALTER TABLE sabiroute_api_keys ADD COLUMN IF NOT EXISTS owner_member_id VARCHAR(36)",
    ]
    assert len([s for s in statements if "CREATE INDEX IF NOT EXISTS" in s]) == 3


def test_ddl_runs_on_sqlite_and_postgres_dialects() -> None:
    """The S0 table metadata and the key-ownership columns compile for both dialects."""
    from sqlalchemy.dialects import postgresql, sqlite

    engine = create_engine("sqlite:///:memory:")
    ensure_schema(engine, groups="full")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert S0_TABLES <= tables
    key_columns = {c["name"] for c in inspector.get_columns(_API_KEYS.name)}
    assert {"organisation_id", "workspace_id", "owner_member_id"} <= key_columns
    engine.dispose()

    for table in (_ORGANISATIONS, _WORKSPACES, _MEMBERS, _MEMBER_ROLES, _INVITATIONS):
        for dialect in (sqlite.dialect(), postgresql.dialect()):
            str(table.compile(dialect=dialect))
            for column in table.columns:
                str(column.type.compile(dialect=dialect))
    postgres = postgresql.dialect()
    sqlite_dialect = sqlite.dialect()
    for column in ("organisation_id", "workspace_id", "owner_member_id"):
        assert _API_KEYS.c[column].type.compile(dialect=postgres) == "VARCHAR(36)"
        assert _API_KEYS.c[column].type.compile(dialect=sqlite_dialect) == "VARCHAR(36)"
        assert _API_KEYS.c[column].nullable is True


def test_check_schema_passes_and_schema_groups_keep_core_and_full_rules() -> None:
    core = create_engine("sqlite:///:memory:")
    ensure_schema(core, groups="core")
    core_tables = set(inspect(core).get_table_names())
    assert S0_TABLES <= core_tables
    check_schema(core)
    core.dispose()

    full = create_engine("sqlite:///:memory:")
    ensure_schema(full, groups="full")
    full_tables = set(inspect(full).get_table_names())
    assert S0_TABLES <= full_tables
    assert "sabichat_users" in full_tables
    check_schema(full)
    full.dispose()

    core_names = {t.name for t in CORE_TABLES}
    assert S0_TABLES <= core_names
    assert core_names.isdisjoint({t.name for t in store_module.SABICHAT_PRODUCT_TABLES})
    assert S0_TABLES <= {t.name for t in _group_tables("core")}
    assert S0_TABLES <= {t.name for t in _group_tables("full")}
    assert S0_TABLES <= {t.name for t in _schema_tables()}

    # check_schema requires the S0 tables: a database missing one fails closed.
    broken = create_engine("sqlite:///:memory:")
    ensure_schema(broken, groups="full")
    with broken.begin() as connection:
        connection.exec_driver_sql("DROP TABLE sabiroute_invitations")
    with pytest.raises(ValueError, match="missing tables"):
        check_schema(broken)
    broken.dispose()


def test_no_route_added_or_changed_openapi_contract() -> None:
    """The S0 build adds no route and nothing on the request path imports the store."""
    import subprocess
    import sys

    from sabiroute.api import admin

    routes = [(route.path, getattr(route, "methods", None)) for route in admin.router.routes]
    # S2 (P-S2-02) added GET /admin/api-keys/{key_id}; SEC-A8 adds the hidden
    # admin-only POST /admin/routing/auth-cooldowns/reset route.
    assert len(routes) == 39
    from sabiroute.security.permissions import AdminRole, required_role

    cooldown_reset = next(
        route
        for route in admin.router.routes
        if route.path == "/admin/routing/auth-cooldowns/reset"
    )
    assert cooldown_reset.methods == {"POST"}
    assert cooldown_reset.include_in_schema is False
    assert (
        required_role("POST", "/admin/routing/auth-cooldowns/reset")
        is AdminRole.ADMIN
    )
    assert ("/admin/api-keys/{key_id}", {"GET"}) in routes
    paths = {path for path, _ in routes}
    assert "/admin/api-keys" in paths
    assert not any("organisation" in p or "workspace" in p for p in paths)
    # S2 adds zero new write routes: PATCH stays held and unregistered.
    assert not any(
        "PATCH" in (methods or set()) and p.startswith("/admin/api-keys")
        for p, methods in routes
    )

    code = (
        "import sys;"
        "import sabiroute.main;"
        "print('sabiroute.security.tenancy_store' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": "src"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_flag_defaults_unchanged() -> None:
    from sabiroute.config.models import BillingSettings, SourceTypingSettings

    assert CloudAccountSettings().enabled is False
    assert ConsoleSettings().writes_enabled is False
    assert BillingSettings().enabled is False
    assert SourceTypingSettings().enabled is False


# ---------------------------------------------------------------------------
# Store: round-trip and invariants
# ---------------------------------------------------------------------------


def test_round_trip_organisation_default_workspace_member_role_invitation() -> None:
    engine = _engine()
    store = _store(engine)
    when = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)

    organisation, default_workspace = store.create_organisation("Acme Ltd", "Acme Ltd!", now=when)
    assert organisation.slug == "acme-ltd"
    assert organisation.status == "active"
    assert organisation.created_at == when
    assert store.get_organisation(organisation.id) == organisation
    assert default_workspace.organisation_id == organisation.id
    assert default_workspace.is_default is True
    assert default_workspace.slug == "default"

    workspace = store.create_workspace(organisation.id, "Research", "Research Team", now=when)
    assert workspace.is_default is False
    assert workspace.slug == "research-team"
    assert store.get_workspace(organisation.id, workspace.id) == workspace
    assert {w.slug for w in store.list_workspaces(organisation.id)} == {
        "default",
        "research-team",
    }

    member = store.create_member(organisation.id, "Ada@Example.COM", now=when)
    assert member.email == "ada@example.com"
    assert member.status == "invited"
    assert member.password_hash is None
    assert store.get_member_by_email(organisation.id, "ADA@example.com") == member

    owner_grant = store.grant_role(organisation.id, member.id, "org_owner", now=when)
    assert owner_grant.scope_type == "org"
    assert owner_grant.scope_id == organisation.id
    workspace_grant = store.grant_role(
        organisation.id, member.id, "workspace_admin", scope_id=workspace.id, now=when
    )
    assert workspace_grant.scope_type == "workspace"
    assert workspace_grant.scope_id == workspace.id
    assert {g.role for g in store.list_roles(member.id)} == {"org_owner", "workspace_admin"}

    invitation = store.create_invitation(
        organisation.id,
        "Grace@Example.COM",
        org_role="org_admin",
        workspace_ids=[workspace.id],
        expires_at=when,
        created_by_member_id=member.id,
        now=when,
    )
    assert invitation.email == "grace@example.com"
    assert invitation.org_role == "org_admin"
    assert invitation.workspace_ids == (workspace.id,)
    assert invitation.token_hash is None
    assert invitation.accepted_at is None
    assert store.list_invitations(organisation.id) == [invitation]
    engine.dispose()


def test_create_organisation_creates_default_workspace_atomically() -> None:
    engine = _engine()
    store = _store(engine)

    store.create_organisation("One", "same-slug")
    with pytest.raises(TenancyConflictError):
        store.create_organisation("Two", "same-slug")

    with engine.begin() as connection:
        rows = connection.execute(
            text("SELECT COUNT(*) FROM sabiroute_organisations WHERE slug = 'same-slug'")
        ).scalar()
        workspaces = connection.execute(
            text(
                "SELECT COUNT(*) FROM sabiroute_workspaces w "
                "JOIN sabiroute_organisations o ON o.id = w.organisation_id "
                "WHERE o.slug = 'same-slug'"
            )
        ).scalar()
    assert rows == 1
    assert workspaces == 1
    engine.dispose()


def test_no_partial_rows_on_failed_create_organisation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the default-workspace insert fails, the organisation insert rolls back."""
    engine = _engine()
    store = _store(engine)

    monkeypatch.setattr(
        "sabiroute.security.tenancy_store._WORKSPACES",
        store_module.Table("broken_workspaces", store_module.MetaData()),
    )
    with pytest.raises(sqlalchemy.exc.SQLAlchemyError):
        store.create_organisation("Broken Org", "broken-org")
    monkeypatch.undo()
    with engine.begin() as connection:
        count = connection.execute(
            text("SELECT COUNT(*) FROM sabiroute_organisations WHERE slug = 'broken-org'")
        ).scalar()
    assert count == 0
    engine.dispose()


def test_unique_org_slug_and_workspace_slug_per_org() -> None:
    engine = _engine()
    store = _store(engine)
    first, _ = store.create_organisation("First", "first")
    second, _ = store.create_organisation("Second", "second")

    with pytest.raises(TenancyConflictError):
        store.create_organisation("First Again", "FIRST")

    store.create_workspace(first.id, "Docs", "docs")
    store.create_workspace(second.id, "Docs", "docs")  # same slug, other org: allowed
    with pytest.raises(TenancyConflictError):
        store.create_workspace(first.id, "Docs 2", "Docs")
    with pytest.raises(TenancyConflictError):
        store.create_workspace(first.id, "Default Again", "default")
    engine.dispose()


def test_unique_member_email_per_org_and_normalisation() -> None:
    engine = _engine()
    store = _store(engine)
    first, _ = store.create_organisation("First", "first")
    second, _ = store.create_organisation("Second", "second")

    member = store.create_member(first.id, "  Mixed.Case@Example.org ")
    assert member.email == "mixed.case@example.org"
    with pytest.raises(TenancyConflictError):
        store.create_member(first.id, "MIXED.case@example.org")
    other = store.create_member(second.id, "mixed.case@example.org")
    assert other.organisation_id == second.id

    assert normalise_slug("  Hello   World  ") == "hello-world"
    assert normalise_email("A@B.CO") == "a@b.co"
    with pytest.raises(TenancyError):
        normalise_slug("!!!")
    with pytest.raises(TenancyError):
        normalise_email("not-an-email")
    engine.dispose()


def test_duplicate_role_rejected_and_scope_role_pairing_enforced() -> None:
    engine = _engine()
    store = _store(engine)
    org, default_workspace = store.create_organisation("Acme", "acme")
    member = store.create_member(org.id, "m@example.com")

    store.grant_role(org.id, member.id, "org_admin")
    with pytest.raises(TenancyConflictError):
        store.grant_role(org.id, member.id, "org_admin")

    # Unknown role rejected by the fixed CR-OD-R1 vocabulary.
    with pytest.raises(TenancyError) as exc:
        store.grant_role(org.id, member.id, "org_owner_plus")
    assert exc.value.kind == "unknown_role"
    assert ROLE_VOCABULARY == {
        "org_owner",
        "org_admin",
        "org_viewer",
        "workspace_admin",
        "workspace_member",
        "workspace_viewer",
    }

    # An org-scoped role cannot point at a workspace; a workspace role needs a workspace.
    with pytest.raises(TenancyError) as exc:
        store.grant_role(org.id, member.id, "org_viewer", scope_id=default_workspace.id)
    assert exc.value.kind == "scope_mismatch"
    with pytest.raises(TenancyError) as exc:
        store.grant_role(org.id, member.id, "workspace_viewer")
    assert exc.value.kind == "workspace_scope_required"

    # A workspace-scoped role with a workspace from another org is refused.
    other, other_workspace = store.create_organisation("Other", "other")
    with pytest.raises(TenancyError) as exc:
        store.grant_role(org.id, member.id, "workspace_viewer", scope_id=other_workspace.id)
    assert exc.value.kind == "workspace_not_in_organisation"
    assert store.grant_role(org.id, member.id, "workspace_viewer", scope_id=default_workspace.id)
    assert other.id != org.id
    engine.dispose()


def test_org_owner_cannot_be_granted_to_another_org_member() -> None:
    engine = _engine()
    store = _store(engine)
    first, _ = store.create_organisation("First", "first")
    second, _ = store.create_organisation("Second", "second")
    other_member = store.create_member(second.id, "x@example.com")

    with pytest.raises(TenancyError) as exc:
        store.grant_role(first.id, other_member.id, "org_owner")
    assert exc.value.kind == "member_not_in_organisation"
    assert store.list_roles(other_member.id) == []

    first_member = store.create_member(first.id, "y@example.com")
    with pytest.raises(TenancyError):
        store.grant_role(second.id, first_member.id, "org_owner")
    engine.dispose()


def test_one_default_workspace_per_org() -> None:
    engine = _engine()
    store = _store(engine)
    org, default_workspace = store.create_organisation("Acme", "acme")
    assert default_workspace.is_default is True

    # The schema itself refuses a second default for the same org (partial unique index).
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                _WORKSPACES.insert().values(
                    id="dup-default",
                    organisation_id=org.id,
                    name="dup",
                    slug="dup",
                    is_default=True,
                    mode=None,
                    created_at=datetime.now(UTC),
                    archived_at=None,
                )
            )
    other, other_default = store.create_organisation("Other", "other")
    assert other_default.is_default is True
    assert other.id != org.id
    engine.dispose()


def test_cross_organisation_workspace_lookup_returns_none() -> None:
    engine = _engine()
    store = _store(engine)
    first, first_default = store.create_organisation("First", "first")
    second, second_default = store.create_organisation("Second", "second")

    assert store.get_workspace(second.id, first_default.id) is None
    assert store.get_workspace(first.id, first_default.id) == first_default
    assert [w.id for w in store.list_workspaces(first.id)] == [first_default.id]

    member = store.create_member(first.id, "a@example.com")
    assert store.get_member_by_email(second.id, "a@example.com") is None
    with pytest.raises(TenancyError):
        store.grant_role(first.id, member.id, "workspace_viewer", scope_id=second_default.id)
    with pytest.raises(TenancyError):
        store.create_invitation(second.id, "new@example.com", workspace_ids=[first_default.id])
    engine.dispose()


def test_delete_organisation_with_children_refused_and_member_delete_cascades_roles() -> None:
    engine = _engine()
    store = _store(engine)
    org, _ = store.create_organisation("Acme", "acme")
    member = store.create_member(org.id, "m@example.com")
    store.grant_role(org.id, member.id, "org_owner")

    with pytest.raises(TenancyError) as exc:
        store.delete_organisation(org.id)
    assert exc.value.kind == "organisation_not_empty"

    assert store.delete_member(org.id, member.id) is True
    assert store.list_roles(member.id) == []
    with engine.begin() as connection:
        remaining = connection.execute(
            text("SELECT COUNT(*) FROM sabiroute_member_roles WHERE member_id = :m"),
            {"m": member.id},
        ).scalar()
    assert remaining == 0
    with pytest.raises(TenancyError):
        store.delete_organisation(org.id)
    engine.dispose()


def test_legacy_api_key_rows_have_null_ownership_before_and_after_0011() -> None:
    engine = _engine()
    now = datetime.now(UTC)
    legacy = {
        "key_id": "legacy-key-1",
        "key_hash": "a" * 64,
        "project_id": "proj",
        "name": "legacy",
        "created_at": now,
        "metadata_json": {},
    }
    with engine.begin() as connection:
        connection.execute(_API_KEYS.insert().values(**legacy))
        row = connection.execute(
            _API_KEYS.select().where(_API_KEYS.c.key_id == "legacy-key-1")
        ).first()
    assert row.organisation_id is None
    assert row.workspace_id is None
    assert row.owner_member_id is None

    # Re-running the migration never backfills or alters the row.
    with engine.begin() as connection:
        _migrate_api_key_ownership_columns(connection, engine)
        again = connection.execute(
            _API_KEYS.select().where(_API_KEYS.c.key_id == "legacy-key-1")
        ).first()
    assert (again.organisation_id, again.workspace_id, again.owner_member_id) == (None, None, None)
    engine.dispose()


def test_store_dataclasses_repr_carries_no_secret_material() -> None:
    engine = _engine()
    store = _store(engine)
    org, _ = store.create_organisation("Acme", "acme")
    member = store.create_member(org.id, "m@example.com")
    invitation = store.create_invitation(org.id, "i@example.com", created_by_member_id=member.id)
    assert "password_hash" not in repr(member)
    assert "token_hash" not in repr(invitation).lower()
    engine.dispose()


@pytest.mark.skipif(
    not os.environ.get(PG_URL_ENV),
    reason=f"{PG_URL_ENV} is not set; PostgreSQL integration tests skipped",
)
def test_s0_schema_and_store_on_postgres() -> None:
    url = os.environ[PG_URL_ENV]
    engine = create_engine(url)
    ensure_schema(engine, groups="full")
    ensure_schema(engine, groups="full")  # idempotent
    check_schema(engine)
    store = SqlTenancyStore(engine)
    org, workspace = store.create_organisation("PG Org", f"pg-org-{os.getpid()}")
    member = store.create_member(org.id, f"pg-{os.getpid()}@example.com")
    store.grant_role(org.id, member.id, "org_owner")
    assert store.get_workspace(org.id, workspace.id) == workspace
    assert store.list_roles(member.id)[0].role == "org_owner"
    engine.dispose()
