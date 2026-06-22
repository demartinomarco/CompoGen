from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any

from openai import OpenAI
from uml_generator.domains.inference import (
    AgenticOutput,
    AgenticStep,
    AgenticToolCall,
    AgenticToolResult,
    PromptRequest,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.llama_server_process import LlamaServerManager


class LlamaServerClient(InferenceClient):
    """
    OpenAI-compatible client for llama-server.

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
    ) -> None:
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

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        client = self._client_for_config(config)
        messages = self._messages_from_request(request)

        response = client.chat.completions.create(
            model=self._model_name(config),
            messages=messages,
            **self._generation_kwargs(config),
        )

        message = response.choices[0].message
        return message.content or ""

    def generate_with_tools(
        self,
        config: ModelConfig,
        request: PromptRequest,
        *,
        tools: Sequence[ToolSpec],
        tool_executor: Callable[[ToolCall], ToolResult],
        max_tool_iterations: int = 4,
    ) -> AgenticOutput:
        if request.messages is None:
            raise ValueError(
                "LlamaServerClient.generate_with_tools requires a chat PromptRequest."
            )

        started_at = time.perf_counter()

        client = self._client_for_config(config)
        messages = self._messages_from_request(request)
        tool_defs = [tool.as_openai_tool() for tool in tools]

        steps: list[AgenticStep] = []
        generated_parts: list[str] = []

        diagram_candidates: list[str] = []
        tool_diagrams_by_call_id: dict[str, str] = {}
        last_valid_diagram: str | None = None

        tool_iterations = 0

        while True:
            response = client.chat.completions.create(
                model=self._model_name(config),
                messages=messages,
                tools=tool_defs,
                tool_choice="auto",
                **self._generation_kwargs(config),
            )

            choice = response.choices[0]
            message = choice.message
            tool_calls = list(message.tool_calls or [])

            generated_text = self._assistant_generated_text(message)
            if generated_text:
                generated_parts.append(generated_text)

                diagram = PlantUMLExtractor.extract_last(generated_text)
                if diagram:
                    diagram_candidates.append(diagram)

            thinking_texts = self._extract_thinking(message)
            for thought in thinking_texts:
                diagram = PlantUMLExtractor.extract_last(thought)
                if diagram:
                    diagram_candidates.append(diagram)

                timestamp = self._utc_now()
                steps.append(
                    AgenticStep(
                        type="thinking",
                        content=thought,
                        timestamp=timestamp,
                    )
                )

            print("[agentic][llama-server] LLM response received")
            print(f"[agentic][llama-server] finish_reason={choice.finish_reason!r}")
            print(f"[agentic][llama-server] tool_calls={len(tool_calls)}")

            if not tool_calls or tool_iterations >= max_tool_iterations:
                final_output = ""

                # 1. Prefer the final assistant content if it contains a diagram.
                if message.content:
                    diagram = PlantUMLExtractor.extract_last(message.content)
                    if diagram:
                        final_output = diagram

                # 2. Otherwise prefer the latest complete diagram generated anywhere
                #    by the model: content, thinking, or tool-call arguments.
                if not final_output:
                    for diagram in reversed(diagram_candidates):
                        if PlantUMLExtractor.is_complete(diagram):
                            final_output = diagram
                            break

                # 3. Otherwise use the last syntax-valid diagram.
                if not final_output and last_valid_diagram:
                    final_output = last_valid_diagram

                # 4. Otherwise use the latest partial diagram.
                if not final_output and diagram_candidates:
                    final_output = diagram_candidates[-1]

                # 5. Final fallback.
                if not final_output:
                    joined_output = self._join_generated_parts(generated_parts)
                    final_output = PlantUMLExtractor.extract(joined_output)

                return AgenticOutput(
                    steps=steps,
                    finalOutput=final_output,
                    duration=int((time.perf_counter() - started_at) * 1000),
                )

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

                arguments = self._parse_tool_arguments(raw_arguments)

                diagram_arg = arguments.get("diagram")
                if isinstance(diagram_arg, str) and diagram_arg.strip():
                    normalized_diagram = PlantUMLExtractor.extract(diagram_arg)
                    tool_diagrams_by_call_id[call_id] = normalized_diagram
                    diagram_candidates.append(normalized_diagram)

                timestamp = self._utc_now()
                steps.append(
                    AgenticStep(
                        type="tool_call",
                        content=AgenticToolCall(
                            id=call_id,
                            name=tool_name,
                            parameters=arguments,
                        ),
                        timestamp=timestamp,
                    )
                )

                tool_result = self._execute_tool_safely(
                    tool_executor=tool_executor,
                    call=ToolCall(
                        call_id=call_id,
                        name=tool_name,
                        arguments=arguments,
                    ),
                )

                generated_parts.append(self._tool_result_text(tool_result))

                if (
                    tool_result.name == "syntax_check"
                    and tool_result.content.get("ok") is True
                    and tool_result.content.get("is_valid") is True
                ):
                    checked_diagram = tool_diagrams_by_call_id.get(call_id)
                    if checked_diagram:
                        last_valid_diagram = checked_diagram

                timestamp = self._utc_now()
                steps.append(
                    AgenticStep(
                        type="tool_result",
                        content=AgenticToolResult(
                            callId=call_id,
                            name=tool_result.name,
                            success=self._success_from_tool_result(tool_result),
                            response=tool_result.content,
                        ),
                        timestamp=timestamp,
                    )
                )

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
    def _utc_now() -> str:
        return (
            datetime.now(timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )

    @staticmethod
    def _success_from_tool_result(result: ToolResult) -> bool:
        if "ok" in result.content:
            return bool(result.content["ok"])
        if "success" in result.content:
            return bool(result.content["success"])
        return "error" not in result.content

    @staticmethod
    def _extract_thinking(message: Any) -> list[str]:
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
    def _strip_thinking(text: str) -> str:
        return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

    @staticmethod
    def _tool_result_text(tool_result: ToolResult) -> str:
        content = json.dumps(
            tool_result.content,
            ensure_ascii=False,
            indent=2,
        )

        return (
            f"<tool_result name={tool_result.name} call_id={tool_result.call_id}>\n"
            f"{content}\n"
            f"</tool_result>"
        )

    def _client_for_config(self, config: ModelConfig) -> OpenAI:
        if self._server_manager is None:
            return self._client

        base_url = self._server_manager.ensure_running(config).rstrip("/")

        if base_url != self._active_base_url:
            self._active_base_url = base_url
            self._client = self._make_openai_client(base_url)

        return self._client

    def _make_openai_client(self, base_url: str) -> OpenAI:
        return OpenAI(
            base_url=base_url,
            api_key=self._api_key,
            max_retries=self._max_retries,
            timeout=self._request_timeout,
        )

    def _model_name(self, config: ModelConfig) -> str:
        return self._model_override or config.model or "local"

    def _messages_from_request(self, request: PromptRequest) -> list[dict[str, Any]]:
        if request.messages is not None:
            return [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ]

        if request.prompt_text is not None:
            return [{"role": "user", "content": request.prompt_text}]

        raise ValueError("Invalid PromptRequest.")

    def _generation_kwargs(self, config: ModelConfig) -> dict[str, Any]:
        params = config.llamacpp

        kwargs: dict[str, Any] = {
            "temperature": 0.0,
            "extra_body": self._extra_body(params),
        }

        if params is not None:
            if params.temperature is not None:
                kwargs["temperature"] = params.temperature

            if params.max_new_tokens is not None:
                kwargs["max_tokens"] = params.max_new_tokens

            if params.stop is not None:
                kwargs["stop"] = params.stop

        return kwargs

    def _extra_body(self, params: LlamaCPPParams | None) -> dict[str, Any]:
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

        extra_body: dict[str, Any] = {
            "parse_tool_calls": parse_tool_calls,
            "chat_template_kwargs": {
                "enable_thinking": enable_thinking,
                "preserve_thinking": preserve_thinking,
            },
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

        return extra_body

    @staticmethod
    def _execute_tool_safely(
        *,
        tool_executor: Callable[[ToolCall], ToolResult],
        call: ToolCall,
    ) -> ToolResult:
        try:
            return tool_executor(call)
        except Exception as exc:
            return ToolResult(
                call_id=call.call_id,
                name=call.name,
                content={
                    "ok": False,
                    "error": type(exc).__name__,
                    "message": str(exc),
                },
            )

    @staticmethod
    def _parse_tool_arguments(raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(raw_arguments, dict):
            return raw_arguments

        try:
            parsed = json.loads(raw_arguments or "{}")
        except json.JSONDecodeError as exc:
            return {
                "diagram": "",
                "_argument_parse_error": str(exc),
                "_raw_arguments": raw_arguments,
            }

        if isinstance(parsed, dict):
            return parsed

        return {"_raw_arguments": parsed}

    @staticmethod
    def _assistant_generated_text(message: Any) -> str:
        """
        Return everything generated by the assistant response:
        - normal assistant content
        - tool-call names and arguments, because those are also model output

        Tool results are intentionally not included here because they are produced
        by local Python tools, not by the LLM.
        """
        parts: list[str] = []

        content = message.content or ""
        if content:
            parts.append(content)

        for tool_call in list(message.tool_calls or []):
            function = tool_call.function
            name = function.name
            arguments = function.arguments or "{}"
            parts.append(f"<tool_call name={name}>\n{arguments}\n</tool_call>")

        return "\n\n".join(parts).strip()

    @staticmethod
    def _join_generated_parts(parts: Sequence[str]) -> str:
        return "\n\n".join(part for part in parts if part).strip()

    @staticmethod
    def _tool_call_to_openai_message_dict(tool_call: Any) -> dict[str, Any]:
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
