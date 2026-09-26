from __future__ import annotations

import os
import time
from typing import Any

from mistralai import Mistral

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.clients.rate_limiter import (
    _BackoffState,
    _parse_retry_after_seconds,
    _safe_header_get,
    _SharedRateLimiter,
)


class MistralClient(InferenceClient):
    def __init__(self, max_attempts: int = 8):
        api_key = os.environ.get("MISTRAL_API_KEY")
        if not api_key:
            raise RuntimeError("Missing MISTRAL_API_KEY")

        self._client = Mistral(api_key=api_key)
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

    def _build_kwargs(
        self,
        config: ModelConfig,
        request: PromptRequest,
    ) -> dict[str, Any]:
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
        choice0 = response.choices[0]
        content = choice0.message.content

        if isinstance(content, str):
            return content

        if isinstance(content, list):
            chunks: list[str] = []
            for chunk in content:
                if isinstance(chunk, str):
                    chunks.append(chunk)
                elif isinstance(chunk, dict) and chunk.get("type") == "text":
                    chunks.append(str(chunk.get("text", "")))
                else:
                    text = getattr(chunk, "text", None)
                    if text is not None:
                        chunks.append(str(text))

            return "".join(chunks)

        return str(content or "")

    def _sleep_for_rate_limit_error(self, exc: Exception, attempt: int) -> None:
        response = getattr(exc, "response", None)
        response_headers = getattr(response, "headers", None)

        retry_after = _parse_retry_after_seconds(
            _safe_header_get(response_headers, "retry-after")
        )

        if retry_after is None:
            retry_after = min(60.0, 2**attempt)

        self._limiter.defer_for(retry_after)
        self._limiter.wait()

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        status_code = getattr(exc, "status_code", None)
        if status_code == 429:
            return True

        response = getattr(exc, "response", None)
        if getattr(response, "status_code", None) == 429:
            return True

        return "rate limit" in str(exc).lower() or "429" in str(exc)

    @staticmethod
    def _is_permanent_error(exc: Exception) -> bool:
        """Client errors that retrying cannot fix (bad key, bad request, unknown model...)."""
        status_code = getattr(exc, "status_code", None)
        if status_code is None:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
        return isinstance(status_code, int) and 400 <= status_code < 500 and status_code not in (408, 409, 429)

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        kwargs = self._build_kwargs(config, request)
        backoff = _BackoffState()
        last_error: Exception | None = None

        for _ in range(self._max_attempts):
            self._limiter.wait()

            try:
                response = self._client.chat.complete(**kwargs)
                return self._extract_text(response)

            except Exception as exc:
                last_error = exc

                if self._is_rate_limit_error(exc):
                    self._sleep_for_rate_limit_error(exc, backoff.attempt)
                    backoff.next_delay_seconds()
                    continue

                if self._is_permanent_error(exc):
                    raise RuntimeError(f"Mistral request failed: {exc!r}") from exc

                print(f"Mistral request failed, retrying: {exc!r}")
                delay = backoff.next_delay_seconds(base=1.0, cap=30.0)
                time.sleep(delay)

        raise RuntimeError(
            f"Mistral request failed after {self._max_attempts} attempts, last error: {last_error!r}"
        ) from last_error
