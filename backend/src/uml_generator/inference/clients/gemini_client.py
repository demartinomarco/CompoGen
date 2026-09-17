from __future__ import annotations

"""Client for interacting with Google Gemini LLM."""

import time
from typing import Any

from google import genai
from google.genai import errors, types
from uml_generator.domains.inference import GenerationMetadata, GenerationResult, PromptRequest, StopReason
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.clients.rate_limiter import (
    _BackoffState,
    _parse_google_retry_seconds_from_message,
    _SharedRateLimiter,
)


class GeminiClient(InferenceClient):
    """Inference client for Google Gemini, handling prompt formatting and rate limiting."""

    def __init__(self, max_attempts: int = 8):
        """Initializes the GeminiClient.

        Args:
            max_attempts: Maximum number of attempts to make a request before failing.
        """
        self._client = genai.Client()
        self._limiter = _SharedRateLimiter()
        self._max_attempts = max_attempts

    def _build_contents(self, request: PromptRequest) -> str | list[dict[str, Any]]:
        """Constructs the contents for the Gemini API call from a PromptRequest.

        Args:
            request: The prompt request containing the text or message history.

        Returns:
            The formatted contents for the Gemini API.

        Raises:
            ValueError: If the PromptRequest is invalid (neither prompt_text nor messages provided).
        """
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            # The SDK accepts higher-level content structures; this plain dict form is
            # a pragmatic fit for your abstraction.
            return [
                {
                    "role": "model" if message.role == "assistant" else "user",
                    "parts": [{"text": message.content}],
                }
                for message in request.messages
                if message.role != "system"
            ]

        raise ValueError("Invalid PromptRequest.")

    def _build_config(
        self, config: ModelConfig, request: PromptRequest
    ) -> types.GenerateContentConfig:
        """Constructs the generation configuration for the Gemini API call.

        Args:
            config: The model configuration containing hyperparameters.
            request: The prompt request, used to extract system instructions.

        Returns:
            A Gemini GenerateContentConfig object.
        """
        kwargs: dict[str, Any] = {}

        if config.gemini and config.gemini.temperature is not None:
            kwargs["temperature"] = config.gemini.temperature
        if config.gemini and config.gemini.top_k is not None:
            kwargs["top_k"] = config.gemini.top_k

        system_parts: list[str] = []
        if getattr(request, "system_prompt", None):
            system_parts.append(request.system_prompt)
        if request.messages is not None:
            system_parts.extend(
                message.content
                for message in request.messages
                if message.role == "system"
            )
        if system_parts:
            kwargs["system_instruction"] = system_parts

        return types.GenerateContentConfig(**kwargs)

    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        """Generates a response from the Gemini model with retry and rate limiting logic.

        Args:
            config: The model configuration.
            request: The prompt request.

        Returns:
            The result of the generation.

        Raises:
            RuntimeError: If the request fails after exhausting the maximum number of retries.
        """
        contents = self._build_contents(request)
        generation_config = self._build_config(config, request)
        backoff = _BackoffState()

        for _ in range(self._max_attempts):
            self._limiter.wait()
            try:
                response = self._client.models.generate_content(
                    model=config.model,
                    contents=contents,
                    config=generation_config,
                )
                return GenerationResult(
                    text=response.text or "",
                    metadata=GenerationMetadata(
                        stop_reason=StopReason.UNKNOWN,
                        raw_finish_reason=None,
                    ),
                )
            except errors.APIError as exc:
                if getattr(exc, "code", None) != 429:
                    raise

                wait_seconds = _parse_google_retry_seconds_from_message(
                    getattr(exc, "message", None)
                )
                if wait_seconds is None:
                    wait_seconds = backoff.next_delay_seconds(base=1.0, cap=60.0)

                self._limiter.defer_for(wait_seconds)
                self._limiter.wait()
            except Exception:
                delay = backoff.next_delay_seconds(base=1.0, cap=30.0)
                time.sleep(delay)

        raise RuntimeError("Gemini request failed after exhausting retries.")
