#!/usr/bin/env python3
"""
SabiRoute live monitor.

Stdlib only. No dependencies, no build step, runs on the project venv or system python3.

Everything it shows is read from disk and from git/rig on every tick -- nothing is cached
in memory across restarts and nothing is invented. If a source is unreachable the field
goes null and the UI shows it as unavailable rather than as zero.

    python3 tools/monitor/server.py            # http://localhost:8899
    MONITOR_PORT=9000 python3 .../server.py    # different port
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Paths are derived from this file so the monitor runs from any checkout.
# Each can be overridden for a packaged or side-by-side install.
REPO = os.environ.get("SABIROUTE_REPO") or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
# Optional side checkout. Absent is fine -- _wt() falls back to REPO.
WORKTREE = os.environ.get("SABIROUTE_MONITOR_WORKTREE") or os.path.join(
    os.path.expanduser("~"), ".sabiroute-pr"
)
# The branch being tracked. This is the authoritative development branch; the
# replay branch and its worktree were retired 2026-11-27.
BRANCH = "feat/sabiroute-routing-foundation"
RIG = "factory"
LOG = os.environ.get("SABIROUTE_MONITOR_LOG") or os.path.join(
    REPO, "tools", "monitor", "pr-replay.log"
)
QITEM = "qitem-chefp-replay-20261127"
TOTAL = 43

# Phase roadmap 00-48. Static by design: a phase status changes only when the
# owning document changes (README.md for 00-20, docs/planning/PHASE_MAP.md for
# 21-48), and the UI labels the whole block with PHASE_AS_OF. Nothing here is
# inferred from the replay log.
PHASE_SOURCE = "README.md d11db13 + docs/planning/PHASE_MAP.md"
PHASE_AS_OF = "2026-12-03"
PHASES = [
    ("00", "Architecture and environment", "Complete", "typed config, app factory"),
    ("01", "Basic LiteLLM gateway", "Complete", "streaming and non-streaming live; fallback tested only"),
    ("02", "Provider expansion", "In progress", "3 of 14 aliases have runtime evidence"),
    ("03", "Model registry", "Complete", "config/config.yaml is the runtime catalog"),
    ("04", "Virtual models / policies", "Complete", "six route policies validated at startup"),
    ("05", "Fallback engine", "Implemented", "unit-tested; no live failure injection"),
    ("06", "Health monitoring", "Complete", "passive cooldown live-verified 2026-11-27"),
    ("07", "Observability", "Implemented", "wired to gateway state and admin endpoints"),
    ("08", "PostgreSQL", "Complete", "PostgresApiKeyStore exercised live"),
    ("09", "Authentication and API keys", "Complete", "client/admin boundary exercised live"),
    ("10", "Budgets and rate limits", "Implemented", "live rejection paths not exercised"),
    ("11", "Capability-aware routing", "Implemented", "capability evidence missing for most deployments"),
    ("12", "Measured deterministic scoring", "Implemented", "deterministic-v1 live; benchmark synthetic"),
    ("13", "ML-assisted routing", "In progress", "13.1 committed; 13.3 blocked, training not authorized"),
    ("14", "Benchmarking", "Planned", "compare against the unchanged deterministic baseline"),
    ("15", "Admin dashboard", "In progress", "D-08 orders it now; assets and endpoints in tree"),
    ("16", "Private remote access / Tailscale", "Planned", ""),
    ("17", "Security hardening", "Planned", "baseline controls maintained"),
    ("18", "Testing and regression", "Planned", "tests required throughout earlier phases"),
    ("19", "CI/CD", "Implemented", "local execution verified; hosted run unverified"),
    ("20", "Production architecture", "Planned", ""),
    ("21", "Supply-chain and CI hygiene", "Blocked", "S0 dispatched; waiting on Slice-0 inputs"),
    ("22", "Protocol discovery", "In progress", "D1 dispatched; recovery row says stalled"),
    ("23", "Capability evidence + route-decision record", "Proposed", "FS-002 written, Proposed"),
    ("24", "Cost provenance and budget reconciliation", "Proposed", "FS-003 written; blocked on 23"),
    ("25", "Failure drills and circuit-breaker state", "Proposed", "FS-004 written; blocked on 23"),
    ("26", "Agent-protocol compatibility", "Proposed", "FS-001 signed 2026-12-02, condition: re-estimate"),
    ("27", "Config-as-code policies and setup CLI", "Proposed", "FS-005 to write"),
    ("28", "Prompt-cache passthrough + OpenTelemetry", "Proposed", "FS-001 M5"),
    ("29", "Harness discovery", "Proposed", "read-only spike; prompt written"),
    ("30", "SabiCrew: harness manifest v1", "Proposed", "FS-007 H0/H1/H4; approvals unsigned"),
    ("31", "SabiCrew: seats", "Proposed", "FS-007 H2/H3/H5; approvals unsigned"),
    ("32", "SabiCrew: Claude Code and Codex manifests", "Proposed", "FS-007 H6"),
    ("33", "Memory trust boundary", "Proposed", "ADR-001 signed 2026-12-02; FS-006 to write"),
    ("34", "Memory lifecycle controls", "Proposed", "FS-006 to write"),
    ("35", "Opt-in cross-client memory MVP", "Proposed", "FS-006"),
    ("36", "SabiCrew: seat supervisor", "Deferred", "FS-008 outline"),
    ("37", "SabiCrew: team spec and shared memory", "Deferred", "FS-008 outline"),
    ("38", "SabiCrew: OpenRig interop", "Deferred", "FS-008 outline"),
    ("39", "SabiCrew: community registry", "Deferred", "later FS"),
    ("40", "Tool-call firewall (MCP proxy)", "Deferred", "later ADR"),
    ("41", "Local-model fallback", "Deferred", "later FS"),
    ("42", "Outcome capture API", "Deferred", "later FS"),
    ("43", "Shadow evaluation (synthetic only)", "Deferred", "later FS"),
    ("44", "Durable offline queue", "Deferred", "later FS"),
    ("45", "SabiCrew: seat messaging and queues", "Deferred", "later ADR"),
    ("46", "SabiCrew: seat TUI or dashboard", "Deferred", "later"),
    ("47", "SabiCrew: sandboxed execution platforms", "Deferred", "later ADR"),
    ("48", "SabiCrew: remote hosts for seats", "Deferred", "later ADR"),
]

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("MONITOR_PORT", "8899"))

_cache = {}


def run(cmd, timeout=8, cwd=None):
    """Run a command, never raise, never hang the tick."""
    try:
        r = subprocess.run(
            cmd, shell=isinstance(cmd, str), cwd=cwd,
            capture_output=True, text=True, timeout=timeout,
        )
        return r.stdout.strip()
    except Exception:
        return ""


def cached(key, ttl, fn):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        val = fn()
    except Exception as exc:  # a broken source must not kill the tick
        val = {"error": str(exc)[:200]}
    _cache[key] = (now, val)
    return val


def _wt():
    return WORKTREE if os.path.isdir(WORKTREE) else REPO


def git_info():
    def f():
        wt = _wt()
        ahead = run(["git", "-C", wt, "rev-list", "--count", "origin/main..HEAD"])
        head = run(["git", "-C", wt, "rev-parse", "--short", "HEAD"])
        subject = run(["git", "-C", wt, "log", "-1", "--format=%s"])
        remote = run(["git", "-C", wt, "ls-remote", "origin", "refs/heads/" + BRANCH])
        main = run(["git", "-C", wt, "ls-remote", "origin", "main"])
        # unpushed = committed locally but not yet on the remote branch
        unpushed = run(["git", "-C", wt, "rev-list", "--count",
                        "origin/%s..HEAD" % BRANCH]) if remote else ""
        recent = run(["git", "-C", wt, "log", "--format=%h\x1f%s",
                      "-60", "origin/main..HEAD"])
        commits = []
        for line in recent.splitlines():
            if "\x1f" in line:
                sha, subj = line.split("\x1f", 1)
                commits.append({"sha": sha, "subject": subj})
        return {
            "ahead": int(ahead) if ahead.isdigit() else None,
            "head": head or None,
            "subject": subject or None,
            "remote_tip": (remote.split()[0][:8] if remote else None),
            "main_tip": (main.split()[0][:8] if main else None),
            "unpushed": int(unpushed) if unpushed.isdigit() else None,
            "commits": commits,
            "on_main": bool(remote and main and remote.split()[0] == main.split()[0]),
        }
    return cached("git", 5, f)


def seats():
    def f():
        out = run(["rig", "ps", "--nodes", "--rig", RIG], timeout=12)
        rows = []
        for line in out.splitlines():
            p = line.split()
            if len(p) >= 4 and p[0] == RIG and "@" in p[1]:
                rows.append({
                    "session": p[1],
                    "lifecycle": p[2],
                    "activity": p[3],
                    "work": p[4] if len(p) > 4 else "",
                })
        return rows
    return cached("seats", 8, f)


def queue():
    def f():
        out = run(["rig", "queue", "show", QITEM], timeout=12)
        if not out:
            return {"state": None, "summary": None}
        d = json.loads(out)
        q = d.get("item", d)
        return {
            "state": q.get("state"),
            "summary": q.get("summary"),
            "destination": q.get("destination"),
            "blocked_on": q.get("blockedOn"),
        }
    return cached("queue", 8, f)


ENTRY = re.compile(r"^(\d\d:\d\d:\d\d)\s+(\d+)/(\d+)\s+([0-9a-f]{7,})\s+(.*)$")
STOPL = re.compile(r"^(\d\d:\d\d:\d\d)\s+STOP\s+(.*)$")


def replay_log():
    try:
        with open(LOG, "r", errors="replace") as fh:
            lines = [l.rstrip() for l in fh if l.strip()]
    except Exception:
        return {"lines": [], "entries": [], "done": 0, "stopped": None,
                "missing": True, "total_lines": 0}

    entries = []
    stopped = None
    for l in lines:
        m = ENTRY.match(l)
        if m:
            entries.append({
                "at": m.group(1), "n": int(m.group(2)), "total": int(m.group(3)),
                "sha": m.group(4), "detail": m.group(5),
            })
            continue
        s = STOPL.match(l)
        if s and stopped is None:
            stopped = {"at": s.group(1), "what": s.group(2)}
    if stopped is None:
        for l in reversed(lines):
            if "STOP" in l.upper():
                stopped = {"at": "", "what": l}
                break

    return {
        "lines": lines[-16:],
        "entries": entries,
        "done": len(entries),
        "stopped": stopped,
        "missing": False,
        "total_lines": len(lines),
    }


def gates():
    info = replay_log()
    last = info["entries"][-1] if info["entries"] else None
    if last is None:
        return {"last_line": None, "green": False, "deferred": False}
    return {
        "last_line": "%d/%d %s %s" % (last["n"], last["total"], last["sha"], last["detail"]),
        "green": "green" in last["detail"],
        "deferred": "deferred" in last["detail"],
    }


# --- per-phase progress ----------------------------------------------------
#
# percent = verified_checks / defined_checks, recomputed from the tree on every
# tick. This is a verified-signal checklist, NOT measured completion: it counts
# artefacts that exist, tests that are present and docs that have real content.
# A phase with no defensible checklist reports percent=None and the UI shows a
# dash -- an invented number would be worse than no number.
#
# Check spec shapes, all resolved against the worktree root:
#   (label, "file", relpath)          file exists and is non-empty
#   (label, "glob", pattern, need)    at least `need` paths match
#   (label, "grep", relpath, needle)  needle appears in the file
#   (label, "doc", relpath)           doc exists with real content (>=200 chars)
CHECKLIST_LABEL = "verified-signal checklist, not measured completion"
PROGRESS_TTL = 5

PHASE_CHECKS = {
    "00": [
        ("app entrypoint", "lines", "src/sabiroute/main.py", 20),
        ("gateway", "lines", "src/sabiroute/gateway.py", 20),
        ("config loader", "lines", "src/sabiroute/config/loader.py", 30),
        ("config validator", "lines", "src/sabiroute/config/validation.py", 20),
        ("declared config", "file", "config/config.yaml"),
    ],
    "01": [
        ("completions endpoint", "lines", "src/sabiroute/api/completions.py", 40),
        ("route wired", "count", "src/sabiroute/api/completions.py", r"@router\.(post|get)", 1),
        ("litellm client", "lines", "src/sabiroute/providers/litellm_client.py", 40),
        ("streaming supported", "grep", "src/sabiroute/api/completions.py", "stream"),
        ("completions tests", "glob", "tests/test_completions*.py", 2),
    ],
    "02": [
        ("provider registry", "lines", "src/sabiroute/providers/registry.py", 30),
        ("deployment matrix documented", "count", "docs/capabilities.md", r"\| `sabiroute-", 10),
        ("registry tests", "glob", "tests/test_registry*.py", 1),
    ],
    "03": [
        ("declared models", "glob", "config/models/*.yaml", 3),
        ("config validator", "lines", "src/sabiroute/config/validation.py", 20),
        ("validation-rule tests", "glob", "tests/test_config_validation_rules*.py", 1),
    ],
    "04": [
        ("policy engine", "lines", "src/sabiroute/routing/policies.py", 40),
        ("policy configs", "glob", "config/policies/*.yaml", 1),
        ("route configs", "glob", "config/routes/*", 1),
        ("policy tests", "glob", "tests/test_policies*.py", 2),
    ],
    "05": [
        ("failure-injection doc", "doc", "docs/controlled-failure-injection.md", 500),
        ("fallback path wired", "grep", "src/sabiroute/api/completions.py", "fallback"),
        ("fallback-injection tests", "glob", "tests/test_fallback_injection*.py", 1),
    ],
    "06": [
        ("health module", "lines", "src/sabiroute/routing/health.py", 30),
        ("health tests", "glob", "tests/test_health*.py", 2),
        ("phase06 evidence", "file", "artifacts/phase06-live-reverify-20261127.md"),
    ],
    "07": [
        ("latency tracker", "lines", "src/sabiroute/monitoring/latency.py", 30),
        ("error recorder", "file", "src/sabiroute/monitoring/errors.py"),
        ("metrics", "file", "src/sabiroute/monitoring/metrics.py"),
        ("usage aggregation", "file", "src/sabiroute/monitoring/usage.py"),
        ("usage series", "file", "src/sabiroute/monitoring/usage_series.py"),
        ("latency tests", "glob", "tests/test_latency_tracker*.py", 1),
        ("usage-series tests", "glob", "tests/test_usage_series*.py", 1),
    ],
    "08": [
        ("store", "lines", "src/sabiroute/security/store.py", 40),
        ("store executor", "lines", "src/sabiroute/security/store_executor.py", 30),
        ("migration entrypoint", "lines", "src/sabiroute/migrate.py", 20),
        ("migration tests", "glob", "tests/test_store_migrations*.py", 1),
        ("postgres verifier", "file", "scripts/verify_postgres.py"),
    ],
    "09": [
        ("auth module", "lines", "src/sabiroute/security/auth.py", 30),
        ("key management", "lines", "src/sabiroute/security/keys.py", 30),
        ("bearer auth wired", "grep", "src/sabiroute/security/auth.py", "HTTPBearer"),
        ("api-key tests", "glob", "tests/test_api_key_validation*.py", 1),
        ("auth-dependency tests", "glob", "tests/test_auth_dependencies*.py", 1),
        ("security doc", "doc", "docs/security.md", 2000),
    ],
    "10": [
        ("budgets", "lines", "src/sabiroute/security/budgets.py", 30),
        ("rate limiting", "lines", "src/sabiroute/security/rate_limit.py", 30),
        ("quotas", "lines", "src/sabiroute/quotas.py", 20),
        ("rate-limit tests", "glob", "tests/test_rate_limit*.py", 1),
        ("phase10 verifier", "file", "scripts/verify_phase10.py"),
    ],
    "11": [
        ("capability matching", "lines", "src/sabiroute/capabilities.py", 30),
        ("router", "lines", "src/sabiroute/routing/router.py", 40),
        ("capability tests", "glob", "tests/test_capabilities*.py", 1),
        ("router tests", "glob", "tests/test_router*.py", 1),
    ],
    "12": [
        ("scoring engine", "lines", "src/sabiroute/routing/scoring.py", 80),
        ("scoring tests", "glob", "tests/test_scoring*.py", 2),
        ("scoring doc", "doc", "docs/routing-scoring.md", 3000),
        ("routing benchmark", "lines", "scripts/benchmark_routing.py", 50),
    ],
    "13": [
        ("dataset core", "lines", "src/sabiroute/intelligence/dataset.py", 200),
        # R-DB-01. These three used to be counted by file existence, so a
        # zero-byte placeholder read as phase progress. They are deliberate
        # placeholders (CLAUDE.md section 12) that now refuse imports
        # loudly; the probe counts the guard, not the file.
        ("classifier (13.2)", "count", "src/sabiroute/intelligence/classifier.py", r"^PHASE = ", 1),
        ("scorer (13.2)", "count", "src/sabiroute/intelligence/scorer.py", r"^PHASE = ", 1),
        ("selector (13.2)", "count", "src/sabiroute/intelligence/selector.py", r"^PHASE = ", 1),
        ("data-foundation doc", "doc", "docs/phase13-data-foundation.md", 1000),
        ("observation spec", "doc", "docs/phase13-natural-observation-v0.1.md", 1000),
        ("dataset tests", "glob", "tests/test_dataset*.py", 3),
    ],
    "14": [
        ("benchmark harness", "lines", "scripts/benchmark.py", 50),
        ("routing benchmark", "lines", "scripts/benchmark_routing.py", 50),
        ("measured results table", "count", "docs/routing-scoring.md", r"^\|", 3),
    ],
    "15": [
        ("dashboard markup", "lines", "web/dashboard/index.html", 50),
        ("dashboard client", "lines", "web/dashboard/dashboard.js", 100),
        ("dashboard styles", "lines", "web/dashboard/styles.css", 50),
        ("analytics tests", "glob", "tests/test_admin_usage_analytics*.py", 1),
        ("admin endpoints", "count", "src/sabiroute/api/admin.py", r"@router\.", 3),
    ],
    "17": [
        ("redaction module", "lines", "src/sabiroute/security/redaction.py", 30),
        ("security tests", "glob", "tests/test_security*.py", 1),
        ("secret-leakage tests", "glob", "tests/test_r3_secret_leakage*.py", 1),
        ("security doc", "doc", "docs/security.md", 2000),
    ],
    "18": [
        ("testing-evidence doc", "doc", "docs/phase18-testing-evidence.md", 1000),
        ("test suite breadth", "glob", "tests/test_*.py", 50),
        ("conftest fixtures", "lines", "tests/conftest.py", 20),
    ],
    "19": [
        ("CI workflow", "file", ".github/workflows/ci.yml"),
        ("pytest in CI", "grep", ".github/workflows/ci.yml", "pytest"),
        ("ruff in CI", "grep", ".github/workflows/ci.yml", "ruff"),
        ("mypy in CI", "grep", ".github/workflows/ci.yml", "mypy"),
    ],
    "20": [
        ("compose file", "lines", "docker-compose.yml", 10),
        ("Dockerfile", "lines", "Dockerfile", 5),
        ("deployment doc", "doc", "docs/deployment.md", 1000),
    ],
    # 16 and 21-48 deliberately have no checklist.
    #
    # 21-48 are proposed/deferred: they have no committed implementation scope,
    # so "the planning doc exists" is not progress toward the phase and scoring
    # it 1/1 = 100% would paint unstarted work green. They report percent=None
    # and the UI shows a dash. 16 has no defensible artefact set either.
}

# --- test execution --------------------------------------------------------
#
# The suite is the one signal that can prove a phase is *not* merely present but
# working. It runs in a background daemon thread on a long TTL, so a tick never
# blocks on it. Until a run lands, test checks report ok=None and are excluded
# from the denominator -- a pending run must not be scored as a pass or a fail.
TEST_TTL = 180
TEST_TIMEOUT = 300
_test_state = {"snapshot": None, "thread": None, "lock": threading.Lock()}


def _phase_file_of(classname, root):
    """junitxml gives classname (tests.test_x[.Cls]) but no file; derive it."""
    parts = [p for p in (classname or "").split(".") if p]
    for i in range(len(parts), 0, -1):
        cand = "/".join(parts[:i]) + ".py"
        if os.path.isfile(os.path.join(root, cand)):
            return cand
    return ""


def _run_tests():
    """Run the suite once, parse junitxml. Never raises."""
    root = _wt()
    xml_path = os.path.join(tempfile.gettempdir(), "sabiroute-monitor-junit.xml")
    argv = [sys.executable, "-m", "pytest", "tests", "-q", "--no-header",
            "--tb=no", "-p", "no:cacheprovider", "-o", "addopts=",
            "--junitxml=" + xml_path]
    started = time.time()
    try:
        proc = subprocess.run(argv, cwd=root, capture_output=True, timeout=TEST_TIMEOUT)
        rc = proc.returncode
    except Exception as exc:
        return {"ok": False, "reason": "pytest did not run (%s)" % str(exc)[:100],
                "files": {}, "counts": {}, "finished_at": time.time(), "duration": 0}
    files = {}
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    try:
        with open(xml_path, "rb") as fh:
            blob = fh.read()
        # This XML is written by our own pytest run, not an untrusted peer, and
        # server.py stays stdlib-only (defusedxml is not a dependency). Refuse a
        # DTD outright so entity-expansion tricks stay impossible regardless.
        if b"<!DOCTYPE" in blob or b"<!ENTITY" in blob:
            raise ValueError("refusing XML containing a DTD")
        for case in ET.fromstring(blob).iter("testcase"):
            rel = _phase_file_of(case.get("classname"), root)
            if not rel:
                continue
            if case.find("failure") is not None or case.find("error") is not None:
                files[rel] = "failed"
                counts["failed"] += 1
            elif case.find("skipped") is not None:
                files.setdefault(rel, "skipped")
                counts["skipped"] += 1
            else:
                files.setdefault(rel, "passed")
                counts["passed"] += 1
    except Exception as exc:
        return {"ok": False, "reason": "junit parse failed (%s)" % str(exc)[:100],
                "files": {}, "counts": {}, "finished_at": time.time(), "duration": 0}
    if not files:
        return {"ok": False, "reason": "test run produced no parseable results",
                "files": {}, "counts": counts, "finished_at": time.time(), "duration": 0}
    return {"ok": True, "reason": "", "files": files, "counts": counts, "exit": rc,
            "finished_at": time.time(), "duration": round(time.time() - started, 1)}


def _test_loop():
    while True:
        snap = _test_state["snapshot"]
        if snap is None or (time.time() - snap["finished_at"]) >= TEST_TTL:
            result = _run_tests()
            with _test_state["lock"]:
                _test_state["snapshot"] = result
        time.sleep(min(15, TEST_TTL // 4) or 1)


def _ensure_test_thread():
    with _test_state["lock"]:
        th = _test_state["thread"]
        if th is not None and th.is_alive():
            return
        th = threading.Thread(target=_test_loop, name="monitor-tests", daemon=True)
        _test_state["thread"] = th
    th.start()


def test_summary():
    """Public view of the latest run, for the API payload."""
    snap = _test_state["snapshot"]
    if not snap:
        return {"available": False, "reason": "first run pending"}
    return {"available": bool(snap.get("ok")), "reason": snap.get("reason", ""),
            "counts": snap.get("counts") or {}, "duration": snap.get("duration"),
            "ttl": TEST_TTL, "url": "pytest tests"}


_text_cache = {}


def _file_text(rel, limit=400000):
    """Read a repo file, cached on (path, mtime, size). '' when unreadable."""
    path = os.path.join(_wt(), rel)
    try:
        st = os.stat(path)
    except OSError:
        return ""
    key = (st.st_mtime_ns, st.st_size)
    hit = _text_cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            txt = fh.read(limit)
    except OSError:
        txt = ""
    _text_cache[path] = (key, txt)
    return txt


def _eval_check(spec):
    """Evaluate one checklist item. Returns (label, ok, evidence)."""
    label, kind = spec[0], spec[1]
    args = spec[2:]
    root = _wt()
    try:
        if kind == "file":
            ok = os.path.getsize(os.path.join(root, args[0])) > 0
            return label, ok, args[0]
        if kind == "glob":
            pattern, need = args[0], args[1]
            n = len(glob.glob(os.path.join(root, pattern)))
            return label, n >= need, "%d/%d %s" % (n, need, pattern)
        if kind == "grep":
            path, needle = args[0], args[1]
            return label, needle in _file_text(path), args[0]
        if kind == "lines":
            # substance, not existence: a 3-line stub is not a delivered module
            path, need = args[0], args[1]
            txt = _file_text(path)
            n = txt.count("\n") + (1 if txt and not txt.endswith("\n") else 0)
            return label, n >= need, "%d/%d lines" % (n, need)
        if kind == "count":
            # repeated evidence: N deployment rows, N route decorators, N hits
            path, pat, need = args[0], args[1], args[2]
            n = len(re.findall(pat, _file_text(path), re.M))
            return label, n >= need, "%d/%d x %s" % (n, need, pat)
        if kind == "doc":
            path = args[0]
            need = args[1] if len(args) > 1 else 200
            n = len(_file_text(path))
            return label, n >= need, "%d/%d chars" % (n, need)
        if kind == "tests":
            patterns = args[0] if isinstance(args[0], (list, tuple)) else [args[0]]
            snap = _test_state["snapshot"]
            if not snap or not snap.get("ok"):
                return label, None, ("pending" if not snap else snap.get("reason", "unavailable"))[:70]
            matched = set()
            for pat in patterns:
                for hit in glob.glob(os.path.join(root, pat)):
                    matched.add(os.path.relpath(hit, root).replace(os.sep, "/"))
            tallies = {"passed": 0, "failed": 0, "skipped": 0}
            for rel in matched:
                state = snap["files"].get(rel)
                if state:
                    tallies[state] = tallies.get(state, 0) + 1
            if sum(tallies.values()) == 0:
                return label, False, "no tests collected in %s" % ",".join(patterns)
            if tallies["passed"] == 0:
                # skips are absence of failure, NOT evidence of working
                if tallies["skipped"]:
                    return label, None, "only %d skipped, nothing ran" % tallies["skipped"]
                return label, False, "all %d failed" % tallies["failed"]
            ev = "%d passed" % tallies["passed"]
            if tallies["failed"]:
                ev = "%d FAILED, %s" % (tallies["failed"], ev)
            if tallies["skipped"]:
                ev += ", %d skipped" % tallies["skipped"]
            return label, tallies["failed"] == 0, ev
    except Exception as exc:  # a broken check must not kill the tick
        return label, False, str(exc)[:80]
    return label, False, "unknown check kind"


# Phase -> its test-file globs. A phase's own tests must pass for it to score
# full, so a regression immediately reads as a partial ring.
PHASE_TESTS = {
    "01": ["tests/test_completions*.py"],
    "02": ["tests/test_registry*.py"],
    "03": ["tests/test_config_validation_rules*.py"],
    "04": ["tests/test_policies*.py"],
    "05": ["tests/test_fallback_injection*.py"],
    "06": ["tests/test_health*.py"],
    "07": ["tests/test_latency_tracker*.py", "tests/test_usage_series*.py"],
    "08": ["tests/test_store_migrations*.py"],
    "09": ["tests/test_api_key_validation*.py", "tests/test_auth_dependencies*.py"],
    "10": ["tests/test_rate_limit*.py"],
    "11": ["tests/test_capabilities*.py", "tests/test_router*.py"],
    "12": ["tests/test_scoring*.py"],
    "13": ["tests/test_dataset*.py"],
    "15": ["tests/test_admin_usage_analytics*.py"],
    "17": ["tests/test_security*.py", "tests/test_r3_secret_leakage*.py"],
    "18": ["tests/test_*.py"],
}


def progress_of(pid):
    """Percent + itemised evidence for one phase. percent=None means no checklist.

    An item whose ok is None is *undetermined* (e.g. the test run is pending):
    it is excluded from both numerator and denominator, so an unresolved signal
    can never be silently scored as a pass or a failure.
    """
    specs = list(PHASE_CHECKS.get(pid) or [])
    globs = PHASE_TESTS.get(pid)
    if globs:
        specs.append(("phase tests green", "tests", globs))
    items = []
    for spec in specs:
        label, ok, evidence = _eval_check(spec)
        items.append({"label": label, "ok": ok, "evidence": evidence})
    defined = [it for it in items if it["ok"] is not None]
    total = len(defined)
    done = sum(1 for it in defined if it["ok"])
    percent = int(round(100.0 * done / total)) if total else None
    return {"percent": percent, "done": done, "total": total,
            "pending": len(items) - total, "items": items}


def progress_map():
    _ensure_test_thread()
    return {pid: progress_of(pid) for pid, _, _, _ in PHASES}


def phases():
    try:
        progress = cached("phase_progress", PROGRESS_TTL, progress_map)
    except Exception:
        progress = {}
    if not isinstance(progress, dict) or "error" in progress:
        progress = {}
    blank = {"percent": None, "done": 0, "total": 0, "items": []}
    items = [
        {"id": pid, "name": name, "status": status, "detail": detail,
         "group": "00-20" if pid <= "20" else "21-48",
         "progress": progress.get(pid) or blank}
        for pid, name, status, detail in PHASES
    ]
    counts = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    done = sum(i["progress"]["done"] for i in items)
    total = sum(i["progress"]["total"] for i in items)
    return {
        "items": items,
        "counts": counts,
        "total": len(items),
        "percent": int(round(100.0 * done / total)) if total else None,
        "checks_done": done,
        "checks_total": total,
        "scored_phases": sum(1 for i in items if i["progress"]["percent"] is not None),
        "label": CHECKLIST_LABEL,
        "tests": test_summary(),
        "source": PHASE_SOURCE,
        "as_of": PHASE_AS_OF,
    }


def state():
    return {
        "ts": time.time(),
        "total": TOTAL,
        "phases": phases(),
        "git": git_info(),
        "seats": seats(),
        "queue": queue(),
        "log": replay_log(),
        "gates": gates(),
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            with open(os.path.join(HERE, "index.html"), "rb") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")
        elif path == "/bg.jpg":
            try:
                with open(os.path.join(HERE, "bg.jpg"), "rb") as fh:
                    self._send(200, fh.read(), "image/jpeg")
            except Exception:
                self._send(404, b"", "image/jpeg")
        elif path == "/api/state":
            self._send(200, json.dumps(state()))
        elif path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    payload = json.dumps(state())
                    self.wfile.write(("data: " + payload + "\n\n").encode())
                    self.wfile.flush()
                    time.sleep(2)
            except (BrokenPipeError, ConnectionResetError):
                return
        else:
            self._send(404, json.dumps({"error": "not found"}))


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    print("SabiRoute monitor -> http://localhost:%d" % PORT, flush=True)
    Server(("127.0.0.1", PORT), Handler).serve_forever()
