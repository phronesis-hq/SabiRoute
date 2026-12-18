"""SCIE-04 (phase 67): deterministic compression engine.

Covers the spec §9 SCIE-04 acceptance list and the phase-67 brief:
deterministic fixtures for every optimizer, JSON semantics preserved, diff
summaries labelled and never masquerading as exact diffs, exit codes / failing
test names / timestamps / identifiers preserved, and any failed validation
returning the original input. Plus property tests over generated corpora.
"""

from __future__ import annotations

import asyncio
import json
import random
from typing import Any

import pytest

from sabiroute.context_intelligence.compression import (
    ENVELOPE_KEY,
    OPTIMIZER_NAMES,
    OPTIMIZERS,
    ContentDeduplicator,
    DeterministicOptimizer,
    DiffCompactor,
    InvalidTransform,
    JsonCompactor,
    LogCompactor,
    TerminalCompactor,
    build_registry,
    descriptors,
    detect_content_type,
    format_repeated,
    render_explanation,
    restore,
    token_estimate_text,
    unchanged_explanation,
)
from sabiroute.context_intelligence.config import ContextIntelligenceSettings
from sabiroute.context_intelligence.contracts import (
    FailurePolicy,
    LossClass,
    OptimizationContext,
    OptimizationResult,
)
from sabiroute.context_intelligence.policy import select

# --- fixtures ---------------------------------------------------------------

JSON_FIXTURE = (
    '{\n  "zeta": 1,\n  "alpha": [1, null, {"nested": true, "empty": {}, "list": []}],\n'
    '  "beta": "text",\n  "gamma": 1.5\n}\n'
)

LOG_FIXTURE = "\n".join(
    [
        "2026-12-18T10:00:00Z INFO request start req=abc123",
        "connection retry failed",
        "connection retry failed",
        "connection retry failed",
        "connection retry failed",
        "2026-12-18T10:00:05Z ERROR request failed req=abc123 code=E42",
        "Traceback (most recent call last):",
        '  File "worker.py", line 42, in run',
        "    raise ValueError('bad payload')",
        "ValueError: bad payload",
        "done",
        "done",
        "done",
    ]
) + "\n"

TERMINAL_FIXTURE = (
    "$ pytest -q tests/test_feature.py\n"
    + "\n".join(f"tests/test_feature.py::test_case_{i} PASSED" for i in range(20))
    + "\n"
    + "\n".join(f"tests/test_feature.py::test_fail_{i} FAILED" for i in range(2))
    + "\nFAILED tests/test_feature.py::test_extra - AssertionError: expected 7\n"
    "=========================== short test summary info ============================\n"
    "1 failed, 20 passed in 0.42s\n"
    "exit code: 1\n"
    "stderr:\n"
    "E   AssertionError: expected 7\n"
    "E   assert 6 == 7\n"
)

DIFF_FIXTURE = (
    "diff --git a/src/app.py b/src/app.py\n"
    "index 1111111..2222222 100644\n"
    "--- a/src/app.py\n"
    "+++ b/src/app.py\n"
    "@@ -10,3 +10,4 @@ def compute(x):\n"
    "     total = 0\n"
    "+    total += x\n"
    "     return total\n"
    + "".join(f"+    line_{i} = {i}\n" for i in range(60))
)

DEDUPE_FIXTURE = json.dumps([{"id": i % 4, "kind": "item"} for i in range(40)])


def ctx(content_type: str, **metadata: Any) -> OptimizationContext:
    return OptimizationContext(
        tenant_id=None,
        request_id="req-67",
        provider=None,
        model=None,
        workload="test",
        query=None,
        token_budget=None,
        cache_sensitive=False,
        content_type=content_type,
        metadata=dict(metadata),
    )


def run(
    optimizer: DeterministicOptimizer,
    text: str,
    content_type: str,
    **kwargs: Any,
) -> OptimizationResult:
    if "recovery_ref" in kwargs:
        return optimizer.optimize_sync(ctx(content_type), text, recovery_ref=kwargs["recovery_ref"])
    return asyncio.run(optimizer.optimize(ctx(content_type), text))


# --- declaration / registry -------------------------------------------------


def test_every_optimizer_declares_deterministic_loss_class_and_budgets():
    for optimizer in OPTIMIZERS:
        descriptor = optimizer.descriptor()
        assert descriptor.deterministic is True
        assert descriptor.loss_class in {
            LossClass.LOSSLESS,
            LossClass.REVERSIBLE_LOSSY,
            LossClass.IRREVERSIBLE_LOSSY,
        }
        assert descriptor.max_execution_time_ms > 0
        assert descriptor.max_input_bytes > 0
        assert descriptor.supported_content_types
        assert descriptor.failure_policy is FailurePolicy.SKIP
        assert descriptor.version
        assert descriptor.name == optimizer.name


def test_loss_classes_match_the_phase_67_declaration():
    by_name = {d.name: d for d in descriptors()}
    for name in ("json", "logs", "terminal", "dedup"):
        assert by_name[name].loss_class is LossClass.LOSSLESS
    assert by_name["diffs"].loss_class is LossClass.REVERSIBLE_LOSSY
    assert by_name["diffs"].recovery_compatibility_version == "1.0.0"
    # The config's loss-class map agrees with the descriptors.
    for name, loss_class in OPTIMIZER_NAMES.items():
        assert by_name[name].loss_class is loss_class


def test_registry_holds_every_optimizer_and_unknown_raises():
    from sabiroute.context_intelligence.errors import OptimizerUnavailable

    registry = build_registry()
    assert registry.known_names() == frozenset(OPTIMIZER_NAMES)
    for descriptor in descriptors():
        assert registry.get(descriptor.name, descriptor.version) == descriptor
    with pytest.raises(OptimizerUnavailable):
        registry.get("json", "9.9.9")


def test_dedup_is_a_known_optimizer_name_in_config():
    settings = ContextIntelligenceSettings.model_validate(
        {"enabled": True, "mode": "safe", "optimizers": {"dedup": {}}}
    )
    assert settings.optimizers["dedup"].effective_loss_class() is LossClass.LOSSLESS


def test_config_rejects_removal_switches_on_the_lossless_json_compactor():
    with pytest.raises(ValueError):
        JsonCompactor(remove_null_fields=True)
    with pytest.raises(ValueError):
        JsonCompactor(remove_empty_fields=True)
    with pytest.raises(ValueError):
        LogCompactor(preserve_timestamps=False)
    with pytest.raises(ValueError):
        LogCompactor(preserve_error_causes=False)
    with pytest.raises(ValueError):
        TerminalCompactor(preserve_exit_code=False)
    with pytest.raises(ValueError):
        TerminalCompactor(preserve_stderr=False)
    with pytest.raises(ValueError):
        DiffCompactor(preserve_hunks=False)


# --- content type detection -------------------------------------------------


def test_detects_each_content_type_deterministically():
    assert detect_content_type(JSON_FIXTURE) == "json"
    assert detect_content_type(DEDUPE_FIXTURE) == "json"
    assert detect_content_type(LOG_FIXTURE) == "logs"
    assert detect_content_type(TERMINAL_FIXTURE) == "terminal"
    assert detect_content_type(DIFF_FIXTURE) == "diff"
    assert detect_content_type("Just an ordinary paragraph of prose.") == "natural_language"
    for text in (JSON_FIXTURE, LOG_FIXTURE, TERMINAL_FIXTURE, DIFF_FIXTURE):
        assert detect_content_type(text) == detect_content_type(text)


# --- JSON -------------------------------------------------------------------


def test_json_compactor_is_lossless_and_preserves_key_order():
    result = run(JsonCompactor(), JSON_FIXTURE, "json")
    assert result.applied is True
    assert json.loads(result.content) == json.loads(JSON_FIXTURE)
    assert list(json.loads(result.content)) == list(json.loads(JSON_FIXTURE))
    assert list(json.loads(result.content)["alpha"][2]) == ["nested", "empty", "list"]
    # null and empty fields are not removed
    assert json.loads(result.content)["alpha"][1] is None
    assert json.loads(result.content)["alpha"][2]["empty"] == {}
    assert json.loads(result.content)["alpha"][2]["list"] == []
    assert result.recovery_ref is None
    assert result.reversible is True
    assert result.metadata["loss_class"] == "lossless"
    assert "chars_after=" in result.change_explanation


def test_json_compactor_returns_original_on_non_json_and_never_expands():
    plain = "not json at all {"
    result = run(JsonCompactor(), plain, "json")
    assert result.applied is False
    assert result.content == plain
    assert result.metadata["failure"] == "validation"
    compact = '{"a":1}'
    already = run(JsonCompactor(), compact, "json")
    assert already.applied is False
    assert already.content == compact
    assert already.metadata["reason"] == "no_reduction"


def test_json_compactor_property_roundtrip_over_generated_documents():
    rng = random.Random(67)

    def value(depth: int) -> Any:
        choice = rng.randrange(7)
        if depth <= 0 or choice == 0:
            return rng.choice([None, True, False, 0, 1, -5, 2.5, "", "text", "ünï"])
        if choice <= 2:
            return [value(depth - 1) for _ in range(rng.randrange(4))]
        return {f"k{rng.randrange(1000)}": value(depth - 1) for _ in range(rng.randrange(4))}

    for _ in range(60):
        document = value(3)
        text = json.dumps(document, indent=2, ensure_ascii=False)
        result = run(JsonCompactor(), text, "json")
        # Either applied (semantically identical) or the original is returned.
        assert json.loads(result.content) == document
        assert len(result.content) <= len(text)


def test_json_compactor_rejects_semantic_change_in_validator():
    class Breaking(JsonCompactor):
        def _transform(self, context, text, *, over_budget):
            return type(super()._transform(context, text, over_budget=over_budget))(
                text='{"x":1}'
            )

    original = '{ "a": 1, "b": 2 }'
    result = run(Breaking(), original, "json")
    assert result.applied is False
    assert result.content == original
    assert result.metadata["failure"] == "validation"
    assert result.metadata["reason"] == "json_semantic_mismatch"


# --- logs -------------------------------------------------------------------


def test_log_compactor_dedupes_repeats_and_keeps_first_last_counts():
    result = run(LogCompactor(), LOG_FIXTURE, "logs")
    assert result.applied is True
    lines = result.content.splitlines()
    # first occurrence kept verbatim plus the explicit count marker
    assert lines.count("connection retry failed") == 1
    assert "[repeated 3 times; original lines 2-5]" in lines
    # the repeated 'done' run collapses with an explicit count
    assert "[repeated 2 times; original lines 11-13]" in lines


def test_log_compactor_preserves_timestamps_error_causes_and_identifiers():
    result = run(LogCompactor(), LOG_FIXTURE, "logs")
    for line in (
        "2026-12-18T10:00:00Z INFO request start req=abc123",
        "2026-12-18T10:00:05Z ERROR request failed req=abc123 code=E42",
        "Traceback (most recent call last):",
        '  File "worker.py", line 42, in run',
        "ValueError: bad payload",
    ):
        assert line in result.content.splitlines()
    assert "req=abc123" in result.content
    assert "E42" in result.content


def test_log_compactor_never_collapses_lines_differing_in_identifiers():
    text = "\n".join(
        [f"2026-12-18T10:00:0{i}Z ERROR req=req-{i} failed code=E{i}" for i in range(5)]
        + ["plain repeated"] * 4
    ) + "\n"
    result = run(LogCompactor(), text, "logs")
    for i in range(5):
        assert f"req=req-{i}" in result.content
        assert f"code=E{i}" in result.content


def test_log_compactor_detects_syslog_timestamps():
    text = "\n".join(
        ["Dec 18 10:00:00 host app[1]: started"] * 3
        + ["Dec 18 10:00:01 host app[1]: ERROR failed id=77"]
    ) + "\n"
    result = run(LogCompactor(), text, "logs")
    assert "Dec 18 10:00:01 host app[1]: ERROR failed id=77" in result.content
    assert "[repeated 2 times;" in result.content


def test_log_compactor_returns_original_when_nothing_repeats():
    text = "2026-12-18T10:00:00Z INFO a\n2026-12-18T10:00:01Z INFO b\n"
    result = run(LogCompactor(), text, "logs")
    assert result.applied is False
    assert result.content == text


# --- terminal ---------------------------------------------------------------


def test_terminal_compactor_preserves_exit_code_and_stderr_verbatim():
    result = run(TerminalCompactor(), TERMINAL_FIXTURE, "terminal")
    assert result.applied is True
    lines = result.content.splitlines()
    assert "exit code: 1" in lines
    for line in ("stderr:", "E   AssertionError: expected 7", "E   assert 6 == 7"):
        assert line in lines
    assert lines.index("stderr:") < lines.index("E   AssertionError: expected 7")
    assert result.metadata["facts"]["exit_code_lines_preserved"] == 1
    assert result.metadata["facts"]["stderr_lines_preserved"] == 3


def test_terminal_compactor_preserves_failing_test_names_and_identifiers():
    result = run(TerminalCompactor(), TERMINAL_FIXTURE, "terminal")
    for name in (
        "tests/test_feature.py::test_fail_0 FAILED",
        "tests/test_feature.py::test_fail_1 FAILED",
        "FAILED tests/test_feature.py::test_extra - AssertionError: expected 7",
    ):
        assert name in result.content.splitlines()
    # totals survive too
    assert "1 failed, 20 passed in 0.42s" in result.content.splitlines()
    # passing lines collapse to an explicit count, never the failing ones
    assert "tests/test_feature.py::test_case_0 PASSED" not in result.content
    assert "[terminal: 20 passing test lines summarised]" in result.content.splitlines()


def test_terminal_compactor_go_test_failures_keep_names_and_elapsed_time():
    text = (
        "go test ./...\n"
        "ok  \texample.com/pkg/a\t0.012s\n"
        "--- FAIL: TestCompute (0.00s)\n"
        "    compute_test.go:42: got 6 want 7\n"
        "FAIL\texample.com/pkg/b\t0.021s\n"
        "FAIL\n"
        "exit status 1\n"
    )
    result = run(TerminalCompactor(), text, "terminal")
    assert "--- FAIL: TestCompute (0.00s)" in result.content
    assert "compute_test.go:42: got 6 want 7" in result.content
    assert "FAIL\texample.com/pkg/b\t0.021s" in result.content
    assert "exit status 1" in result.content


def test_terminal_compactor_unknown_command_collapses_exact_repeats_and_keeps_exit():
    text = "bundle install\nexit status: 0\n" + "\n".join(["Fetching gem 1.2.3"] * 30) + "\n"
    result = run(TerminalCompactor(), text, "terminal")
    assert result.applied is True
    assert "exit status: 0" in result.content
    assert "Fetching gem 1.2.3" in result.content
    assert "[repeated 29 times; original lines 3-32]" in result.content


def test_terminal_compactor_returns_original_when_nothing_to_summarise():
    text = "exit code: 0\nstderr:\nE  one warning\n"
    result = run(TerminalCompactor(), text, "terminal")
    assert result.applied is False
    assert result.content == text


# --- diff -------------------------------------------------------------------


def test_diff_compactor_summary_is_labelled_and_never_masquerades_as_a_diff():
    result = run(DiffCompactor(), DIFF_FIXTURE, "diff", recovery_ref="rec-1")
    assert result.applied is True
    first = result.content.splitlines()[0]
    assert "diff summary" in first
    assert "not an exact diff" in first
    assert result.metadata["labelled_summary"] is True
    assert result.recovery_ref == "rec-1"
    assert result.recovery_object_version == "1.0.0"
    assert result.reversible is True


def test_diff_compactor_preserves_paths_hunk_headers_and_line_numbers():
    result = run(DiffCompactor(), DIFF_FIXTURE, "diff", recovery_ref="rec-1")
    assert "src/app.py" in result.content
    assert "@@ -10,3 +10,4 @@ def compute(x):" in result.content
    assert "+61 -0 lines" in result.content
    assert result.metadata["paths"] == ["src/app.py"]
    assert result.metadata["hunk_headers"] == ["@@ -10,3 +10,4 @@ def compute(x):"]


def test_diff_compactor_preserves_rename_metadata_and_multiple_files():
    text = (
        "diff --git a/old_name.py b/new_name.py\n"
        "similarity index 98%\n"
        "rename from old_name.py\n"
        "rename to new_name.py\n"
        "--- a/old_name.py\n"
        "+++ b/new_name.py\n"
        "@@ -1,2 +1,42 @@\n"
        "-a\n"
        "+b\n"
        " c\n"
        + "".join(f"+more line {i}\n" for i in range(40))
        + "diff --git a/src/other.py b/src/other.py\n"
        "--- a/src/other.py\n"
        "+++ b/src/other.py\n"
        "@@ -5,1 +5,42 @@ def f():\n"
        " x\n"
        "+y\n"
        + "".join(f"+extra {i}\n" for i in range(40))
    )
    result = run(DiffCompactor(), text, "diff", recovery_ref="rec-2")
    assert result.applied is True
    assert "new_name.py (renamed from old_name.py)" in result.content
    assert "src/other.py" in result.content
    assert "@@ -1,2 +1,42 @@" in result.content
    assert "@@ -5,1 +5,42 @@ def f():" in result.content
    assert "+82 -1 lines" in result.content


def test_diff_compactor_refuses_lossy_output_without_a_recovery_ref():
    result = asyncio.run(DiffCompactor().optimize(ctx("diff"), DIFF_FIXTURE))
    assert result.applied is False
    assert result.content == DIFF_FIXTURE
    assert result.recovery_ref is None
    assert result.metadata["failure"] == "recovery_unavailable"
    assert result.metadata["reason"] == "recovery_ref_required_for_lossy"


def test_diff_compactor_returns_original_for_non_diff_text():
    result = run(DiffCompactor(), "just some prose", "diff", recovery_ref="rec-3")
    assert result.applied is False
    assert result.content == "just some prose"
    assert result.metadata["failure"] == "validation"
    assert result.metadata["reason"] == "no_diff_files"


# --- deduplicator -----------------------------------------------------------


def test_deduplicator_is_lossless_and_restores_the_original_array_exactly():
    result = run(ContentDeduplicator(), DEDUPE_FIXTURE, "json")
    assert result.applied is True
    assert restore(result.content) == json.loads(DEDUPE_FIXTURE)
    envelope = json.loads(result.content)[ENVELOPE_KEY]
    assert envelope["original_length"] == 40
    assert envelope["unique_length"] == 4
    assert result.metadata["envelope"] == ENVELOPE_KEY
    assert result.metadata["loss_class"] == "lossless"


def test_deduplicator_dedupes_line_lists_via_the_envelope_and_restores():
    text = "line one\nline two\n" + "\n".join(["line one"] * 30) + "\n"
    result = run(ContentDeduplicator(), text, "logs")
    assert result.applied is True
    payload = json.loads(result.content)[ENVELOPE_KEY]
    rebuilt = "\n".join(payload["unique"][i] for i in payload["order"])
    if payload["trailing_newline"]:
        rebuilt += "\n"
    assert rebuilt == text
    assert restore(result.content)  # restores to the list of lines


def test_deduplicator_returns_original_when_no_duplicates_exist():
    text = '["a", "b", "c"]'
    result = run(ContentDeduplicator(), text, "json")
    assert result.applied is False
    assert result.content == text


def test_deduplicator_distinguishes_types_and_does_not_coerce():
    original = [1, 1.0, True, "1", None, None, 1] * 10
    text = json.dumps(original, separators=(",", ":"))
    result = run(ContentDeduplicator(), text, "json")
    assert result.applied is True
    assert restore(result.content) == original
    # 1, 1.0 and True are distinct values; None repeats collapse to one
    envelope = json.loads(result.content)[ENVELOPE_KEY]
    assert envelope["unique_length"] == 5


# --- shared failure semantics -----------------------------------------------


def test_failed_validation_returns_the_original_input():
    class Failing(JsonCompactor):
        def _transform(self, context, text, *, over_budget):
            raise InvalidTransform("boom", "validation failed")

    original = '{ "a": 1 }'
    result = run(Failing(), original, "json")
    assert result.applied is False
    assert result.content == original
    assert result.metadata["failure"] == "validation"
    assert result.metadata["reason"] == "boom"
    assert result.original_token_estimate == result.optimized_token_estimate


def test_exception_in_optimizer_returns_the_original_input():
    class Exploding(JsonCompactor):
        def _transform(self, context, text, *, over_budget):
            raise RuntimeError("unexpected")

    original = '{ "a": 1 }'
    result = run(Exploding(), original, "json")
    assert result.applied is False
    assert result.content == original
    assert result.metadata["failure"] == "exception"
    assert result.metadata["reason"] == "RuntimeError"


def test_input_over_the_size_budget_returns_the_original():
    optimizer = TerminalCompactor()
    big = "x" * (optimizer.max_input_bytes + 1)
    result = run(optimizer, big, "terminal")
    assert result.applied is False
    assert result.content == big
    assert result.metadata["failure"] == "budget_exceeded"
    assert result.metadata["reason"] == "max_input_bytes"


def test_execution_time_budget_overrun_returns_the_original():
    class Slow(LogCompactor):
        def _transform(self, context, text, *, over_budget):
            while not over_budget():
                pass
            raise TimeoutError("budget")

    original = LOG_FIXTURE
    context = ctx("logs", max_optimization_ms=1)
    result = Slow().optimize_sync(context, original)
    assert result.applied is False
    assert result.content == original
    assert result.metadata["failure"] in {"budget_exceeded", "exception"}
    assert result.original_token_estimate == token_estimate_text(original)


def test_unsupported_content_type_returns_the_original():
    result = run(JsonCompactor(), JSON_FIXTURE, "natural_language")
    assert result.applied is False
    assert result.content == JSON_FIXTURE
    assert result.metadata["failure"] == "unsupported"
    assert "content_type:natural_language" in result.metadata["reason"]


def test_optimizer_never_mutates_the_input_and_is_deterministic():
    inputs = [
        (JsonCompactor(), JSON_FIXTURE, "json", {}),
        (LogCompactor(), LOG_FIXTURE, "logs", {}),
        (TerminalCompactor(), TERMINAL_FIXTURE, "terminal", {}),
        (DiffCompactor(), DIFF_FIXTURE, "diff", {"recovery_ref": "rec-x"}),
        (ContentDeduplicator(), DEDUPE_FIXTURE, "json", {}),
    ]
    for optimizer, text, content_type, kwargs in inputs:
        first = run(optimizer, text, content_type, **kwargs)
        second = run(optimizer, text, content_type, **kwargs)
        # Same input, same output (deterministic contract).
        assert first.content == second.content
        assert first.applied == second.applied
        assert first.change_explanation == second.change_explanation
        assert first.metadata == second.metadata


def test_output_never_expands_even_for_garbage_inputs():
    rng = random.Random(4)
    alphabet = "{}[]\":,0123456789abc \n-+@ "
    for optimizer, content_type_key in (
        (JsonCompactor(), "json"),
        (LogCompactor(), "logs"),
        (TerminalCompactor(), "terminal"),
        (DiffCompactor(), "diff"),
        (ContentDeduplicator(), "json"),
    ):
        for _ in range(25):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 120)))
            kwargs = {"recovery_ref": "rec-prop"} if isinstance(optimizer, DiffCompactor) else {}
            result = run(optimizer, text, content_type_key, **kwargs)
            assert len(result.content) <= len(text)
            if not result.applied:
                assert result.content == text


# --- explanations -----------------------------------------------------------


def test_explanations_are_deterministic_and_carry_no_content():
    text = render_explanation(
        "json", "1.0.0", (("chars_before", 10), ("chars_after", 8)), notes=("lossless",)
    )
    assert text == "json@1.0.0; chars_before=10; chars_after=8; lossless"
    assert unchanged_explanation("logs", "1.0.0", "no_reduction").startswith(
        "logs@1.0.0; unchanged"
    )
    marker = format_repeated(5, 2, 7)
    assert marker == "[repeated 5 times; original lines 2-7]"
    for optimizer, fixture, content_type in (
        (JsonCompactor(), JSON_FIXTURE, "json"),
        (LogCompactor(), LOG_FIXTURE, "logs"),
        (TerminalCompactor(), TERMINAL_FIXTURE, "terminal"),
    ):
        result = run(optimizer, fixture, content_type)
        # The explanation never embeds any content fragment.
        assert "connection retry failed" not in (result.change_explanation or "")
        assert "test_feature" not in (result.change_explanation or "")
        assert result.change_explanation


# --- policy integration -----------------------------------------------------


def test_policy_select_accepts_the_phase_67_descriptors():
    settings = ContextIntelligenceSettings.model_validate(
        {
            "enabled": True,
            "mode": "balanced",
            "optimizers": {"json": {}, "logs": {}, "terminal": {}, "diffs": {}, "dedup": {}},
        }
    )
    decision = select(settings, ctx("json"), descriptors())
    names = {d.name for d in decision.lossless_stack}
    assert "json" in names
    # lossless optimizers stack when non-conflicting; diff stays out of the stack
    assert "diffs" not in names


# --- review-r1 regression tests (PR #289, 2026-12-18) -----------------------

def test_non_string_input_is_returned_unchanged_by_every_optimizer():
    pairs: list[tuple[DeterministicOptimizer, str]] = [
        (JsonCompactor(), "json"),
        (LogCompactor(), "logs"),
        (TerminalCompactor(), "terminal"),
        (DiffCompactor(), "diff"),
        (ContentDeduplicator(), "json"),
    ]
    for optimizer, content_type in pairs:
        for payload in ({"a": 1}, [1, 2, 3], None, b"raw bytes", 42):
            if isinstance(optimizer, DiffCompactor):
                result = optimizer.optimize_sync(
                    ctx(content_type), payload, recovery_ref="rec-ns"
                )
            else:
                result = optimizer.optimize_sync(ctx(content_type), payload)
            assert result.applied is False
            assert result.content is payload
            assert type(result.content) is type(payload)
            assert result.metadata["failure"] == "unsupported"
            assert result.metadata["reason"] == "content_not_text"


def test_terminal_compactor_never_treats_ordinary_status_words_as_passing_tests():
    text = (
        "$ deploy service\n"
        + "".join("job_id=abc123 finished\n" for _ in range(10))
        + "".join("status: ok\n" for _ in range(5))
        + "ready=false\n"
        + "phase completed\n"
        + "exit code: 0\n"
    )
    result = run(TerminalCompactor(), text, "terminal")
    assert result.applied is True
    lines = result.content.splitlines()
    assert "passing test lines summarised" not in result.content
    for line in (
        "$ deploy service",
        "job_id=abc123 finished",
        "status: ok",
        "ready=false",
        "phase completed",
        "exit code: 0",
    ):
        assert line in lines
    assert result.metadata["facts"]["passing_lines_summarised"] == 0
    # The repeated runs collapse only by exact-repeat marker, keeping the line.
    assert lines.count("job_id=abc123 finished") == 1
    assert "[repeated 9 times; original lines 2-11]" in lines


def test_terminal_compactor_preserves_repeated_2gt_stderr_lines_verbatim():
    text = (
        "$ run build\n"
        + "".join("2> ERROR detail id=abc\n" for _ in range(10))
        + "exit code: 1\n"
    )
    result = run(TerminalCompactor(), text, "terminal")
    lines = result.content.splitlines()
    assert lines.count("2> ERROR detail id=abc") == 10
    assert "[repeated" not in result.content
    assert "exit code: 1" in lines


def test_terminal_compactor_preserves_repeated_go_failing_test_lines():
    text = (
        "$ go test ./...\n"
        + "".join("--- FAIL: TestCompute (0.00s)\n" for _ in range(10))
        + "--- FAIL: TestOther (0.01s)\n"
        + "    compute_test.go:14: expected 4, got 5\n"
        + "FAIL\n"
        + "FAIL\texample.com/pkg\t0.012s\n"
    )
    result = run(TerminalCompactor(), text, "terminal")
    lines = result.content.splitlines()
    assert "[repeated" not in result.content
    assert lines.count("--- FAIL: TestCompute (0.00s)") == 10
    assert "--- FAIL: TestOther (0.01s)" in lines
    assert "    compute_test.go:14: expected 4, got 5" in lines
    # Every failing line is protected, so nothing collapses: content is unchanged.
    assert result.content == text


def test_diff_compactor_counts_bare_multi_file_unified_diff():
    one = "--- a/one.py\n+++ b/one.py\n@@ -0,0 +1,100 @@\n" + "".join(
        f"+a{i}\n" for i in range(100)
    )
    two = "--- a/two.py\n+++ b/two.py\n@@ -0,0 +1,100 @@\n" + "".join(
        f"+b{i}\n" for i in range(100)
    )
    result = run(DiffCompactor(), one + two, "diff", recovery_ref="rec-multi")
    assert result.applied is True
    assert result.metadata["paths"] == ["one.py", "two.py"]
    assert result.metadata["hunk_headers"] == ["@@ -0,0 +1,100 @@", "@@ -0,0 +1,100 @@"]
    assert "one.py: +100 -0 lines" in result.content
    assert "two.py: +100 -0 lines" in result.content
    assert "2 file(s)" in result.content
    assert "+200 -0 lines" in result.content


def test_diff_compactor_counts_body_lines_starting_with_plus_plus():
    added = [f"+x{i} = {i}" for i in range(100)]
    added.insert(10, "+++ literal plus content")
    added.insert(20, "+++ another literal plus content")
    text = (
        "--- a/app.py\n+++ b/app.py\n@@ -1,1 +1,102 @@\n"
        "-old_only\n"
        + "".join(line + "\n" for line in added)
    )
    result = run(DiffCompactor(), text, "diff", recovery_ref="rec-plus")
    assert result.applied is True
    assert result.metadata["paths"] == ["app.py"]
    assert result.metadata["hunk_headers"] == ["@@ -1,1 +1,102 @@"]
    assert "app.py: +102 -1 lines" in result.content
    assert "+102 -1 lines" in result.content


def test_diff_compactor_counts_deleted_lines_starting_with_minus_minus():
    deleted = "".join(f"--- flag{i} = True\n" for i in range(19))
    text = (
        "--- a/flag.py\n+++ b/flag.py\n@@ -1,20 +1,1 @@\n"
        + deleted
        + " keep\n"
    )
    result = run(DiffCompactor(), text, "diff", recovery_ref="rec-minus")
    assert result.applied is True
    assert result.metadata["paths"] == ["flag.py"]
    assert "flag.py: +0 -19 lines" in result.content


def test_log_compactor_preserves_recursive_traceback_frames_verbatim():
    frame = '  File "worker.py", line 42, in run'
    text = (
        "2026-12-18T10:00:00 ERROR request failed id=abc\n"
        "Traceback (most recent call last):\n"
        + "".join(frame + "\n" for _ in range(10))
        + "ValueError: boom\n"
    )
    result = run(LogCompactor(), text, "logs")
    assert "[repeated" not in result.content
    lines = result.content.splitlines()
    assert lines.count(frame) == 10
    assert lines[-1] == "ValueError: boom"
