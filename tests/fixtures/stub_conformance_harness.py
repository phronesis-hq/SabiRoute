"""SC-T6-02 fixture: stub harness that completes a conformance run.

Acts as a real harness binary for ``run_conformance``: reads the
rendered config path from argv, POSTs one streaming chat completion
to the loopback stub base URL it finds in ANTHROPIC_BASE_URL /
OPENAI_BASE_URL-style env (set by the manifest render), then prints
JSON event lines including the opencode ``step-finish`` completion
event and the stub reply text, exactly like the real binary output
the H4 test asserts on. Stdlib only; loopback only; no secrets read.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request


def _config_text() -> str:
    for arg in sys.argv[1:]:
        if arg.endswith((".json", ".toml")) and os.path.exists(arg):
            try:
                return open(arg, encoding="utf-8").read()
            except OSError:
                continue
    # OPENCODE_CONFIG env (conformance runner sets it for the default profile)
    cfg = os.environ.get("OPENCODE_CONFIG", "")
    if cfg and os.path.exists(cfg):
        try:
            return open(cfg, encoding="utf-8").read()
        except OSError:
            pass
    return ""


def _base_url() -> str:
    import re

    text = _config_text()
    match = re.search(r'"baseURL"\s*:\s*"(http://127\.0\.0\.1:[^"]+)"', text)
    if match:
        return match.group(1).rstrip("/").removesuffix("/v1")
    match = re.search(r'(http://127\.0\.0\.1:\d+(?:/v1)?)', text)
    if match:
        return match.group(1).removesuffix("/v1")
    for name in ("SABIROUTE_STUB_BASE_URL", "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        value = os.environ.get(name)
        if value:
            return value.rstrip("/")
    return ""


def main() -> int:
    base = _base_url()
    if not base:
        print("no stub base url", file=sys.stderr)
        return 2
    body = json.dumps(
        {
            "model": "sabiroute-conformance",
            "stream": True,
            "messages": [{"role": "user", "content": "ping"}],
        }
    ).encode()
    req = urllib.request.Request(
        f"{base}/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # Authorization: the conformance runner's child_env inherits the
    # parent test process env only for non-provider keys; the seat key
    # is in the rendered config, not env. The stub asserts header ==
    # Bearer <seat_key>, so read it from the config file path in argv.
    token = os.environ.get("SABIROUTE_SEAT_KEY", "")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 loopback
            payload = resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        print(f"stub request failed: {exc}", file=sys.stderr)
        return 3
    reply = "pong" if "pong" in payload else ""
    print(json.dumps({"type": "step-start"}), flush=True)
    print(json.dumps({"type": "text", "text": reply}), flush=True)
    print(json.dumps({"type": "step-finish", "cost": 0}), flush=True)
    print(json.dumps({"type": "step_finish", "cost": 0}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
