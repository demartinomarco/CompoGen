from __future__ import annotations

"""Client for interacting with OpenAI's inference APIs.

This module provides the OpenAIClient, which handles communication with OpenAI's
API, including support for rate limiting, automatic retries, and the agentic
tool-calling loop.
"""

import random
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import openai
from openai import OpenAI
from uml_generator.domains.inference import (
    AgenticOutput,
    GenerationMetadata,
    GenerationResult,
    GenerationStreamEvent,
    PromptRequest,
    StopReason,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.agentic_tools import (
    AgenticRunState,
    execute_tool_safely,
    normalize_openai_responses_stop_reason,
    parse_tool_arguments,
    raw_openai_responses_finish_reason,
    responses_function_call_output_item,
    token_usage_from_openai_response,
)
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.output_selection import SelectedOutput
from uml_generator.inference.streaming import (
    collect_generation_stream,
    metadata_event,
    output_event,
    step_event,
)
from uml_generator.inference.clients.rate_limiter import (
    _BackoffState,
    _parse_openai_reset_duration_seconds,
    _parse_retry_after_seconds,
    _safe_header_get,
    _SharedRateLimiter,
)


class OpenAIClient(InferenceClient):
    """Client for interacting with OpenAI's API.

    Supports standard text generation and agentic tool-use loops with integrated
    rate limiting and retry logic.
    """
    def __init__(self, max_attempts: int = 8):
        """Initializes the OpenAIClient.

        Args:
            max_attempts: Maximum number of attempts for a single request
                before failing.
        """
        self._client = OpenAI(max_retries=0)
        self._limiter = _SharedRateLimiter()
        self._max_attempts = max_attempts

    def _build_input(self, request: PromptRequest) -> str | list[dict[str, Any]]:
        """Constructs the input format required by OpenAI.

        Args:
            request: The prompt request containing either text or messages.

        Returns:
            The formatted input as a string or a list of message dictionaries.

        Raises:
            ValueError: If the request contains neither prompt_text nor messages.
        """
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ]

        raise ValueError("Invalid PromptRequest.")

    def _apply_openai_params(
        self,
        kwargs: dict[str, Any],
        config: ModelConfig,
    ) -> None:
        """Applies model configuration parameters to API arguments.

        Args:
            kwargs: The arguments dictionary to be updated.
            config: The model configuration containing OpenAI-specific parameters.
        """
        if config.openai and config.openai.temperature is not None:
            kwargs["temperature"] = config.openai.temperature

    def _build_create_kwargs(
        self,
        config: ModelConfig,
        request: PromptRequest,
    ) -> dict[str, Any]:
        """Builds arguments for a basic OpenAI response creation.

        Args:
            config: The model configuration.
            request: The prompt request.

        Returns:
            A dictionary of arguments for the OpenAI API.
        """
        kwargs: dict[str, Any] = {
            "model": config.model,
            "input": self._build_input(request),
        }
        self._apply_openai_params(kwargs, config)
        return kwargs

    def _build_tool_create_kwargs(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
    ) -> dict[str, Any]:
        """Builds arguments for an OpenAI response creation with tools.

        Args:
            config: The model configuration.
            request: The prompt request.
            tools: A sequence of tool specifications.

        Returns:
            A dictionary of arguments for the OpenAI API.
        """
        kwargs = self._build_create_kwargs(config, request)
        kwargs["tools"] = [self._as_responses_tool(tool) for tool in tools]
        kwargs["tool_choice"] = "auto"
        return kwargs

    def _build_tool_follow_up_kwargs(
        self,
        config: ModelConfig,
        *,
        previous_response_id: str,
        input_items: list[dict[str, Any]],
        tool_defs: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Builds arguments for a tool-use follow-up request.

        Args:
            config: The model configuration.
            previous_response_id: The ID of the previous response.
            input_items: The tool results to provide as input.
            tool_defs: The tool definitions to maintain.

        Returns:
            A dictionary of arguments for the OpenAI API.
        """
        kwargs: dict[str, Any] = {
            "model": config.model,
            "previous_response_id": previous_response_id,
            "input": input_items,
            "tools": tool_defs,
            "tool_choice": "auto",
        }
        self._apply_openai_params(kwargs, config)
        return kwargs

    def _update_limit_from_success_headers(self, headers: dict[str, str]) -> None:
        """Updates the internal rate limiter based on OpenAI response headers.

        Args:
            headers: The response headers from the API.
        """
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

        if rr is not None and rr <= 1 and reset_requests is not None:
            delays.append(reset_requests)
        if rt is not None and rt <= 256 and reset_tokens is not None:
            delays.append(reset_tokens)

        if delays:
            self._limiter.defer_for(max(delays))

    def _sleep_for_rate_limit_error(
        self,
        exc: openai.APIStatusError,
        attempt: int,
    ) -> None:
        """Calculates and executes a sleep period after a rate limit error.

        Args:
            exc: The API status error encountered.
            attempt: The current retry attempt number.
        """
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
            wait_seconds = min(60.0, (2**attempt) + random.random())

        self._limiter.defer_for(wait_seconds)
        self._limiter.wait()

    def _create_response_with_retries(self, kwargs: dict[str, Any]) -> Any:
        """Executes an OpenAI API request with integrated retries and rate limiting.

        Args:
            kwargs: The arguments for the API request.

        Returns:
            The parsed response from OpenAI.

        Raises:
            RuntimeError: If the request fails after exhausting all retry attempts.
        """
        backoff = _BackoffState()

        for _ in range(self._max_attempts):
            self._limiter.wait()

            try:
                raw_response = self._client.responses.with_raw_response.create(**kwargs)
                self._update_limit_from_success_headers(dict(raw_response.headers))
                return raw_response.parse()

            except openai.RateLimitError as exc:
                self._sleep_for_rate_limit_error(exc, backoff.attempt)
                backoff.next_delay_seconds()

            except openai.APIConnectionError:
                delay = backoff.next_delay_seconds()
                time.sleep(delay)

            except openai.APIStatusError:
                raise

        raise RuntimeError("OpenAI request failed after exhausting retries.")

    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        """Generates a response for a given prompt.

        Args:
            config: The model configuration.
            request: The prompt request.

        Returns:
            A GenerationResult containing the output text and metadata.
        """
        kwargs = self._build_create_kwargs(config, request)
        response = self._create_response_with_retries(kwargs)

        return GenerationResult(
            text=response.output_text or "",
            metadata=GenerationMetadata(
                stop_reason=normalize_openai_responses_stop_reason(response),
                token_usage=token_usage_from_openai_response(response),
                raw_finish_reason=raw_openai_responses_finish_reason(response),
            ),
        )

    def generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int,
    ) -> AgenticOutput:
        """Executes a tool-use loop and returns the final result.

        Args:
            config: The model configuration.
            request: The prompt request.
            tools: The tools available for the model to use.
            tool_executor: A callback to execute a tool call.
            max_tool_iterations: Maximum number of tool-calling cycles.

        Returns:
            The final agentic output.

        Raises:
            RuntimeError: If the tool generation produced no output.
        """
        _, _, _, output = collect_generation_stream(
            self.stream_generate_with_tools(
                config,
                request,
                tools=tools,
                tool_executor=tool_executor,
                max_tool_iterations=max_tool_iterations,
            )
        )
        if output is None:
            raise RuntimeError("OpenAI tool generation produced no agentic output.")
        return output

    def stream_generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams a tool-use generation loop.

        Args:
            config: The model configuration.
            request: The prompt request.
            tools: The tools available for the model to use.
            tool_executor: A callback to execute a tool call.
            max_tool_iterations: Maximum number of tool-calling cycles.

        Yields:
            GenerationStreamEvents representing thinking, tool calls, and final output.
        """
        state = AgenticRunState()

        first_kwargs = self._build_tool_create_kwargs(
            config,
            request,
            tools=tools,
        )
        tool_defs = list(first_kwargs["tools"])

        response = self._create_response_with_retries(first_kwargs)
        tool_iterations = 0

        while True:
            for thought in self._responses_thinking_texts(response):
                step = state.record_thinking(thought)
                if step is not None:
                    yield step_event(step)

            state.add_usage(token_usage_from_openai_response(response))
            output_text = self._responses_output_text(response)
            tool_calls = self._response_function_calls(response)

            if not tool_calls:
                state.set_stop_reason(
                    normalize_openai_responses_stop_reason(response),
                    raw_finish_reason=raw_openai_responses_finish_reason(response),
                )
                output = state.finish(final_text=output_text)
                yield output_event(
                    SelectedOutput(
                        content=output.finalOutput,
                        best_effort=output.finalOutputBestEffort,
                        source=output.finalOutputSource or "model_stop",
                    ),
                    result=True,
                    duration=output.duration,
                )
                yield metadata_event(output.metadata)
                return

            output_step = state.record_output(output_text)
            if output_step is not None:
                yield step_event(output_step)

            if tool_iterations >= max_tool_iterations:
                state.set_stop_reason(
                    StopReason.MAX_TOOL_CALLS,
                    raw_finish_reason=raw_openai_responses_finish_reason(response),
                )
                output = state.finish(final_text=output_text)
                yield output_event(
                    SelectedOutput(
                        content=output.finalOutput,
                        best_effort=output.finalOutputBestEffort,
                        source=output.finalOutputSource or "best_effort_extracted_output",
                    ),
                    result=True,
                    duration=output.duration,
                )
                yield metadata_event(output.metadata)
                return

            tool_output_items: list[dict[str, Any]] = []

            for index, tool_call in enumerate(tool_calls, start=1):
                tool_name = str(self._response_item_get(tool_call, "name", "") or "")
                raw_arguments = (
                    self._response_item_get(tool_call, "arguments", "{}") or "{}"
                )
                call_id = (
                    self._response_item_get(tool_call, "call_id")
                    or self._response_item_get(tool_call, "id")
                    or f"tool_call_{tool_iterations + 1}_{index}"
                )

                arguments = parse_tool_arguments(raw_arguments)

                yield step_event(
                    state.record_tool_call(
                        call_id=call_id,
                        name=tool_name,
                        arguments=arguments,
                    )
                )

                tool_result = execute_tool_safely(
                    tool_executor=tool_executor,
                    call=ToolCall(
                        call_id=call_id,
                        name=tool_name,
                        arguments=arguments,
                    ),
                )

                yield step_event(state.record_tool_result(tool_result))
                tool_output_items.append(
                    responses_function_call_output_item(tool_result)
                )

            previous_response_id = getattr(response, "id", None)
            if not previous_response_id:
                raise RuntimeError(
                    "OpenAI Responses tool loop requires response.id. "
                    "Do not create tool-loop responses with store=False."
                )

            tool_iterations += 1

            follow_up_kwargs = self._build_tool_follow_up_kwargs(
                config,
                previous_response_id=previous_response_id,
                input_items=tool_output_items,
                tool_defs=tool_defs,
            )
            response = self._create_response_with_retries(follow_up_kwargs)

    @staticmethod
    def _as_responses_tool(tool: ToolSpec) -> dict[str, Any]:
        """
        ToolSpec.as_openai_tool() is already used by llama-server for
        Chat Completions-style tools:

            {
              "type": "function",
              "function": {
                "name": "...",
                "description": "...",
                "parameters": {...}
              }
            }

        The Responses API expects the function fields at the top level:

            {
              "type": "function",
              "name": "...",
              "description": "...",
              "parameters": {...}
            }
        """
        raw = tool.as_openai_tool()

        function = raw.get("function")
        if raw.get("type") == "function" and isinstance(function, dict):
            converted: dict[str, Any] = {
                "type": "function",
                "name": function["name"],
                "parameters": function.get(
                    "parameters",
                    {"type": "object", "properties": {}},
                ),
            }

            if function.get("description") is not None:
                converted["description"] = function["description"]

            if function.get("strict") is not None:
                converted["strict"] = function["strict"]

            return converted

        return raw

    @classmethod
    def _response_function_calls(cls, response: Any) -> list[Any]:
        """Extracts function calls from an OpenAI response.

        Args:
            response: The response object from the API.

        Returns:
            A list of function call items.
        """
        return [
            item
            for item in list(getattr(response, "output", None) or [])
            if cls._response_item_get(item, "type") == "function_call"
        ]

    @staticmethod
    def _response_item_get(item: Any, key: str, default: Any = None) -> Any:
        """Safely retrieves a value from a response item (dict or object).

        Args:
            item: The response item.
            key: The key or attribute to retrieve.
            default: The value to return if the key is not found.

        Returns:
            The value associated with the key, or the default.
        """
        if isinstance(item, dict):
            return item.get(key, default)
        return getattr(item, key, default)

    @classmethod
    def _responses_output_text(cls, response: Any) -> str:
        """Extracts the final output text from an OpenAI response.

        Args:
            response: The response object from the API.

        Returns:
            The stripped output text.
        """
        return (getattr(response, "output_text", "") or "").strip()

    @classmethod
    def _responses_thinking_texts(cls, response: Any) -> list[str]:
        """Extracts thinking and reasoning texts from an OpenAI response.

        Args:
            response: The response object from the API.

        Returns:
            A list of unique thinking/reasoning text segments.
        """
        thoughts: list[str] = []
        seen: set[str] = set()

        def add(value: Any) -> None:
            if not value:
                return

            text = str(value).strip()
            if not text or text in seen:
                return

            seen.add(text)
            thoughts.append(text)

        for item in list(getattr(response, "output", None) or []):
            item_type = cls._response_item_get(item, "type")

            if item_type in {"reasoning", "thinking"}:
                add(cls._response_item_get(item, "summary"))
                add(cls._response_item_get(item, "text"))
                add(cls._response_item_get(item, "content"))

        return thoughts
