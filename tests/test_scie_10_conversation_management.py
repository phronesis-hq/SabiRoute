"""SCIE-10 conversation context management (phase 73) tests."""

from __future__ import annotations

import json
import re
import socket
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sabiroute.context_intelligence.config import (
    BudgetsConfig,
    ContextIntelligenceSettings,
    ConversationContextSettings,
    ScieMode,
)
from sabiroute.context_intelligence.conversation.api import router as conversation_router
from sabiroute.context_intelligence.conversation.budget import (
    conversation_tokens,
    effective_budget,
    model_context_window,
)
from sabiroute.context_intelligence.conversation.dedup import STUB_LABEL
from sabiroute.context_intelligence.conversation.preservation import extract_preserved_facts
from sabiroute.context_intelligence.conversation.service import ConversationContextManager
from sabiroute.context_intelligence.conversation.summary import (
    SUMMARY_LABEL,
    SUMMARY_PROVENANCE,
    is_summary_message,
)
from sabiroute.context_intelligence.recovery import LocalRecoveryStore, cipher_for_key
from sabiroute.security.auth import require_admin_key

KEY = b"k" * 32
BIG = "We discussed the pipeline and its retry behaviour in detail. " * 30


def _store() -> LocalRecoveryStore:
    return LocalRecoveryStore(cipher_for_key(KEY, prefer="hmac"))


def _enabled(**kw: Any) -> ConversationContextSettings:
    return ConversationContextSettings(enabled=True, **kw)


def _conversation() -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": "You must never drop this system instruction."},
        {"role": "developer", "content": "Developer constraint: only use stdlib modules."},
        {
            "role": "user",
            "content": "TODO: finish the parser in src/gateway.py; must not add new "
            "dependencies. Error: ValueError: bad gateway_worker token.\n\n" + BIG,
        },
        {"role": "assistant", "content": "Pending decision on cache layout.\n" + BIG},
        {"role": "user", "content": "Continue the retry work. " + BIG},
        {"role": "assistant", "content": "Working on retry_helper now. " + BIG},
    ]


def _dump(messages: list[dict[str, Any]]) -> str:
    return json.dumps(messages, ensure_ascii=False, sort_keys=True)


def _mask(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    text = re.sub(r"rec_[A-Za-z0-9_\-]+", "rec_X", _dump(messages))
    return list(json.loads(text))


# --- settings / disabled ----------------------------------------------------


def test_conversation_settings_default_off_and_validated() -> None:
    settings = ContextIntelligenceSettings()
    assert settings.conversation_context == ConversationContextSettings()
    assert settings.conversation_context.enabled is False
    assert settings.mode is ScieMode.OBSERVE
    with pytest.raises(ValidationError):
        ConversationContextSettings(unknown_field=1)


def test_disabled_config_is_byte_identical_passthrough() -> None:
    messages = _conversation()
    before = _dump(messages)
    manager = ConversationContextManager(ConversationContextSettings())
    outcome = manager.manage(
        messages, provider="anthropic", model="claude-sonnet", budget_tokens=10
    )
    assert outcome.applied is False and outcome.reason == "disabled"
    assert outcome.recovery_ref is None
    assert _dump(outcome.messages) == before
    assert _dump(messages) == before  # input never mutated
    assert outcome.audit["enabled"] is False and outcome.audit["provider_calls"] is False


# --- duplicate context detection -------------------------------------------


def test_duplicate_turns_are_elided_losslessly_with_reference() -> None:
    dup = "The duplicate long turn content repeated across the session. " * 12
    messages = [
        {"role": "user", "content": dup},
        {"role": "assistant", "content": "ack"},
        {"role": "user", "content": dup},
    ]
    manager = ConversationContextManager(_enabled(keep_recent_turns=5))
    outcome = manager.manage(messages, provider="anthropic", model="claude", budget_tokens=10_000)
    assert outcome.applied is True and outcome.reason == "applied_dedup_lossless"
    assert outcome.recovery_ref is None  # lossless: content retained in place
    assert outcome.audit["duplicates"] == [{"turn_id": "t2", "duplicate_of": "t0"}]
    assert outcome.messages[0]["content"] == dup  # retained original untouched
    assert outcome.messages[2]["content"] == STUB_LABEL.format(turn_id="t0")
    assert "lossless reference" in outcome.messages[2]["content"]
    assert outcome.audit["tokens_after"] < outcome.audit["tokens_before"]


def test_tiny_duplicate_is_not_replaced_by_a_larger_stub() -> None:
    messages = [{"role": "user", "content": "ok"}, {"role": "user", "content": "ok"}]
    manager = ConversationContextManager(_enabled(keep_recent_turns=5))
    outcome = manager.manage(messages, budget_tokens=10_000)
    assert outcome.audit["duplicates"] == [] and outcome.messages == messages


def test_dedup_never_rewrites_messages_at_or_before_cache_control_breakpoint() -> None:
    dup = "Cached prefix content that must stay byte-identical to reuse the cache. " * 10
    messages = [
        {"role": "user", "content": dup},
        {"role": "user", "content": dup, "cache_control": {"type": "ephemeral"}},
        {"role": "assistant", "content": "ack"},
        {"role": "user", "content": dup},
    ]
    before = _dump(messages)
    manager = ConversationContextManager(_enabled(keep_recent_turns=5))
    outcome = manager.manage(messages, budget_tokens=10_000)
    assert outcome.audit["protected_prefix_end"] == 1
    assert outcome.messages[0] == messages[0] and outcome.messages[1] == messages[1]
    assert _dump(messages) == before
    assert outcome.audit["duplicates"] == [{"turn_id": "t3", "duplicate_of": "t0"}]
    assert outcome.messages[3]["content"] == STUB_LABEL.format(turn_id="t0")


# --- summary compaction + recovery + audit ----------------------------------


def test_over_budget_conversation_is_compacted_with_recovery_ref_and_audit() -> None:
    messages = _conversation()
    store = _store()
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=store, tenant_id="tenant-a"
    )
    outcome = manager.manage(
        messages, provider="anthropic", model="claude-sonnet", budget_tokens=400
    )
    assert outcome.applied is True and outcome.reason == "applied_summary_compaction"
    assert outcome.recovery_ref and outcome.recovery_ref.startswith("rec_")
    audit = outcome.audit
    assert audit["compaction_applied"] is True and audit["recovery_ref"] == outcome.recovery_ref
    assert audit["tokens_before"] > audit["tokens_after"] and audit["tokens_saved"] > 0
    assert audit["compacted_turn_ids"] == ["t2", "t3", "t4"]
    assert audit["summary_turn_id"] == "t2"
    assert audit["preserved_facts"] and audit["provider_calls"] is False
    assert outcome.messages[0] == messages[0] and outcome.messages[1] == messages[1]
    assert outcome.messages[2]["role"] == "user" and is_summary_message(outcome.messages[2])
    assert len(outcome.messages) == 4
    assert manager.original(outcome.recovery_ref, "tenant-a") == messages


def test_summary_is_labelled_with_provenance_and_distinguishable_from_source() -> None:
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(_conversation(), budget_tokens=400)
    summary = outcome.messages[2]
    content = summary["content"]
    assert content.startswith(SUMMARY_LABEL)
    assert "generated, not a substitute for the original messages" in content
    assert f"provenance={SUMMARY_PROVENANCE}" in content
    assert f"recovery_ref={outcome.recovery_ref}" in content
    assert "- [t2 role=user]" in content
    # Source messages are never relabelled as summaries.
    assert sum(1 for m in outcome.messages if is_summary_message(m)) == 1
    assert not is_summary_message(outcome.messages[0])


def test_system_and_developer_instructions_are_never_summarised_away() -> None:
    messages = _conversation()
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=0), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=200)
    assert outcome.messages[0] == messages[0]
    assert outcome.messages[1] == messages[1]
    assert outcome.audit["protected_turn_ids"] == ["t0", "t1"]
    assert "t0" not in outcome.audit["compacted_turn_ids"]
    assert "t1" not in outcome.audit["compacted_turn_ids"]
    joined = _dump(outcome.messages[:2])
    assert "must never drop this system instruction" in joined
    assert "only use stdlib modules" in joined


def test_unresolved_tasks_decisions_and_constraints_are_preserved() -> None:
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=0), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(_conversation(), budget_tokens=200)
    summary = outcome.messages[2]["content"]
    line = (
        "TODO: finish the parser in src/gateway.py; must not add new dependencies. "
        "Error: ValueError: bad gateway_worker token."
    )
    assert f"PRESERVED [unresolved_task] (t2): {line}" in summary
    assert f"PRESERVED [error] (t2): {line}" in summary
    decision = "PRESERVED [decision] (t3): Pending decision on cache layout."
    assert decision in summary
    kinds = {(f["kind"], f["turn_id"]) for f in outcome.audit["preserved_facts"]}
    assert ("constraint", "t2") in kinds and ("unresolved_task", "t2") in kinds


def test_code_identifiers_paths_and_errors_are_preserved_verbatim() -> None:
    facts = extract_preserved_facts(
        {
            "role": "user",
            "content": (
                "Fix gateway_worker in src/gateway.py; raised ValueError: bad token\n"
                "call retry_helper()"
            ),
        },
        index=2,
    )
    by_kind: dict[str, list[str]] = {}
    for fact in facts:
        by_kind.setdefault(fact["kind"], []).append(fact["text"])
    assert any("gateway_worker" in t for t in by_kind.get("identifier", []))
    assert any("src/gateway.py" in t for t in by_kind.get("path", []))
    assert any("ValueError: bad token" in t for t in by_kind.get("error", []))
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=0), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(_conversation(), budget_tokens=200)
    summary = outcome.messages[2]["content"]
    assert "src/gateway.py" in summary and "gateway_worker" in summary
    assert "ValueError" in summary and "retry_helper" not in outcome.audit["compacted_turn_ids"]


def test_keep_recent_turns_stay_verbatim_and_cache_prefix_untouched() -> None:
    messages = _conversation()
    messages[3] = {**messages[3], "cache_control": {"type": "ephemeral"}}
    before = _dump(messages[:4])
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=400)
    assert _dump(messages[:4]) == before
    # t3 carries cache_control -> protected prefix ends at 3; t4 compacted, t5 is recent tail.
    assert outcome.audit["protected_prefix_end"] == 3
    assert outcome.audit["compacted_turn_ids"] == ["t4"]
    assert outcome.messages[:4] == messages[:4]
    assert outcome.messages[-1] == messages[5]


def test_without_recovery_store_originals_are_returned_not_a_summary() -> None:
    messages = _conversation()
    manager = ConversationContextManager(_enabled(keep_recent_turns=1))
    outcome = manager.manage(messages, budget_tokens=400, tenant_id="t")
    assert outcome.applied is False and outcome.reason == "recovery_unavailable"
    assert outcome.recovery_ref is None
    assert outcome.messages == messages
    assert outcome.evidence_preview and is_summary_message(outcome.evidence_preview[2])
    assert outcome.audit["compaction_applied"] is False
    assert outcome.audit["not_applied_reason"] == "recovery_unavailable"


def test_below_minimum_expected_savings_config_is_respected() -> None:
    budgets = BudgetsConfig(minimum_expected_token_savings=100_000)
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), budgets=budgets, store=_store(), tenant_id="t"
    )
    outcome = manager.manage(_conversation(), budget_tokens=400)
    assert outcome.applied is False and outcome.reason == "below_minimum_savings"
    assert outcome.messages == _conversation()
    assert outcome.evidence_preview and is_summary_message(outcome.evidence_preview[2])


# --- model/provider budgeting -----------------------------------------------


def test_model_and_provider_specific_context_windows_cap_the_budget() -> None:
    assert model_context_window("anthropic", "claude-sonnet") == 200_000
    assert model_context_window("openai", "gpt-4o") == 128_000
    assert model_context_window(None, None) == 128_000
    assert model_context_window("openai", "gpt-4o", {"openai/gpt-4o": 64_000}) == 64_000
    assert effective_budget("openai", "gpt-4o") == 128_000
    assert effective_budget("openai", "gpt-4o", budget_tokens=500_000) == 128_000
    assert effective_budget("openai", "gpt-4o", budget_tokens=1000, reserve_tokens=200) == 1000
    assert effective_budget("openai", "gpt-4o", reserve_tokens=200_000) == 1
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1, context_window_overrides={"openai": 300}),
        store=_store(),
        tenant_id="t",
    )
    outcome = manager.manage(_conversation(), provider="openai", model="gpt-4o")
    assert outcome.audit["context_window"] == 300
    assert outcome.audit["budget_tokens"] == 300
    assert outcome.applied is True and outcome.reason == "applied_summary_compaction"


# --- savings ledger / determinism / no network ------------------------------


def test_savings_are_recorded_per_bucket_in_the_savings_ledger() -> None:
    dup = "A long duplicated user question repeated later in the conversation. " * 10
    messages = [
        {"role": "user", "content": dup},
        {"role": "assistant", "content": "reply " + BIG},
        {"role": "user", "content": dup},
        {"role": "assistant", "content": "more " + BIG},
        {"role": "user", "content": "tail " + BIG},
    ]
    sink_entries: list[dict[str, Any]] = []
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1),
        store=_store(),
        tenant_id="t",
        savings_sink=sink_entries.append,
    )
    outcome = manager.manage(messages, budget_tokens=300, request_id="req-1")
    assert outcome.applied is True
    buckets = manager.savings_by_bucket()
    assert buckets["dedup"] > 0 and buckets["compression"] > 0
    assert {e["bucket"] for e in manager.ledger} == {"dedup", "compression"}
    assert sink_entries == manager.ledger
    comp = [e for e in manager.ledger if e["bucket"] == "compression"][0]
    assert comp["request_id"] == "req-1" and comp["recovery_ref"] == outcome.recovery_ref
    assert comp["tokens_after"] < comp["tokens_before"]


def test_model_assisted_summary_flag_never_calls_a_provider_on_the_hot_path() -> None:
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1, model_assisted_summary=True),
        store=_store(),
        tenant_id="t",
    )
    outcome = manager.manage(
        _conversation(), provider="anthropic", model="claude", budget_tokens=400
    )
    assert outcome.applied is True and outcome.reason == "applied_summary_compaction"
    assert outcome.audit["model_assisted_requested"] is True
    assert outcome.audit["model_assisted_used"] is False
    assert outcome.audit["provider_calls"] is False
    assert f"provenance={SUMMARY_PROVENANCE}" in outcome.messages[2]["content"]


def test_conversation_management_is_deterministic_and_makes_no_network_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("conversation management must never open a network connection")

    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    a = ConversationContextManager(_enabled(keep_recent_turns=1), store=_store(), tenant_id="t")
    b = ConversationContextManager(_enabled(keep_recent_turns=1), store=_store(), tenant_id="t")
    first = a.manage(_conversation(), budget_tokens=400)
    second = b.manage(_conversation(), budget_tokens=400)
    # Only the recovery reference differs between two runs.
    assert _mask(first.messages) == _mask(second.messages)
    assert first.reason == second.reason == "applied_summary_compaction"
    assert first.audit["tokens_after"] == second.audit["tokens_after"]
    assert first.audit["compacted_turn_ids"] == second.audit["compacted_turn_ids"]


# --- review regressions (PR #305) --------------------------------------------


def test_summary_relabel_never_overwrites_protected_or_source_turns() -> None:
    # HIGH-1: replacement happens at the known compacted slot, never by text match.
    label = SUMMARY_LABEL
    protected = label + " but this is a real system instruction and must survive."
    lookalike = label + " — a user's own quoted text kept in the recent tail."
    messages = [
        {"role": "system", "content": protected},
        {"role": "developer", "content": "Developer rule: keep identifiers."},
        {"role": "user", "content": "TODO: finish retry_helper.\n" + BIG},
        {"role": "assistant", "content": "Pending decision on layout. " + BIG},
        {"role": "user", "content": "Continue. " + BIG},
        {"role": "user", "content": lookalike},
    ]
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=300)
    assert outcome.applied is True and outcome.reason == "applied_summary_compaction"
    assert outcome.messages[0] == messages[0]  # protected label-looking turn intact
    assert outcome.messages[1] == messages[1]
    assert outcome.messages[-1] == messages[5]  # source lookalike in recent tail intact
    assert outcome.messages[2]["content"].startswith(label)
    assert f"recovery_ref={outcome.recovery_ref}" in outcome.messages[2]["content"]
    generated = [
        m for m in outcome.messages if "provenance=deterministic-extractive" in m["content"]
    ]
    assert len(generated) == 1 and generated[0] is outcome.messages[2]
    # A second pass over the already-summarised conversation never overwrites the
    # protected or lookalike turns; re-summarising would grow (the facts are
    # quoted verbatim) so the original of that pass is returned unchanged.
    again = ConversationContextManager(_enabled(keep_recent_turns=0), store=_store(), tenant_id="t")
    second = again.manage(outcome.messages, budget_tokens=200)
    assert second.applied is False and second.reason == "below_minimum_savings"
    assert second.messages == outcome.messages
    assert second.messages[0] == messages[0]
    assert second.evidence_preview is not None


def test_preserved_fact_keeps_the_full_long_sentence_verbatim() -> None:
    # MEDIUM-1: no 300-char truncation; the identifier at the end survives.
    long_prefix = "We went through " + "several implementation details and history " * 8
    line = long_prefix + "TODO: the follow-up fix must update retry_helper_super_long_identifier."
    assert len(line) > 300
    facts = extract_preserved_facts({"role": "user", "content": line}, index=4)
    texts = [f["text"] for f in facts if f["kind"] == "unresolved_task"]
    assert texts == [line]
    assert texts[0].endswith("retry_helper_super_long_identifier.")
    named = [f for f in facts if f["kind"] == "identifier"]
    assert any("retry_helper_super_long_identifier" in f["text"] for f in named)
    messages = [{"role": "user", "content": line}, {"role": "assistant", "content": "ok"}]
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=40)
    # The preserved sentence outweighs the summary here, so applying it is refused
    # rather than losing the fact; the original is always returned.
    assert outcome.applied is False and outcome.reason == "below_minimum_savings"
    assert outcome.messages == messages
    expected = [{**f, "turn_id": "t0"} for f in facts]
    assert outcome.audit["preserved_facts"] == expected
    assert "retry_helper_super_long_identifier." in outcome.evidence_preview[0]["content"]


def test_compaction_plan_accounts_for_summary_overhead() -> None:
    # MEDIUM-2: the delivered conversation fits the budget once eligible turns
    # are compacted, including the summary's own tokens.
    messages = [{"role": "system", "content": "System rule: never drop this."}]
    for i in range(6):
        messages.append(
            {"role": "user" if i % 2 == 0 else "assistant", "content": BIG + f" step {i}."}
        )
    messages.append({"role": "assistant", "content": "Recent tail reply. " + BIG})
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    budget = 900
    outcome = manager.manage(messages, budget_tokens=budget)
    assert outcome.applied is True and outcome.reason == "applied_summary_compaction"
    from sabiroute.context_intelligence.conversation.budget import conversation_tokens

    delivered = conversation_tokens(outcome.messages)
    assert delivered <= budget
    assert outcome.audit["tokens_after"] == delivered <= budget
    assert outcome.audit["over_budget"] is False and outcome.audit["over_budget_tokens"] == 0
    assert len(outcome.audit["compacted_turn_ids"]) > 3  # more than the source-only plan


def test_zero_eligible_over_budget_is_reported_from_returned_tokens() -> None:
    # MEDIUM residual: nothing eligible (all protected / recent tail) and over
    # budget -> explicit over-budget reason with actual returned token counts.
    messages = [
        {"role": "system", "content": "System rule."},
        {"role": "user", "content": "User question. " + BIG},
        {"role": "assistant", "content": "Answer. " + BIG},
    ]
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=3), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=50)
    assert outcome.applied is False and outcome.reason == "over_budget_no_eligible_turns"
    assert outcome.messages == messages
    assert outcome.audit["tokens_after"] == outcome.audit["tokens_before"]
    assert outcome.audit["over_budget"] is True
    assert outcome.audit["over_budget_tokens"] == outcome.audit["tokens_before"] - 50 > 0
    assert "preview_tokens_after" not in outcome.audit


def test_duplicate_only_result_still_over_budget_is_honest() -> None:
    dup = "Duplicated long question. " + BIG
    messages = [
        {"role": "system", "content": "System rule."},
        {"role": "user", "content": dup},
        {"role": "user", "content": dup},
        {"role": "assistant", "content": "Tail. " + BIG},
    ]
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=4), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=80)
    assert outcome.applied is True and outcome.reason == "applied_dedup_lossless"
    assert outcome.audit["tokens_after"] == conversation_tokens(outcome.messages)
    assert outcome.audit["over_budget"] is True
    assert outcome.audit["over_budget_tokens"] == outcome.audit["tokens_after"] - 80 > 0


def test_rejected_compaction_over_budget_tracks_returned_not_preview() -> None:
    # MEDIUM residual: preview fits the budget but compaction is refused (no
    # store) -> returned conversation is over budget; audit says so and keeps
    # the preview verdict separately.
    messages = _conversation()
    manager = ConversationContextManager(_enabled(keep_recent_turns=1))
    outcome = manager.manage(messages, budget_tokens=1000, tenant_id="t")
    assert outcome.reason == "recovery_unavailable"
    audit = outcome.audit
    assert audit["tokens_after"] == audit["tokens_before"] == conversation_tokens(outcome.messages)
    assert audit["over_budget"] is True
    assert audit["over_budget_tokens"] == audit["tokens_after"] - 1000 > 0
    assert audit["preview_tokens_after"] <= 1000
    assert audit["preview_over_budget"] is False
    assert audit["preview_over_budget_tokens"] == 0


def test_preserved_line_keeps_continuation_after_abbreviation() -> None:
    # LOW residual: an abbreviation such as "e.g." no longer splits the fact;
    # the whole matching line, beyond the 160-character extract, is preserved.
    line = (
        "TODO: "
        + ("background detail " * 12)
        + "e.g. support nested blocks and rotate staging keys."
    )
    assert len(line) > 160
    messages = [
        {"role": "system", "content": "System rule: never drop this."},
        {"role": "user", "content": line + "\n" + BIG + BIG},
        {"role": "assistant", "content": "Acknowledged.\n" + BIG},
    ]
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=700)
    assert outcome.applied is True and outcome.reason == "applied_summary_compaction"
    summary = outcome.messages[1]["content"]
    assert f"PRESERVED [unresolved_task] (t1): {line}" in summary
    assert "support nested blocks and rotate staging keys." in summary
    facts = [f for f in outcome.audit["preserved_facts"] if f["kind"] == "unresolved_task"]
    assert facts == [{"kind": "unresolved_task", "turn_id": "t1", "text": line}]


def test_unavoidable_over_budget_is_explicit_in_the_audit() -> None:
    huge_tail = "Uncompacted recent turn. " * 200
    messages = [
        {"role": "user", "content": "Old turn. " + BIG},
        {"role": "assistant", "content": huge_tail},
    ]
    manager = ConversationContextManager(
        _enabled(keep_recent_turns=1), store=_store(), tenant_id="t"
    )
    outcome = manager.manage(messages, budget_tokens=100)
    assert outcome.reason == "applied_summary_compaction"
    assert outcome.audit["over_budget"] is True
    assert outcome.audit["over_budget_tokens"] == outcome.audit["tokens_after"] - 100 > 0


def test_rejected_compaction_reports_actual_returned_counts_not_preview() -> None:
    # LOW-1: when compaction is refused, tokens_after/tokens_saved describe what
    # was returned; the preview estimate lives in its own fields.
    messages = _conversation()
    manager = ConversationContextManager(_enabled(keep_recent_turns=1))
    outcome = manager.manage(messages, budget_tokens=400, tenant_id="t")
    assert outcome.reason == "recovery_unavailable" and outcome.applied is False
    assert outcome.messages == messages
    assert outcome.audit["tokens_after"] == outcome.audit["tokens_before"]
    assert outcome.audit["tokens_saved"] == 0
    assert outcome.audit["preview_tokens_after"] < outcome.audit["tokens_before"]
    assert outcome.audit["would_save_tokens"] == (
        outcome.audit["tokens_before"] - outcome.audit["preview_tokens_after"]
    )
    assert outcome.audit["compaction_applied"] is False


def test_app_level_route_uses_configured_recovery_store_and_budgets() -> None:
    # HIGH-2: no injected manager; the route resolves settings, BudgetsConfig
    # and app.state.recovery_store (recovery.api._resolve_store).
    from types import SimpleNamespace

    store = _store()
    ci = ContextIntelligenceSettings(
        conversation_context=_enabled(keep_recent_turns=1),
        budgets=BudgetsConfig(minimum_expected_token_savings=1),
    )
    app = FastAPI()
    app.include_router(conversation_router)
    app.state.gateway = SimpleNamespace(config=SimpleNamespace(context_intelligence=ci))
    app.state.recovery_store = store
    app.dependency_overrides[require_admin_key] = lambda: "admin"
    client = TestClient(app)
    messages = _conversation()
    out = client.post(
        "/internal/context/conversation/manage",
        json={"messages": messages, "budget_tokens": 400, "tenant_id": "tenant-a"},
    ).json()
    assert out["applied"] is True and out["recovery_ref"]
    original = client.post(
        "/internal/context/conversation/original",
        json={"recovery_ref": out["recovery_ref"], "tenant_id": "tenant-a"},
    ).json()
    assert original["messages"] == messages
    status = client.get("/internal/context/conversation/status").json()
    assert status["enabled"] is True and status["audit_entries"] == 1
    assert status["savings_by_bucket"]["compression"] > 0
    # Same cached manager is reused across requests.
    second = client.post(
        "/internal/context/conversation/manage",
        json={"messages": messages, "budget_tokens": 400, "tenant_id": "tenant-a"},
    ).json()
    assert second["applied"] is True
    assert client.get("/internal/context/conversation/status").json()["audit_entries"] == 2


# --- admin routes ------------------------------------------------------------


def _client(
    manager: ConversationContextManager | None, *, override_auth: bool = True
) -> TestClient:
    app = FastAPI()
    app.include_router(conversation_router)
    if manager is not None:
        app.state.conversation_manager = manager
    if override_auth:
        app.dependency_overrides[require_admin_key] = lambda: "admin"
    return TestClient(app)


def test_conversation_routes_require_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(None, override_auth=False)
    body = {"messages": [{"role": "user", "content": "hi"}]}
    assert client.get("/internal/context/conversation/status").status_code == 503
    assert client.post("/internal/context/conversation/manage", json=body).status_code == 503
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "admin-test-key-0123456789")
    assert client.post("/internal/context/conversation/manage", json=body).status_code == 401
    wrong = {"Authorization": "Bearer wrong"}
    assert client.get("/internal/context/conversation/status", headers=wrong).status_code == 401


def test_conversation_routes_status_manage_and_original_round_trip() -> None:
    store = _store()
    manager = ConversationContextManager(_enabled(keep_recent_turns=1), store=store, tenant_id="t")
    client = _client(manager)
    status = client.get("/internal/context/conversation/status").json()
    assert status["enabled"] is True and status["provider_calls"] is False
    messages = _conversation()
    out = client.post(
        "/internal/context/conversation/manage",
        json={"messages": messages, "budget_tokens": 400, "provider": "anthropic"},
    ).json()
    assert out["applied"] is True and out["recovery_ref"]
    assert out["audit"]["compacted_turn_ids"] == ["t2", "t3", "t4"]
    original = client.post(
        "/internal/context/conversation/original",
        json={"recovery_ref": out["recovery_ref"], "tenant_id": "t"},
    ).json()
    assert original["messages"] == messages
    missing = client.post(
        "/internal/context/conversation/original",
        json={"recovery_ref": "rec_missing", "tenant_id": "t"},
    )
    assert missing.status_code == 404
