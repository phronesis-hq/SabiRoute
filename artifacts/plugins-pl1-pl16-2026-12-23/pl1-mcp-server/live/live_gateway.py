"""Run the real SabiRoute app with disposable in-memory test state (PL-1).

Builds the ordinary gateway through ``build_gateway_state`` with:
  * a small two-deployment config (test-only credentials),
  * an in-memory API-key store holding two tenant keys with disjoint
    model allowlists, persisted to the disposable state dir for the client,
  * a LiteLLM-boundary client that calls the disposable test provider.

The app (create_app) serves the real /mcp, /v1/models, /health routes.

Env: LIVE_PORT, LIVE_PROVIDER_URL, LIVE_STATE_DIR, SABIROUTE_ADMIN_KEY
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import sys

import httpx
import uvicorn

_REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPO / "tests"))

from conftest import InMemoryApiKeyStore  # noqa: E402

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.keys import issue_api_key


class HttpProviderClient:
    """LiteLLM-boundary client that reaches the disposable test provider."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    async def chat_completion(
        self,
        decision: Any,
        messages: Any,
        **extra: Any,
    ) -> dict[str, Any]:
        del extra
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/v1/chat/completions",
                json={"model": decision.deployment, "messages": list(messages)},
            )
            response.raise_for_status()
            return response.json()


def main() -> None:
    port = int(os.environ["LIVE_PORT"])
    provider_url = os.environ["LIVE_PROVIDER_URL"]
    state_dir = Path(os.environ["LIVE_STATE_DIR"])

    config = validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "live-a",
                        "capabilities": {"chat": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    },
                    {
                        "model_name": "live-b",
                        "capabilities": {"chat": True},
                        "litellm_params": {
                            "model": "groq/llama-3.1-8b-instant",
                            "api_key": "os.environ/GROQ_API_KEY",
                        },
                    },
                ]
            }
        ),
        allow_test_credentials=True,
    )
    store = InMemoryApiKeyStore()
    _, key_a = issue_api_key(
        store, project_id="tenant-a", name="pl1 tenant a", allowed_models=("live-a",)
    )
    _, key_b = issue_api_key(
        store, project_id="tenant-b", name="pl1 tenant b", allowed_models=("live-b",)
    )
    keys_path = state_dir / "keys.json"
    keys_path.write_text(json.dumps({"a": key_a, "b": key_b}), encoding="utf-8")
    os.chmod(keys_path, 0o600)

    state = build_gateway_state(
        config=config,
        client=HttpProviderClient(provider_url),
        key_store=store,
    )
    uvicorn.run(create_app(state=state), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
