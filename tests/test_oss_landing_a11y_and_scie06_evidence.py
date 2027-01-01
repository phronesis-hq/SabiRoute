"""OSS release-readiness regressions: landing-page a11y and SCIE-06 e2e proof.

The landing CSS floor (>= 11px everywhere, >= 12px body/meta, muted text >= WCAG AA on the
page backgrounds) is what the Impeccable detector requires at zero findings; the SCIE-06
evidence must stay a real captured-output run with RTK honestly recorded as unavailable.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "web" / "dashboard" / "landing.css"
HTML = ROOT / "web" / "dashboard" / "landing.html"
EVIDENCE = ROOT / "artifacts" / "scie-06-e2e-2026-12-24" / "e2e-evidence.json"


def _luminance(hex_colour: str) -> float:
    raw = hex_colour.lstrip("#")
    channels = [int(raw[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _variable(css: str, name: str) -> str:
    match = re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}});", css)
    assert match, f"--{name} missing from landing.css"
    return match.group(1)


def test_muted_text_meets_wcag_aa_on_landing_backgrounds() -> None:
    css = CSS.read_text(encoding="utf-8")
    muted = _variable(css, "text-3")
    for background_name in ("bg", "panel"):
        ratio = _contrast(muted, _variable(css, background_name))
        assert ratio >= 4.5, f"--text-3 {muted} on --{background_name} is {ratio:.2f}:1"


def test_no_landing_font_size_below_the_floor() -> None:
    css = CSS.read_text(encoding="utf-8")
    sizes = [float(value) for value in re.findall(r"font(?:-size)?:[^;]*?(\d+(?:\.\d+)?)px", css)]
    assert sizes, "no font sizes found in landing.css"
    assert min(sizes) >= 11.0, f"smallest landing font size is {min(sizes)}px (< 11px floor)"


def test_landing_keeps_demo_surface_and_reduced_motion() -> None:
    css = CSS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert ".ripple, .arrive, .trail { display: none; }" in css
    assert 'href="#main-content"' in html
    assert '<main class="wrap" id="main-content">' in html
    assert "demo surface" in html.lower()
    assert "injected fixture" in html.lower()


def test_landing_topology_scroll_surface_preserves_mobile_label_size() -> None:
    css = CSS.read_text(encoding="utf-8")
    assert "#topo { overflow-x: auto; }" in css
    assert "min-width: 720px" in css
    assert "font-size: 13px" in css


def test_scie06_e2e_evidence_is_present_and_honest() -> None:
    assert EVIDENCE.is_file(), "dated SCIE-06 e2e evidence missing"
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    cases = evidence["cases"]
    assert len(cases) >= 3
    applied = [case for case in cases if case["stdout_changed"]]
    assert applied, "evidence must include at least one real compacted output"
    for case in cases:
        assert case["exit_status_raw"] == case["exit_status_returned"], case["name"]
        assert case["stderr_sha256_before"] == case["stderr_sha256_after"], case["name"]
        assert case["correct"] is True, case["name"]
        assert case["transform_record"], case["name"]
    assert evidence["rtk"]["available"] is False
    assert "rtk_not_available" in EVIDENCE.read_text(encoding="utf-8")
    raw = EVIDENCE.read_text(encoding="utf-8")
    assert "/Users/" not in raw, "evidence must be sanitized of home paths"
    doc = (ROOT / "docs" / "scie-06-developer-output-optimizer.md").read_text(encoding="utf-8")
    assert "rtk_not_available" in doc
    assert "artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json" in doc
    assert "Conservative UTF-8 byte upper bound" in doc
