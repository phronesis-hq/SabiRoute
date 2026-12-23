"""TBR-19 Wave 1 (WP-05, WP-06 part A) — shared CSV helper and guard rails.

Pins the behaviour the Wave 1 scope spec names for the shared client-side CSV
export: escaping for comma/quote/newline, blank-for-null (never 0), the three
export triggers, and that the added code issues no fetch or mutating verb.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "web" / "dashboard"


def read(name: str) -> str:
    return (DASHBOARD_DIR / name).read_text(encoding="utf-8")


def _strip_function(js: str, name: str) -> str:
    """Return ``function name(...) {...}`` with balanced braces, or ""."""
    marker = "function " + name + "("
    start = js.find(marker)
    if start == -1:
        return ""
    brace = js.find("{", start)
    if brace == -1:
        return ""
    depth = 0
    for i in range(brace, len(js)):
        if js[i] == "{":
            depth += 1
        elif js[i] == "}":
            depth -= 1
            if depth == 0:
                return js[start : i + 1]
    return ""


NODE_STUBS = r"""
const __out = [];
globalThis.toast = (m) => { __out.push({ toast: m }); };
globalThis.Blob = class Blob {
  constructor(parts) { this.parts = parts; }
};
globalThis.URL = {
  createObjectURL: (b) => { globalThis.__last = b.parts.join(""); return "blob:x"; },
  revokeObjectURL: () => {},
};
globalThis.document = {
  createElement: () => ({
    href: "", download: "",
    click() { __out.push({ download: this.download }); },
  }),
  body: { appendChild() {}, removeChild() {} },
};
globalThis.window = { setTimeout: () => {} };
"""


def _run_js(tmp_path: Path, function_names: tuple[str, ...], driver: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = read("dashboard.js")
    parts = [NODE_STUBS]
    for name in function_names:
        body = _strip_function(js, name)
        assert body, f"{name}() is missing from dashboard.js"
        parts.append(body)
    parts.append(driver)
    script = tmp_path / "probe.js"
    script.write_text("\n".join(parts), encoding="utf-8")
    proc = subprocess.run(
        [node, str(script)], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


CSV_FUNCTIONS = (
    "csvCell",
    "downloadCSV",
    "exportUsageCSV",
    "costsExportRows",
    "exportCostsCSV",
    "exportPricingCSV",
    "twoDigit",
    "localDayString",
    "num",
    "pick",
)


def test_tbr19_w1_csv_helper_escapes_and_blanks_nulls(tmp_path):
    """Comma, quote and newline are quoted; a null is a blank cell, not 0."""
    driver = r"""
downloadCSV("probe.csv", ["a", "b"], [
  { a: "he, said \"hi\"\nnext", b: null },
  { a: "plain", b: 0 },
], "rows");
console.log(JSON.stringify({ csv: globalThis.__last, out: __out }));
"""
    result = _run_js(tmp_path, CSV_FUNCTIONS, driver)
    assert result["csv"] == 'a,b\n"he, said ""hi""\nnext",\nplain,0\n'
    assert {"download": "probe.csv"} in result["out"]
    assert {"toast": "2 rows exported"} in result["out"]


def test_tbr19_w1_costs_export_blanks_a_fully_unknown_cost(tmp_path):
    """A bucket whose every request has unknown cost exports a blank cost cell
    and the unknown count — never 0. A known cost keeps its string."""
    driver = r"""
const rows = [
  { deployment: "d1", requests: 2, total_tokens: 5, cost_usd: "0", unknown_cost_requests: 2 },
  { deployment: "d2", requests: 1, total_tokens: 3, cost_usd: "0.5", unknown_cost_requests: 0 },
];
downloadCSV("spend.csv",
  ["deployment", "requests", "total_tokens", "cost_usd", "unknown_cost_requests"],
  costsExportRows(rows), "deployment rows");
console.log(JSON.stringify({ csv: globalThis.__last }));
"""
    result = _run_js(tmp_path, CSV_FUNCTIONS, driver)
    assert result["csv"] == (
        "deployment,requests,total_tokens,cost_usd,unknown_cost_requests\n"
        "d1,2,5,,2\n"
        "d2,1,3,0.5,0\n"
    )


def test_tbr19_w1_pricing_export_blanks_an_unknown_price(tmp_path):
    driver = r"""
const rows = [
  { deployment: "d1", input_per_million_tokens: "1.5",
    output_per_million_tokens: "6", priced: true },
  { deployment: "d2", input_per_million_tokens: null,
    output_per_million_tokens: null, priced: false },
];
downloadCSV("pricing.csv",
  ["deployment", "input_per_million_tokens", "output_per_million_tokens"], rows, "deployment rows");
console.log(JSON.stringify({ csv: globalThis.__last }));
"""
    result = _run_js(tmp_path, CSV_FUNCTIONS, driver)
    assert result["csv"] == (
        "deployment,input_per_million_tokens,output_per_million_tokens\n"
        "d1,1.5,6\n"
        "d2,,\n"
    )


def test_tbr19_w1_usage_csv_bytes_unchanged(tmp_path):
    """The A8 usage export still emits the same nine columns, in the same
    order, with blank-for-null and the same filename and toast."""
    driver = r"""
exportUsageCSV({ days: [
  { day: "2026-12-20", requests: 3, succeeded: 2, failed: 1, unfinished: 0,
    total_tokens: 100, estimated_tokens: 90, reported_tokens: 95,
    requests_with_token_usage: 2 },
  { day: "2026-12-21", requests: 1, succeeded: 1, failed: 0, unfinished: 0,
    total_tokens: null, estimated_tokens: null, reported_tokens: null,
    requests_with_token_usage: 0 },
]});
console.log(JSON.stringify({ csv: globalThis.__last, out: __out }));
"""
    result = _run_js(tmp_path, CSV_FUNCTIONS, driver)
    assert result["csv"] == (
        "day,requests,succeeded,failed,unfinished,total_tokens,"
        "estimated_tokens,reported_tokens,requests_with_token_usage\n"
        "2026-12-20,3,2,1,0,100,90,95,2\n"
        "2026-12-21,1,1,0,0,,,,0\n"
    )
    assert {"toast": "2 day rows exported"} in result["out"]
    downloads = [o["download"] for o in result["out"] if "download" in o]
    assert len(downloads) == 1
    assert re.fullmatch(r"sabiroute-usage-\d{4}-\d{2}-\d{2}\.csv", downloads[0])


def test_tbr19_w1_only_the_three_export_triggers_download():
    """One download sink (downloadCSV) and exactly the three export callers."""
    js = read("dashboard.js")
    assert js.count(".click()") == 1, "more than one download click site"
    assert js.count("a.download = ") == 1
    for name in ("exportUsageCSV", "exportCostsCSV", "exportPricingCSV"):
        body = _strip_function(js, name)
        assert body, f"{name}() is missing"
        assert "downloadCSV(" in body, f"{name}() does not go through downloadCSV"
    assert js.count("function downloadCSV(") == 1
    assert '"sabiroute-usage-"' in _strip_function(js, "exportUsageCSV")
    assert '"sabiroute-spend-"' in _strip_function(js, "exportCostsCSV")
    assert '"sabiroute-pricing-"' in _strip_function(js, "exportPricingCSV")


def test_tbr19_w1_added_code_issues_no_fetch_or_mutation():
    """The added export code reads only payloads already held: no request and
    no mutating verb anywhere in it."""
    js = read("dashboard.js")
    added = "\n".join(
        _strip_function(js, name)
        for name in (
            "initMobileNav",
            "downloadCSV",
            "exportUsageCSV",
            "costsExportRows",
            "exportCostsCSV",
            "exportPricingCSV",
        )
    )
    assert added
    for needle in ("fetch(", "getJSON(", "postJSON(", "XMLHttpRequest", "sendBeacon"):
        assert needle not in added, f"added code calls {needle}"
    assert not re.search(r"\bmethod\s*:\s*\"(POST|PUT|PATCH|DELETE)\"", added)
