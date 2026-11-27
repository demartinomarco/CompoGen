from __future__ import annotations

"""Module for constructing prompts using templates and context.

This module provides a set of prompt builders that can render templates (e.g., Jinja2)
and format them as either plain text or chat messages based on the requested
prompt format and model configuration.
"""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from uml_generator.domains.inference import ChatMessage, PromptRequest
from uml_generator.domains.models import AgenticMode, ModelConfig, PromptFormat, TaskType
from uml_generator.prompts.jinja_env import get_jinja_environment


@dataclass(frozen=True)
class PromptContext:
    """Data class representing the context for prompt generation.

    Attributes:
        task_type: The type of task being performed.
        prompt_format: The desired output format (TEXT or CHAT).
        variables: A dictionary of variables to be interpolated into the template.
    """
    task_type: TaskType
    prompt_format: PromptFormat
    variables: dict[str, Any]


class PromptBuilder(ABC):
    """Abstract base class for all prompt builders.

    Defines the interface for building a PromptRequest given a context and model config.
    """

    @abstractmethod
    def build(self, context: PromptContext, config: ModelConfig) -> PromptRequest:
        """Builds a prompt request.

        Args:
            context: The context containing task details and variables.
            config: The configuration of the target model.

        Returns:
            A PromptRequest containing the final formatted prompt.
        """
        raise NotImplementedError


class JinjaPromptBuilder(PromptBuilder, ABC):
    """Base class for prompt builders that utilize Jinja2 templates.

    Handles common logic for loading templates, grammar files, and rendering strings.
    """

    def __init__(
        self,
        template_path: Path,
        grammar_path: Path | None = None,
    ) -> None:
        """Initializes the JinjaPromptBuilder.

        Args:
            template_path: Path to the Jinja2 template file.
            grammar_path: Optional path to a grammar file for constrained decoding.
        """
        self.template_path = template_path
        self.grammar_path = grammar_path

    def _load_grammar(self) -> str | None:
        """Loads the grammar from the specified grammar path.

        Returns:
            The stripped content of the grammar file if it exists, otherwise None.
        """
        if self.grammar_path is None:
            return None

        grammar = self.grammar_path.read_text(encoding="utf-8").strip()
        return grammar or None

    def _build_render_variables(
        self,
        context: PromptContext,
        config: ModelConfig,
    ) -> dict[str, Any]:
        """Prepares the variables used for Jinja2 template rendering.

        Args:
            context: The prompt context.
            config: The model configuration.

        Returns:
            A dictionary of variables for rendering.
        """
        variables = dict(context.variables)
        # M1 prompting variables (templates use them only inside conditionals; off = ICSA prompt).
        variables.setdefault("cot", False)
        variables.setdefault("rag_examples", [])
        variables.setdefault("examples_in_system", [])
        # Agentic tool names (the active provider's specs, set by the executor); None = the MCP tools.
        variables.setdefault("agent_tools", None)
        variables["grammar"] = self._load_grammar() if config.grammar_prompting else None
        variables["supports_system_message"] = config.supports_system_prompt
        variables["agentic"] = (
            config.agentic is not None and config.agentic.mode != AgenticMode.OFF
        )
        return variables

    def _render_string(self, context: PromptContext, config: ModelConfig) -> str:
        """Renders the template file into a string.

        Args:
            context: The prompt context.
            config: The model configuration.

        Returns:
            The rendered and stripped template string.
        """
        env = get_jinja_environment(self.template_path.parent)
        template_source = self.template_path.read_text(encoding="utf-8")
        template = env.from_string(template_source)
        render_variables = self._build_render_variables(context, config)
        return template.render(**render_variables).strip()


class JinjaTextPromptBuilder(JinjaPromptBuilder):
    """Prompt builder that renders templates as plain text.
    """

    def build(self, context: PromptContext, config: ModelConfig) -> PromptRequest:
        """Builds a text-based prompt request.

        Args:
            context: The prompt context.
            config: The model configuration.

        Returns:
            A PromptRequest with prompt_text set.

        Raises:
            ValueError: If the prompt_format is not PromptFormat.TEXT.
        """
        if context.prompt_format != PromptFormat.TEXT:
            raise ValueError(
                f"JinjaTextPromptBuilder only supports TEXT format, got {context.prompt_format}."
            )

        prompt_text = self._render_string(context, config)
        return PromptRequest(prompt_text=prompt_text)


class JinjaChatPromptBuilder(JinjaPromptBuilder):
    """Prompt builder that renders templates into a sequence of chat messages.
    """

    def build(self, context: PromptContext, config: ModelConfig) -> PromptRequest:
        """Builds a chat-based prompt request.

        Args:
            context: The prompt context.
            config: The model configuration.

        Returns:
            A PromptRequest with messages set.

        Raises:
            ValueError: If the prompt_format is not PromptFormat.CHAT.
        """
        if context.prompt_format != PromptFormat.CHAT:
            raise ValueError(
                f"JinjaChatPromptBuilder only supports CHAT format, got {context.prompt_format}."
            )

        rendered = self._render_string(context, config)
        messages = self._parse_jsonl_messages(rendered)

        return PromptRequest(messages=messages)

    def _parse_jsonl_messages(self, rendered_jsonl: str) -> list[ChatMessage]:
        """Parses a JSONL string into a list of ChatMessage objects.

        Args:
            rendered_jsonl: The rendered output from the template in JSONL format.

        Returns:
            A list of parsed ChatMessage objects.

        Raises:
            ValueError: If the JSON is invalid, missing required fields, or produces no messages.
        """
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
