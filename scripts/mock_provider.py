#!/usr/bin/env python3
"""Deterministic mock OpenAI-compatible provider for SabiRoute load tests.

Stdlib only. No repo imports. Runs on localhost and never calls a real provider.

Usage:
    python3 -I scripts/mock_provider.py --port 8081 --ttft-ms 300 --tokens 20 --token-ms 10

Serves POST /v1/chat/completions in both buffered JSON and SSE-streaming modes,
depending on whether the request body sets "stream": true.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _chunk(delta: str, index: int, model: str) -> bytes:
    payload = {
        "id": "mock-1",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": {"content": delta}, "finish_reason": None}],
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


def _final(model: str) -> bytes:
    payload = {
        "id": "mock-1",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9},
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    ttft_ms = 300
    tokens = 20
    token_ms = 10
    quiet = False

    def log_message(self, fmt: str, *args) -> None:  # noqa: D401 - silence access log
        if not self.quiet:
            return

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            body = {}
        model = str(body.get("model") or "mock-model")
        stream = bool(body.get("stream"))

        if not stream:
            time.sleep(self.ttft_ms / 1000.0)
            payload = {
                "id": "mock-1",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "mock"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9},
            }
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.send_header("connection", "close")
        self.end_headers()

        time.sleep(self.ttft_ms / 1000.0)
        try:
            for index in range(self.tokens):
                self.wfile.write(_chunk(f"t{index} ", index, model))
                self.wfile.flush()
                time.sleep(self.token_ms / 1000.0)
            self.wfile.write(_final(model))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path.rstrip("/") in {"/health", "/health/liveliness"}:
            data = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_error(404)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock OpenAI-compatible provider")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--ttft-ms", type=int, default=300)
    parser.add_argument("--tokens", type=int, default=20)
    parser.add_argument("--token-ms", type=int, default=10)
    parser.add_argument("--quiet", action="store_true", default=True)
    args = parser.parse_args()

    Handler.ttft_ms = args.ttft_ms
    Handler.tokens = args.tokens
    Handler.token_ms = args.token_ms
    Handler.quiet = args.quiet
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as exc:
        print(
            f"cannot bind 127.0.0.1:{args.port}: {exc}\n"
            f"A mock is probably already running from an earlier attempt. Free the port:\n"
            f"  lsof -ti tcp:{args.port} | xargs kill\n"
            f"...or use another port and keep SABIROUTE_MOCK_TTFT_MS consistent.",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    server.daemon_threads = True
    print(f"mock provider on http://127.0.0.1:{args.port} "
          f"(ttft={args.ttft_ms}ms tokens={args.tokens} token_ms={args.token_ms})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
