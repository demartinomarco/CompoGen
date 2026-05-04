from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from uml_generator.domains.inference import ChatMessage, PromptRequest
from uml_generator.domains.models import ModelConfig, PromptFormat, TaskType
from uml_generator.prompts.jinja_env import get_jinja_environment


@dataclass(frozen=True)
class PromptContext:
    task_type: TaskType
    prompt_format: PromptFormat
    variables: dict[str, Any]


class PromptBuilder(ABC):
    @abstractmethod
    def build(self, context: PromptContext, config: ModelConfig) -> PromptRequest:
        raise NotImplementedError


class JinjaPromptBuilder(PromptBuilder, ABC):
    def __init__(
        self,
        template_path: Path,
        grammar_path: Path | None = None,
    ) -> None:
        self.template_path = template_path
        self.grammar_path = grammar_path

    def _load_grammar(self) -> str | None:
        if self.grammar_path is None:
            return None

        grammar = self.grammar_path.read_text(encoding="utf-8").strip()
        return grammar or None

    def _build_render_variables(
        self,
        context: PromptContext,
        config: ModelConfig,
    ) -> dict[str, Any]:
        variables = dict(context.variables)
        variables["grammar"] = self._load_grammar() if config.grammar_prompting else None
        variables["supports_system_message"] = config.supports_system_prompt
        return variables

    def _render_string(self, context: PromptContext, config: ModelConfig) -> str:
        env = get_jinja_environment(self.template_path.parent)
        template_source = self.template_path.read_text(encoding="utf-8")
        template = env.from_string(template_source)
        render_variables = self._build_render_variables(context, config)
        return template.render(**render_variables).strip()


class JinjaTextPromptBuilder(JinjaPromptBuilder):
    def build(self, context: PromptContext, config: ModelConfig) -> PromptRequest:
        if context.prompt_format != PromptFormat.TEXT:
            raise ValueError(
                f"JinjaTextPromptBuilder only supports TEXT format, got {context.prompt_format}."
            )

        prompt_text = self._render_string(context, config)
        return PromptRequest(prompt_text=prompt_text)


class JinjaChatPromptBuilder(JinjaPromptBuilder):
    def build(self, context: PromptContext, config: ModelConfig) -> PromptRequest:
        if context.prompt_format != PromptFormat.CHAT:
            raise ValueError(
                f"JinjaChatPromptBuilder only supports CHAT format, got {context.prompt_format}."
            )

        rendered = self._render_string(context, config)
        messages = self._parse_jsonl_messages(rendered)

        return PromptRequest(messages=messages)

    def _parse_jsonl_messages(self, rendered_jsonl: str) -> list[ChatMessage]:
        messages: list[ChatMessage] = []

        for line_number, raw_line in enumerate(rendered_jsonl.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid chat template output at line {line_number}: {line}"
                ) from exc

            role = payload.get("role")
            content = payload.get("content")

            if not isinstance(role, str):
                raise ValueError(
                    f"Invalid chat message role at line {line_number}: {payload!r}"
                )
            if not isinstance(content, str):
                raise ValueError(
                    f"Invalid chat message content at line {line_number}: {payload!r}"
                )

            messages.append(ChatMessage(role=role, content=content))

        if not messages:
            raise ValueError("The rendered chat template produced no messages.")

        return messages
