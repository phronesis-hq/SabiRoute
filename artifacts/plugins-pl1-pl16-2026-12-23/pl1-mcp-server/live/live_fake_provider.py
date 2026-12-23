"""Disposable OpenAI-compatible upstream for the PL-1 live-gateway proof.

This is a test *provider* (the thing LiteLLM would proxy to), not a stub of
the SabiRoute gateway contract: the gateway process itself runs the real
SabiRoute app with its real /mcp and /v1/models routes, and reaches this
server only as the configured execution engine.

Usage: python live_fake_provider.py --port <port> --log <file>
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--log", required=True)
    args = parser.parse_args()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - http.server API
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path != "/v1/chat/completions":
                self.send_response(404)
                self.end_headers()
                return
            model = body.get("model", "")
            messages = body.get("messages") or []
            prompt = ""
            for message in reversed(messages):
                if message.get("role") == "user":
                    prompt = str(message.get("content", ""))
                    break
            with open(args.log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"model": model, "prompt_chars": len(prompt)}) + "\n")
            payload = {
                "id": "chatcmpl-live-proof",
                "object": "chat.completion",
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": f"live provider reply to: {prompt}",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 3,
                    "completion_tokens": 5,
                    "total_tokens": 8,
                },
            }
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, fmt: str, *a: object) -> None:
            return

    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
