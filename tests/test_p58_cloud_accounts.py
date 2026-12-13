"""Phase 58 acceptance: cloud accounts off by default; governed issuance."""

from __future__ import annotations

import pytest

from sabiroute.cloud.accounts import AccountMode, CloudAccountStore, cloud_enabled
from sabiroute.config.models import SabiRouteConfig


def test_cloud_off_by_default() -> None:
    cfg = SabiRouteConfig()
    assert cfg.cloud_account.enabled is False
    assert cloud_enabled(cfg) is False
    assert cloud_enabled(None) is False


def test_issue_and_verify_key_digest_only() -> None:
    store = CloudAccountStore()
    acct = store.create_account(name="Acme", mode=AccountMode.BYOK, tenant_scope="acme")
    secret = store.issue_key(acct.account_id)
    assert secret.startswith("sk-sabi-")
    assert store.verify_key(acct.account_id, secret) is True
    assert store.verify_key(acct.account_id, secret + "x") is False
    # digest-only: the secret itself is never retained
    assert secret not in repr(store._key_digests)


def test_key_limit_and_revoke() -> None:
    store = CloudAccountStore()
    acct = store.create_account(name="A", mode="credits", tenant_scope="t", max_keys=1)
    store.issue_key(acct.account_id)
    with pytest.raises(ValueError, match="limit"):
        store.issue_key(acct.account_id)
    assert store.revoke_all(acct.account_id) == 1


def test_modes() -> None:
    store = CloudAccountStore()
    for mode in (AccountMode.BYOK, AccountMode.AGGREGATOR, AccountMode.CREDITS):
        a = store.create_account(name=mode.value, mode=mode, tenant_scope="t")
        assert a.mode == mode
