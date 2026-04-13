from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from uml_generator.domains.inference import ChatMessage, PromptRequest
from uml_generator.domains.models import PromptFormat, TaskType
from uml_generator.prompts.jinja_env import get_jinja_environment


@dataclass(frozen=True)
class PromptContext:
    task_type: TaskType
    prompt_format: PromptFormat
    variables: dict[str, Any]


class PromptBuilder(ABC):
    @abstractmethod
    def build(self, context: PromptContext) -> PromptRequest:
        raise NotImplementedError


class JinjaTextPromptBuilder(PromptBuilder):
    def __init__(self, template_by_task: dict[TaskType, str]) -> None:
        self._template_by_task = template_by_task

    def build(self, context: PromptContext) -> PromptRequest:
        if context.prompt_format != PromptFormat.TEXT:
            raise ValueError(
                f"JinjaTextPromptBuilder only supports TEXT format, got {context.prompt_format}."
            )

        template_name = self._template_by_task.get(context.task_type)
        if template_name is None:
            raise ValueError(f"No text template configured for task {context.task_type}.")

        env = get_jinja_environment()
        template = env.get_template(template_name)
        prompt_text = template.render(**context.variables, grammar="mammt")
        return PromptRequest(prompt_text=prompt_text)


class TaskChatPromptBuilder(PromptBuilder):
    """
    Minimal chat builder for both generation and evaluation.
    """

    def build(self, context: PromptContext) -> PromptRequest:
        if context.prompt_format != PromptFormat.CHAT:
            raise ValueError(
                f"TaskChatPromptBuilder only supports CHAT format, got {context.prompt_format}."
            )

        if context.task_type == TaskType.GENERATION:
            return self._build_generation_messages(context.variables)

        if context.task_type == TaskType.EVALUATION:
            return self._build_evaluation_messages(context.variables)

        raise ValueError(f"Unsupported task type: {context.task_type}")

    def _build_generation_messages(self, variables: dict[str, Any]) -> PromptRequest:
        messages: list[ChatMessage] = [
            ChatMessage(
                role="system",
                content=(
                    "You generate PlantUML component diagrams from software system "
                    "specifications. Return only the PlantUML diagram."
                ),
            )
        ]

        few_shot_examples = variables.get("few_shot_examples", [])
        for example in few_shot_examples:
            messages.append(
                ChatMessage(
                    role="user",
                    content=example.reference_text,
                )
            )
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=example.reference_diagram,
                )
            )

        reference_text = variables["reference_text"]
        grammar_prompting = variables.get("grammar_prompting", False)

        user_content = reference_text
        if grammar_prompting:
            user_content += (
                "\n\nThe output must be valid PlantUML for a component diagram."
            )

        messages.append(ChatMessage(role="user", content=user_content))
        return PromptRequest(messages=messages)

    def _build_evaluation_messages(self, variables: dict[str, Any]) -> PromptRequest:
        rubric = variables.get(
            "rubric",
            (
                "Evaluate the candidate diagram with respect to correctness, completeness, "
                "and consistency with the specification."
            ),
        )

        response_schema = {
            "score": "number or null",
            "verdict": "string or null",
            "explanation": "string",
        }

        messages: list[ChatMessage] = [
            ChatMessage(
                role="system",
                content=(
                    "You are an expert evaluator of PlantUML component diagrams. "
                    "Respond only with valid JSON."
                ),
            ),
            ChatMessage(
                role="user",
                content=(
                    f"Rubric:\n{rubric}\n\n"
                    f"System specification:\n{variables['reference_text']}\n\n"
                    f"Candidate diagram:\n{variables['generated_diagram']}\n\n"
                    f"Reference diagram:\n{variables.get('reference_diagram', '')}\n\n"
                    f"Return JSON with this shape:\n{json.dumps(response_schema, indent=2)}"
                ),
            ),
        ]

        return PromptRequest(messages=messages)