"""Optional LLMLingua-2 adapter (spec §9 SCIE-11).

The default install, CI and the test suite never import ``llmlingua`` or
``torch``: the adapter imports the package lazily and reports
``BackendUnavailable`` when it is missing. Local and remote inference are
configured from settings only; remote calls are explicit opt-in.
"""

from __future__ import annotations

import importlib
import json
import os
import time
import urllib.request
from collections.abc import Mapping
from typing import Any

from ...security.outbound import OutboundUrlError, validated_urlopen
from ..config import SemanticBackendSettings
from .backend import BackendUnavailable, BackendUsage, SemanticOutput


class LLMLingua2Adapter:
    backend_id = "llmlingua2"
    version = "1.0.0"

    def __init__(self, settings: SemanticBackendSettings) -> None:
        self.settings = settings
        self._compressor: Any = None

    def available(self) -> bool:
        if self.settings.inference == "remote":
            return bool(self.settings.endpoint)
        try:
            importlib.import_module("llmlingua")
        except Exception:  # noqa: BLE001 - any import failure means unavailable
            return False
        if not self.settings.model_path:
            return False
        import os.path as _p

        return _p.exists(self.settings.model_path)

    def _local_compressor(self) -> Any:
        try:
            module = importlib.import_module("llmlingua")
        except Exception as exc:  # noqa: BLE001
            raise BackendUnavailable("llmlingua_not_installed") from exc
        if self._compressor is None:
            try:
                self._compressor = module.PromptCompressor(
                    model_name=self.settings.model_path,
                    use_llmlingua2=True,
                    device_map=self.settings.device or "cpu",
                )
            except Exception as exc:  # noqa: BLE001
                raise BackendUnavailable("llmlingua_model_unavailable") from exc
        return self._compressor

    def compress(self, text: str, options: Mapping[str, Any]) -> SemanticOutput:
        started = time.monotonic()
        if self.settings.inference == "remote":
            if not self.settings.endpoint:
                raise BackendUnavailable("remote_endpoint_missing")
            payload = json.dumps(
                {"text": text, "model": self.settings.model, "revision": self.settings.revision}
            ).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            token = os.environ.get(self.settings.auth_env) if self.settings.auth_env else None
            if token:
                headers["Authorization"] = f"Bearer {token}"  # never logged
            request = urllib.request.Request(
                self.settings.endpoint, data=payload, headers=headers, method="POST"
            )
            try:
                timeout = self.settings.timeout_ms / 1000.0
                with validated_urlopen(request, timeout=timeout) as response:
                    body = json.loads(response.read().decode("utf-8"))
            except OutboundUrlError:
                raise BackendUnavailable("remote_endpoint_unsafe") from None
            except Exception as exc:  # noqa: BLE001
                raise BackendUnavailable("remote_call_failed") from exc
            wall_ms = (time.monotonic() - started) * 1000.0
            out_text = str(body.get("compressed") or "")
            usage = body.get("usage") or {}
            return SemanticOutput(
                text=out_text,
                usage=BackendUsage(
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    wall_ms=wall_ms,
                ),
                metadata={"inference": "remote", "model": self.settings.model},
            )
        compressor = self._local_compressor()
        try:
            result = compressor.compress_prompt(
                text,
                rate=options.get("rate", self.settings.rate),
                use_llmlingua2=True,
                **({"instruction": options["instruction"]} if "instruction" in options else {}),
            )
        except Exception as exc:  # noqa: BLE001
            raise BackendUnavailable("llmlingua_compress_failed") from exc
        wall_ms = (time.monotonic() - started) * 1000.0
        out_text = str(result.get("compressed_prompt") or "") if isinstance(result, dict) else ""
        return SemanticOutput(
            text=out_text,
            usage=BackendUsage(wall_ms=wall_ms),
            metadata={"inference": "local", "model": self.settings.model},
        )
