from __future__ import annotations

"""OpenAI-compatible client for llama-server.

This module provides the LlamaServerClient which handles interaction with a llama-server
instance, supporting both simple text generation and agentic tool-use loops.
"""

import json
import os
import re
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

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
from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
)
from uml_generator.inference.clients.agentic_tools import (
    AgenticRunState,
    execute_tool_safely,
    normalize_chat_finish_reason,
    parse_tool_arguments,
    token_usage_from_chat_completion,
)
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.output_selection import SelectedOutput, select_generation_output
from uml_generator.inference.streaming import (
    collect_generation_stream,
    metadata_event,
    output_event,
    step_event,
)

# G13: token deltas are coalesced into one `delta` event at most every this many seconds.
DELTA_FLUSH_SECONDS = 0.1

if TYPE_CHECKING:
    # Only the replication CLI passes a manager; services use the external mode.
    from uml_generator.inference.llama_server_process import LlamaServerManager

# Re-exported for existing callers; defined in `uml_generator.env`.
from uml_generator.env import (  # noqa: E402
    LLAMA_CPP_API_KEY_VARIABLE,
    LLAMA_CPP_BASE_URL_VARIABLE,
    normalize_openai_base_url,
)



class LlamaServerClient(InferenceClient):
    """OpenAI-compatible client for llama-server.

    This client can either:
    - connect to an already-running llama-server via base_url, or
    - use LlamaServerManager to start/restart llama-server based on ModelConfig.

    Tool execution stays in Python. llama-server only exposes model-native tool
    calls as OpenAI-style message.tool_calls.
    """

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8080/v1",
        api_key: str = "local-not-needed",
        model_override: str | None = None,
        max_retries: int = 0,
        request_timeout: float | None = None,
        enable_thinking: bool = False,
        preserve_thinking: bool = False,
        parse_tool_calls: bool = True,
        reasoning_format: str | None = "deepseek",
        server_manager: LlamaServerManager | None = None,
        stream_tokens: bool = False,
    ) -> None:
        """Initialize the LlamaServerClient.

        Args:
            base_url: The base URL of the llama-server API.
            api_key: API key for authentication (usually not needed for local server).
            model_override: Optional override for the model name used in requests.
            max_retries: Number of retries for failed requests.
            request_timeout: Timeout for API requests.
            enable_thinking: Whether to enable thinking/reasoning capabilities.
            preserve_thinking: Whether to preserve thinking blocks in the output.
            parse_tool_calls: Whether to let the server parse tool calls.
            reasoning_format: The format for reasoning (e.g., 'deepseek').
            server_manager: Manager to handle the llama-server process lifecycle.
            stream_tokens: Stream chat generations token by token in ``stream_generate`` (``delta``
                events; closing the stream aborts the request, so llama-server stops generating).
                Off by default: the ICSA runs use ``generate`` and the inherited, blocking
                ``stream_generate``; the services switch it on.
        """
        self._base_url = base_url.rstrip("/")
        self._active_base_url = self._base_url
        self._api_key = api_key
        self._max_retries = max_retries
        self._request_timeout = request_timeout

        self._client = self._make_openai_client(self._active_base_url)
        self._server_manager = server_manager

        self._model_override = model_override
        self._enable_thinking = enable_thinking
        self._preserve_thinking = preserve_thinking
        self._parse_tool_calls = parse_tool_calls
        self._reasoning_format = reasoning_format
        self._stream_tokens = stream_tokens
        # Per thread: the services share one client across concurrent requests.
        self._local = threading.local()

    @classmethod
    def from_env(
        cls,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> LlamaServerClient:
        """Creates a client in external mode for the configured llama.cpp endpoint.

        The endpoint is a llama-server or a llama-swap proxy. The real model name of each
        config is sent in the `model` field, which llama-swap uses to route the request.
        No local server process is started.

        Args:
            base_url: The endpoint URL; defaults to `LLAMA_CPP_BASE_URL`.
            api_key: The bearer token; defaults to `LLAMA_CPP_API_KEY`.
            **kwargs: Further constructor arguments (timeouts, thinking defaults, ...).

        Returns:
            A LlamaServerClient without a server manager.

        Raises:
            ValueError: If no endpoint URL is configured.
        """
        base_url = base_url or os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
        if not base_url:
            raise ValueError(
                f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set: no llama.cpp endpoint configured."
            )
        api_key = api_key or os.environ.get(LLAMA_CPP_API_KEY_VARIABLE) or "local-not-needed"

        if kwargs.get("server_manager") is not None:
            raise ValueError("LlamaServerClient.from_env creates an external-mode client.")

        return cls(
            base_url=normalize_openai_base_url(base_url),
            api_key=api_key,
            **kwargs,
        )

    def generation_info(self) -> dict[str, Any] | None:
        """Details of the endpoint and the model that served this thread's last generation."""
        return getattr(self._local, "generation_info", None)

    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        """Generate a response from the model.

        Args:
            config: Configuration for the model.
            request: The prompt request containing messages or prompt text.

        Returns:
            The result of the generation including text, thoughts, and metadata.
        """
        client = self._client_for_config(config)

        if request.messages is None and request.prompt_text is not None:
            return self._generate_text_completion(client, config, request.prompt_text)

        messages = self._messages_from_request(request)

        response = client.chat.completions.create(
            model=self._model_name(config),
            messages=messages,
            **self._generation_kwargs(config),
        )
        self._record_generation_info(config, response, endpoint="chat/completions")

        choice = response.choices[0]
        message = choice.message

        return GenerationResult(
            text=self._assistant_output_text(message),
            thoughts=self._extract_thinking(message),
            metadata=GenerationMetadata(
                stop_reason=normalize_chat_finish_reason(choice.finish_reason),
                token_usage=token_usage_from_chat_completion(response),
                raw_finish_reason=choice.finish_reason,
            ),
        )

    def stream_generate(
        self,
        config: ModelConfig,
        request: PromptRequest,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams a chat generation token by token (G13) when ``stream_tokens`` is on.

        Yields ``delta`` events (``{"channel": "thinking" | "output", "content": str}``, coalesced)
        while the model generates, then exactly what the blocking implementation yields: the
        thinking events, the final ``output`` and ``metadata``. Closing the generator early closes
        the HTTP response, which makes llama-server stop the generation (G14). Text completions
        and ``stream_tokens=False`` use the blocking path.
        """
        if not self._stream_tokens or request.messages is None:
            yield from super().stream_generate(config, request)
            return

        client = self._client_for_config(config)
        response = yield from self._chat_turn(client, config, self._messages_from_request(request))
        info = self._record_generation_info(config, response, endpoint="chat/completions")
        choice = response.choices[0]
        message = choice.message
        metadata = GenerationMetadata(
            stop_reason=normalize_chat_finish_reason(choice.finish_reason),
            token_usage=token_usage_from_chat_completion(response),
            raw_finish_reason=choice.finish_reason,
        )
        for thought in self._extract_thinking(message):
            yield GenerationStreamEvent(type="thinking", data={"content": thought})
        selected = select_generation_output(
            final_text=self._assistant_output_text(message), stop_reason=metadata.stop_reason,
        )
        yield output_event(selected, result=True)
        yield metadata_event(metadata, generation_info=info)

    def _chat_turn(
        self,
        client: OpenAI,
        config: ModelConfig,
        messages: list[dict[str, Any]],
        **extra: Any,
    ) -> Iterator[GenerationStreamEvent]:
        """One chat completion; returns (via ``yield from``) a response-shaped object.

        Blocking unless ``stream_tokens`` is on: then the completion is streamed, coalesced ``delta``
        events are yielded on the way, and the response is rebuilt from the chunks (content,
        reasoning, tool calls assembled from their fragments, finish reason, usage, served model).
        Closing the generator closes the HTTP response, so llama-server stops generating (G14).
        """
        if not self._stream_tokens:
            return client.chat.completions.create(
                model=self._model_name(config),
                messages=messages,
                **extra,
                **self._generation_kwargs(config),
            )

        stream = client.chat.completions.create(
            model=self._model_name(config),
            messages=messages,
            stream=True,
            stream_options={"include_usage": True},
            **extra,
            **self._generation_kwargs(config),
        )
        content: list[str] = []
        reasoning: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        pending: dict[str, list[str]] = {"thinking": [], "output": []}
        finish_reason: str | None = None
        usage: Any = None
        model: str | None = None
        fingerprint: str | None = None
        last_flush = time.monotonic()

        def flush() -> Iterator[GenerationStreamEvent]:
            for channel, parts in pending.items():
                if parts:
                    yield GenerationStreamEvent(type="delta", data={"channel": channel, "content": "".join(parts)})
                    parts.clear()

        try:
            for chunk in stream:
                model = getattr(chunk, "model", None) or model
                fingerprint = getattr(chunk, "system_fingerprint", None) or fingerprint
                if getattr(chunk, "usage", None) is not None:
                    usage = chunk.usage
                for choice in getattr(chunk, "choices", None) or []:
                    delta = choice.delta
                    thought = _delta_reasoning(delta)
                    if thought:
                        reasoning.append(thought)
                        pending["thinking"].append(thought)
                    text = getattr(delta, "content", None)
                    if text:
                        content.append(text)
                        pending["output"].append(text)
                    for fragment in getattr(delta, "tool_calls", None) or []:
                        _merge_tool_call_fragment(calls, fragment)
                    if choice.finish_reason:
                        finish_reason = choice.finish_reason
                now = time.monotonic()
                if now - last_flush >= DELTA_FLUSH_SECONDS:
                    last_flush = now
                    yield from flush()
            yield from flush()
        finally:
            stream.close()  # also on GeneratorExit: drops the connection, llama-server aborts (G14)

        tool_calls = [
            SimpleNamespace(
                id=call["id"], type="function",
                function=SimpleNamespace(name=call["name"], arguments=call["arguments"]),
            )
            for _, call in sorted(calls.items())
        ]
        message = SimpleNamespace(
            content="".join(content), reasoning_content="".join(reasoning) or None,
            tool_calls=tool_calls or None, model_extra={},
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
            usage=usage, model=model, system_fingerprint=fingerprint,
        )

    def _generate_text_completion(
        self,
        client: OpenAI,
        config: ModelConfig,
        prompt_text: str,
    ) -> GenerationResult:
        """Runs a raw text completion (`/v1/completions`), without any chat template.

        Text prompts are meant for pre-trained models, so they are sent as they are; the GBNF
        grammar (GCD) goes in the request's `grammar` field, as on the chat path.

        Args:
            client: The OpenAI client of the endpoint.
            config: The model configuration.
            prompt_text: The rendered completion prompt.

        Returns:
            The generation result.
        """
        response = client.completions.create(
            model=self._model_name(config),
            prompt=prompt_text,
            **self._generation_kwargs(config, chat=False),
        )
        self._record_generation_info(config, response, endpoint="completions")

        choice = response.choices[0]

        return GenerationResult(
            text=choice.text or "",
            metadata=GenerationMetadata(
                stop_reason=normalize_chat_finish_reason(choice.finish_reason),
                token_usage=token_usage_from_chat_completion(response),
                raw_finish_reason=choice.finish_reason,
            ),
        )

    def _record_generation_info(
        self,
        config: ModelConfig,
        response: Any,
        *,
        endpoint: str,
    ) -> dict[str, Any]:
        """Stores what served the last request, for the run records (`generation_info`)."""
        info = {
            "backend": "llama-server",
            "base_url": self._active_base_url,
            "endpoint": endpoint,
            "requested_model": self._model_name(config),
            "served_model": getattr(response, "model", None),
            "system_fingerprint": getattr(response, "system_fingerprint", None),
        }
        self._local.generation_info = info
        return info

    def generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int = 4,
    ) -> AgenticOutput:
        """Generate a response using tools in a synchronous loop.

        Args:
            config: Configuration for the model.
            request: The prompt request.
            tools: List of tool specifications available to the model.
            tool_executor: Callable to execute the requested tool calls.
            max_tool_iterations: Maximum number of tool-use iterations.

        Returns:
            The final agentic output after tool loops are complete.

        Raises:
            RuntimeError: If the generation produces no agentic output.
        """
        _, _, output = collect_generation_stream(
            self.stream_generate_with_tools(
                config,
                request,
                tools=tools,
                tool_executor=tool_executor,
                max_tool_iterations=max_tool_iterations,
            )
        )
        if output is None:
            raise RuntimeError(
                "llama-server tool generation produced no agentic output."
            )
        return output

    def stream_generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int = 4,
    ) -> Iterator[GenerationStreamEvent]:
        """Stream a generation process that may involve multiple tool calls.

        Args:
            config: Configuration for the model.
            request: The prompt request.
            tools: List of tool specifications available to the model.
            tool_executor: Callable to execute the requested tool calls.
            max_tool_iterations: Maximum number of tool-use iterations.

        Yields:
            Events describing thinking steps, tool calls, results, and final output.

        Raises:
            ValueError: If the request does not contain chat messages.
        """
        if request.messages is None:
            raise ValueError(
                "LlamaServerClient.stream_generate_with_tools requires a chat PromptRequest."
            )

        state = AgenticRunState()

        client = self._client_for_config(config)
        messages = self._messages_from_request(request)
        tool_defs = [tool.as_openai_tool() for tool in tools]

        tool_iterations = 0
        last_chance_without_tools = False

        while True:
            # Streams the turn (`delta` events, abort on close) when stream_tokens is on; otherwise the
            # same blocking call as before (ICSA agentic runs).
            response = yield from self._chat_turn(
                client, config, messages,
                tools=[] if last_chance_without_tools else tool_defs,
                tool_choice="none" if last_chance_without_tools else "auto",
            )
            info = self._record_generation_info(config, response, endpoint="chat/completions")

            choice = response.choices[0]
            message = choice.message
            tool_calls = list(message.tool_calls or [])

            state.add_usage(token_usage_from_chat_completion(response))

            for thought in self._extract_thinking(message):
                step = state.record_thinking(thought)
                if step is not None:
                    yield step_event(step)

            output_text = self._assistant_output_text(message)

            print("[agentic][llama-server] LLM response received")
            print(f"[agentic][llama-server] finish_reason={choice.finish_reason!r}")
            print(f"[agentic][llama-server] tool_calls={len(tool_calls)}")

            if not tool_calls:
                state.set_stop_reason(
                    normalize_chat_finish_reason(choice.finish_reason),
                    raw_finish_reason=choice.finish_reason,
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
                yield metadata_event(output.metadata, generation_info=info)
                return

            output_step = state.record_output(output_text)
            if output_step is not None:
                yield step_event(output_step)

            if tool_iterations >= max_tool_iterations:
                if not last_chance_without_tools:
                    last_chance_without_tools = True
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "You have reached the tool call limit. "
                                "Do not call any tools. Provide the final answer directly."
                            ),
                        }
                    )
                    continue

                state.set_stop_reason(
                    StopReason.MAX_TOOL_CALLS,
                    raw_finish_reason=choice.finish_reason,
                )
                output = state.finish(final_text=output_text)
                yield output_event(
                    SelectedOutput(
                        content=output.finalOutput,
                        best_effort=output.finalOutputBestEffort,
                        source=output.finalOutputSource
                        or "best_effort_extracted_output",
                    ),
                    result=True,
                    duration=output.duration,
                )
                yield metadata_event(output.metadata, generation_info=info)
                return

            messages.append(
                {
                    "role": "assistant",
                    "content": message.content or "",
                    "tool_calls": [
                        self._tool_call_to_openai_message_dict(tool_call)
                        for tool_call in tool_calls
                    ],
                }
            )

            for index, tool_call in enumerate(tool_calls, start=1):
                function = tool_call.function
                tool_name = function.name
                raw_arguments = function.arguments or "{}"
                call_id = tool_call.id or f"tool_call_{tool_iterations + 1}_{index}"

                print(f"[agentic][llama-server] tool_call[{index}].name={tool_name!r}")
                print(
                    "[agentic][llama-server] "
                    f"tool_call[{index}].arguments={raw_arguments!r}"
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

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": tool_name,
                        "content": json.dumps(
                            tool_result.content,
                            ensure_ascii=False,
                        ),
                    }
                )

            tool_iterations += 1

    @staticmethod
    def _extract_thinking(message: Any) -> list[str]:
        """Extract thinking/reasoning content from a model message.

        Args:
            message: The message object returned by the OpenAI client.

        Returns:
            A list of extracted thinking strings.
        """
        thoughts: list[str] = []
        seen: set[str] = set()

        def add(value: Any) -> None:
            if not value:
                return

            text = str(value).strip()
            if not text:
                return

            if text in seen:
                return

            seen.add(text)
            thoughts.append(text)

        # Direct field, if exposed by the SDK.
        add(getattr(message, "reasoning_content", None))

        # Extra fields, where llama-server/OpenAI-compatible responses often store it.
        extra = getattr(message, "model_extra", None) or {}
        for key in ("reasoning_content", "reasoning", "thinking"):
            add(extra.get(key))

        # Optional fallback for preserved <think>...</think> blocks in content.
        content = message.content or ""
        for match in re.finditer(r"<think>(.*?)</think>", content, flags=re.DOTALL):
            add(match.group(1))

        return thoughts

    @staticmethod
    def _assistant_output_text(message: Any) -> str:
        """Extract the final assistant output text, stripping thinking blocks.

        Args:
            message: The message object from the OpenAI client.

        Returns:
            The cleaned output text.
        """
        return LlamaServerClient._strip_thinking(message.content or "")

    @staticmethod
    def _strip_thinking(text: str) -> str:
        """Remove <think> blocks from a text string.

        Args:
            text: The text to strip.

        Returns:
            The text without thinking blocks, stripped of leading/trailing whitespace.
        """
        return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

    def _client_for_config(self, config: ModelConfig) -> OpenAI:
        """Get or create an OpenAI client suitable for the given configuration.

        Args:
            config: The model configuration.

        Returns:
            An initialized OpenAI client.
        """
        if self._server_manager is None:
            return self._client

        base_url = self._server_manager.ensure_running(config).rstrip("/")

        if base_url != self._active_base_url:
            self._active_base_url = base_url
            self._client = self._make_openai_client(base_url)

        return self._client

    def _make_openai_client(self, base_url: str) -> OpenAI:
        """Create a new OpenAI client instance.

        Args:
            base_url: The base URL to use for the client.

        Returns:
            A new OpenAI client.
        """
        return OpenAI(
            base_url=base_url,
            api_key=self._api_key,
            max_retries=self._max_retries,
            timeout=self._request_timeout,
        )

    def _model_name(self, config: ModelConfig) -> str:
        """Determine the model name to use for the request.

        Args:
            config: The model configuration.

        Returns:
            The model name string.
        """
        return self._model_override or config.model or "local"

    def _messages_from_request(self, request: PromptRequest) -> list[dict[str, Any]]:
        """Convert a PromptRequest into a list of OpenAI-style messages.

        Args:
            request: The prompt request.

        Returns:
            A list of message dictionaries.

        Raises:
            ValueError: If the request is invalid (no messages and no prompt_text).
        """
        if request.messages is not None:
            return [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ]

        if request.prompt_text is not None:
            return [{"role": "user", "content": request.prompt_text}]

        raise ValueError("Invalid PromptRequest.")

    def _generation_kwargs(
        self,
        config: ModelConfig,
        *,
        chat: bool = True,
    ) -> dict[str, Any]:
        """Build generation arguments based on the model configuration.

        Args:
            config: The model configuration.
            chat: Whether the arguments are for a chat completion (True) or a text
                completion (False).

        Returns:
            A dictionary of keyword arguments for the completion call.
        """
        params = config.llamacpp

        kwargs: dict[str, Any] = {
            "temperature": 0.0,
            "extra_body": self._extra_body(params, chat=chat),
        }

        if params is not None:
            if params.temperature is not None:
                kwargs["temperature"] = params.temperature

            if params.max_new_tokens is not None:
                kwargs["max_tokens"] = params.max_new_tokens

            if params.stop is not None:
                kwargs["stop"] = params.stop

        return kwargs

    def _extra_body(
        self,
        params: LlamaCPPParams | None,
        *,
        chat: bool = True,
    ) -> dict[str, Any]:
        """Construct the extra_body parameter for llama-server.

        The sampling fields and the GBNF `grammar` are sent on both paths. The chat-template
        fields (thinking, tool-call parsing, reasoning format) only on the chat path.

        Args:
            params: Optional LlamaCPP parameters.
            chat: Whether the body is for a chat completion.

        Returns:
            A dictionary containing server-specific parameters.

        Raises:
            ValueError: If grammar_constrained_generation is True but grammar_path is missing.
        """
        parse_tool_calls = self._parse_tool_calls
        enable_thinking = self._enable_thinking
        preserve_thinking = self._preserve_thinking
        reasoning_format = self._reasoning_format

        if params is not None:
            parse_tool_calls = getattr(params, "parse_tool_calls", None)
            if parse_tool_calls is None:
                parse_tool_calls = self._parse_tool_calls

            enable_thinking = getattr(params, "enable_thinking", None)
            if enable_thinking is None:
                enable_thinking = self._enable_thinking

            preserve_thinking = getattr(params, "preserve_thinking", None)
            if preserve_thinking is None:
                preserve_thinking = self._preserve_thinking

            reasoning_format = (
                getattr(params, "server_reasoning_format", None)
                or self._reasoning_format
            )

        extra_body: dict[str, Any] = {}

        if chat:
            extra_body["parse_tool_calls"] = parse_tool_calls
            extra_body["chat_template_kwargs"] = {
                "enable_thinking": enable_thinking,
                "preserve_thinking": preserve_thinking,
            }

            if reasoning_format is not None:
                extra_body["reasoning_format"] = reasoning_format

        if params is not None:
            if params.top_k is not None:
                extra_body["top_k"] = params.top_k

            if params.repeat_penalty is not None:
                extra_body["repeat_penalty"] = params.repeat_penalty

            if params.repeat_last_n is not None:
                extra_body["repeat_last_n"] = params.repeat_last_n

            if params.grammar_constrained_generation:
                if not params.grammar_path:
                    raise ValueError(
                        "grammar_constrained_generation=True requires llamacpp.grammar_path"
                    )
                extra_body["grammar"] = Path(params.grammar_path).read_text(
                    encoding="utf-8"
                )

        return extra_body

    @staticmethod
    def _tool_call_to_openai_message_dict(tool_call: Any) -> dict[str, Any]:
        """Convert a tool call object to an OpenAI-compatible message dictionary.

        Args:
            tool_call: The tool call object to convert.

        Returns:
            A dictionary representation of the tool call.
        """
        if hasattr(tool_call, "model_dump"):
            return tool_call.model_dump(exclude_none=True)

        if isinstance(tool_call, dict):
            return tool_call

        return {
            "id": getattr(tool_call, "id", None),
            "type": getattr(tool_call, "type", "function"),
            "function": {
                "name": tool_call.function.name,
                "arguments": tool_call.function.arguments,
            },
        }


def _delta_reasoning(delta: Any) -> str | None:
    """Reasoning text of a streamed chat delta (llama-server: ``reasoning_content``)."""
    value = getattr(delta, "reasoning_content", None)
    if value:
        return str(value)
    extra = getattr(delta, "model_extra", None) or {}
    for key in ("reasoning_content", "reasoning", "thinking"):
        if extra.get(key):
            return str(extra[key])
    return None


def _merge_tool_call_fragment(calls: dict[int, dict[str, Any]], fragment: Any) -> None:
    """Accumulates one streamed tool-call fragment (OpenAI format: keyed by ``index``; the id and name
    arrive once, the JSON arguments in pieces)."""
    index = getattr(fragment, "index", None)
    index = len(calls) if index is None else index
    call = calls.setdefault(index, {"id": None, "name": "", "arguments": ""})
    if getattr(fragment, "id", None):
        call["id"] = fragment.id
    function = getattr(fragment, "function", None)
    if function is not None:
        if getattr(function, "name", None):
            call["name"] += function.name
        if getattr(function, "arguments", None):
            call["arguments"] += function.arguments
