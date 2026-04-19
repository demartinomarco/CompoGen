from __future__ import annotations

from typing import Any

import openai
from openai import OpenAI

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.clients.rate_limiter import _BackoffState, _parse_openai_reset_duration_seconds, \
    _safe_header_get, _parse_retry_after_seconds, _SharedRateLimiter


class OpenAIClient(InferenceClient):
    def __init__(self, max_attempts: int = 8):
        self._client = OpenAI(max_retries=0)
        self._limiter = _SharedRateLimiter()
        self._max_attempts = max_attempts

    def _build_input(self, request: PromptRequest) -> str | list[dict[str, Any]]:
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ]

        raise ValueError("Invalid PromptRequest.")

    def _build_create_kwargs(self, config: ModelConfig, request: PromptRequest) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": config.model,
            "input": self._build_input(request),
        }

        if config.supports_system_prompt and getattr(request, "system_prompt", None):
            kwargs["instructions"] = request.system_prompt

        if config.openai and config.openai.temperature is not None:
            kwargs["temperature"] = config.openai.temperature

        return kwargs

    def _update_limit_from_success_headers(self, headers: dict[str, str]) -> None:
        remaining_requests = _safe_header_get(headers, "x-ratelimit-remaining-requests")
        remaining_tokens = _safe_header_get(headers, "x-ratelimit-remaining-tokens")
        reset_requests = _parse_openai_reset_duration_seconds(
            _safe_header_get(headers, "x-ratelimit-reset-requests")
        )
        reset_tokens = _parse_openai_reset_duration_seconds(
            _safe_header_get(headers, "x-ratelimit-reset-tokens")
        )

        try:
            rr = int(remaining_requests) if remaining_requests is not None else None
        except ValueError:
            rr = None

        try:
            rt = int(remaining_tokens) if remaining_tokens is not None else None
        except ValueError:
            rt = None

        delays: list[float] = []

        # Leave a small safety margin instead of waiting for a hard 429.
        if rr is not None and rr <= 1 and reset_requests is not None:
            delays.append(reset_requests)
        if rt is not None and rt <= 256 and reset_tokens is not None:
            delays.append(reset_tokens)

        if delays:
            self._limiter.defer_for(max(delays))

    def _sleep_for_rate_limit_error(self, exc: openai.APIStatusError, attempt: int) -> None:
        headers = getattr(exc, "response", None)
        response_headers = getattr(headers, "headers", None)

        retry_after = _parse_retry_after_seconds(
            _safe_header_get(response_headers, "retry-after")
        )
        reset_requests = _parse_openai_reset_duration_seconds(
            _safe_header_get(response_headers, "x-ratelimit-reset-requests")
        )
        reset_tokens = _parse_openai_reset_duration_seconds(
            _safe_header_get(response_headers, "x-ratelimit-reset-tokens")
        )

        wait_seconds = retry_after
        for candidate in (reset_requests, reset_tokens):
            if candidate is not None:
                wait_seconds = max(wait_seconds or 0.0, candidate)

        if wait_seconds is None:
            wait_seconds = min(60.0, (2 ** attempt) + random.random())

        self._limiter.defer_for(wait_seconds)
        self._limiter.wait()

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        kwargs = self._build_create_kwargs(config, request)
        backoff = _BackoffState()

        for _ in range(self._max_attempts):
            self._limiter.wait()
            try:
                raw = self._client.responses.with_raw_response.create(**kwargs)
                self._update_limit_from_success_headers(dict(raw.headers))
                parsed = raw.parse()
                return parsed.output_text or ""
            except openai.RateLimitError as exc:
                # 429
                self._sleep_for_rate_limit_error(exc, backoff.attempt)
                backoff.next_delay_seconds()
            except openai.APIStatusError:
                raise
            except openai.APIConnectionError:
                delay = backoff.next_delay_seconds()
                time.sleep(delay)

        raise RuntimeError("OpenAI request failed after exhausting retries.")