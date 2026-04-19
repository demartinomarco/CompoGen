from __future__ import annotations

import os
import time
from typing import Any

from mistralai.client import Mistral
from mistralai.client.utils import BackoffStrategy, RetryConfig

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.clients.rate_limiter import _SharedRateLimiter, _BackoffState, _parse_retry_after_seconds, \
    _safe_header_get


class MistralClient(InferenceClient):
    def __init__(self, max_attempts: int = 8):
        # Let the SDK do some of the retry work globally.
        api_key = os.environ.get("MISTRAL_API_KEY")
        if not api_key:
            raise RuntimeError("Missing MISTRAL_API_KEY")

        self._client = Mistral(
            api_key=api_key,
        )
        self._limiter = _SharedRateLimiter()
        self._max_attempts = max_attempts

    def _build_messages(self, request: PromptRequest) -> list[dict[str, str]]:
        if request.messages is not None:
            return [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ]

        if request.prompt_text is not None:
            return [{"role": "user", "content": request.prompt_text}]

        raise ValueError("Invalid PromptRequest.")

    def _build_kwargs(self, config: ModelConfig, request: PromptRequest) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": config.model,
            "messages": self._build_messages(request),
        }

        if config.mistral and config.mistral.temperature is not None:
            kwargs["temperature"] = config.mistral.temperature
        if config.mistral and config.mistral.stop is not None:
            kwargs["stop"] = config.mistral.stop

        return kwargs

    def _extract_text(self, response: Any) -> str:
        # Current Mistral chat responses are typically in choices[0].message.content.
        choice0 = response.choices[0]
        content = choice0.message.content

        if isinstance(content, str):
            return content

        if isinstance(content, list):
            # Some SDK/model variants may return structured content parts.
            texts: list[str] = []
            for item in content:
                text = getattr(item, "text", None)
                if text:
                    texts.append(text)
                elif isinstance(item, dict) and "text" in item:
                    texts.append(str(item["text"]))
            return "".join(texts)

        return str(content or "")

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        kwargs = self._build_kwargs(config, request)
        backoff = _BackoffState()

        for _ in range(self._max_attempts):
            self._limiter.wait()
            try:
                response = self._client.chat.complete(**kwargs)
                return self._extract_text(response)
            except Exception as exc:
                status_code = getattr(exc, "status_code", None)

                if status_code == 429:
                    retry_after = _parse_retry_after_seconds(
                        _safe_header_get(getattr(exc, "headers", None), "retry-after")
                    )
                    wait_seconds = retry_after or backoff.next_delay_seconds(
                        base=1.0,
                        cap=60.0,
                    )
                    self._limiter.defer_for(wait_seconds)
                    self._limiter.wait()
                    continue

                # Let the SDK's built-in retry layer do most transient handling;
                # this is just a final fallback.
                delay = backoff.next_delay_seconds(base=1.0, cap=30.0)
                time.sleep(delay)

        raise RuntimeError("Mistral request failed after exhausting retries.")