from __future__ import annotations

"""Client for interacting with the Mistral AI API for UML generation inference.

This module provides the MistralClient implementation which handles prompt
construction, API communication, and rate limiting for Mistral models.
"""

import os
import time
from typing import Any

from mistralai import Mistral

from uml_generator.domains.inference import GenerationMetadata, GenerationResult, PromptRequest, StopReason
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.clients.rate_limiter import (
    _BackoffState,
    _parse_retry_after_seconds,
    _safe_header_get,
    _SharedRateLimiter,
)


class MistralClient(InferenceClient):
    """Client implementation for Mistral AI's chat completion API.

    Handles the mapping of internal PromptRequest and ModelConfig objects to 
    Mistral-specific API parameters and manages API rate limits.

    Attributes:
        _client (Mistral): The underlying Mistral AI SDK client.
        _limiter (_SharedRateLimiter): Shared rate limiter to coordinate requests.
        _max_attempts (int): Maximum number of retries for a single request.
    """

    def __init__(self, max_attempts: int = 8):
        """Initializes the MistralClient.

        Args:
            max_attempts (int): Maximum number of retry attempts for failed requests. 
                Defaults to 8.

        Raises:
            RuntimeError: If the MISTRAL_API_KEY environment variable is not set.
        """
        api_key = os.environ.get("MISTRAL_API_KEY")
        if not api_key:
            raise RuntimeError("Missing MISTRAL_API_KEY")

        self._client = Mistral(api_key=api_key)
        self._limiter = _SharedRateLimiter()
        self._max_attempts = max_attempts

    def _build_messages(self, request: PromptRequest) -> list[dict[str, str]]:
        """Converts a PromptRequest into the message format required by Mistral.

        Args:
            request (PromptRequest): The request containing messages or prompt text.

        Returns:
            list[dict[str, str]]: A list of messages in the format [{'role': ..., 'content': ...}].

        Raises:
            ValueError: If neither messages nor prompt_text are provided in the request.
        """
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
        """Constructs the keyword arguments for the Mistral chat completion call.

        Args:
            config (ModelConfig): Configuration for the model (e.g., model name, temperature).
            request (PromptRequest): The prompt request containing the input content.

        Returns:
            dict[str, Any]: Dictionary of arguments to be passed to the SDK.
        """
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
        """Extracts the text content from a Mistral API response.

        Args:
            response (Any): The response object returned by the Mistral SDK.

        Returns:
            str: The extracted text content from the first choice.
        """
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
        """Handles rate limit errors by calculating and applying a wait period.

        Args:
            exc (Exception): The exception raised by the SDK.
            attempt (int): The current attempt number (used for exponential backoff).
        """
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
        """Checks if the given exception is a rate limit error (HTTP 429).

        Args:
            exc (Exception): The exception to check.

        Returns:
            bool: True if the exception is a rate limit error, False otherwise.
        """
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

    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        """Generates a response from the Mistral model based on the provided config and request.

        Implements a retry loop with exponential backoff and shared rate limiting.

        Args:
            config (ModelConfig): Model parameters.
            request (PromptRequest): The input prompt.

        Returns:
            GenerationResult: The generated text and associated metadata.

        Raises:
            RuntimeError: If the request fails after exhausting all retry attempts.
        """
        kwargs = self._build_kwargs(config, request)
        backoff = _BackoffState()
        last_error: Exception | None = None

        for _ in range(self._max_attempts):
            self._limiter.wait()

            try:
                response = self._client.chat.complete(**kwargs)
                return GenerationResult(
                    text=self._extract_text(response),
                    metadata=GenerationMetadata(
                        stop_reason=StopReason.UNKNOWN,
                        raw_finish_reason=None,
                    ),
                )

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
