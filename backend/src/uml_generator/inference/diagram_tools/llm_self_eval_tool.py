from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from uml_generator.domains.inference import PromptRequest, ToolSpec
from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
    ModelHost,
    OpenAIParams,
    PromptFormat,
    TaskType,
)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.schemas import (
    diagram_input_schema,
    extract_diagram_argument,
)
from uml_generator.prompts.builders import JinjaChatPromptBuilder, PromptContext

EVAL_FEW_SHOTS_PATH = Path("resources/prompt/evaluation/data.jsonl")
EVALUATION_TEMPLATE_ROOT = Path("resources/prompt/evaluation")


class LLMSelfEvalCheckTool(DiagramTool):
    name = "llm_self_eval_check"

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=(
                "Ask the same LLM to judge whether a candidate PlantUML component "
                "diagram satisfies the task and matches the hidden reference diagram. "
                "The only argument is the candidate diagram."
            ),
            input_schema=diagram_input_schema(),
        )

    def execute(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        diagram = extract_diagram_argument(arguments)

        if not context.model_config:
            return self._error("No generation model config is available.")
        if not context.provider_registry:
            return self._error("No provider registry is available.")
        if not context.specification:
            return self._error("No specification is available.")
        if not context.reference_diagram:
            return self._error("No hidden reference diagram is available.")

        if context.model_config.model_host not in {ModelHost.OPENAI, ModelHost.LLAMACPP}:
            return self._error(
                "LLM self-evaluation currently supports only OpenAI and llama.cpp server."
            )

        try:
            eval_config = self._make_eval_config(
                context.model_config,
                few_shot_k=context.llm_eval_few_shot_k,
            )
            request = self._build_request(
                eval_config,
                specification=context.specification,
                candidate=PlantUMLExtractor.extract(diagram),
                reference=context.reference_diagram,
            )
            client = context.provider_registry.get_client(eval_config)
            result = client.generate(eval_config, request)
            raw_response = result.text
            decision = self._parse_bool(raw_response)
        except Exception as exc:
            return self._error(f"{type(exc).__name__}: {exc}")

        return {
            "ok": decision is not None,
            "metric": "llm_self_eval",
            "decision": decision,
            "raw_response": raw_response,
            "error": None if decision is not None else "Response was not parseable as true/false.",
            "repair_hint": (
                "If the decision is false, revise the diagram to better satisfy the "
                "specification and hidden reference before returning the final answer."
            ),
        }

    @staticmethod
    def _build_request(
        model_config: ModelConfig,
        *,
        specification: str,
        candidate: str,
        reference: str,
    ) -> PromptRequest:
        builder = JinjaChatPromptBuilder(
            template_path=EVALUATION_TEMPLATE_ROOT / "chat.jsonl.jinja",
            grammar_path=EVALUATION_TEMPLATE_ROOT / "grammar.gbnf",
        )
        variables = {
            "few_shots": _load_few_shots(model_config.few_shot_k),
            "specification": specification,
            "candidate": candidate,
            "extrinsic": True,
            "reference": reference,
        }
        return builder.build(
            PromptContext(
                task_type=model_config.task_type,
                prompt_format=model_config.prompt_format,
                variables=variables,
            ),
            model_config,
        )

    @staticmethod
    def _make_eval_config(config: ModelConfig, *, few_shot_k: int) -> ModelConfig:
        eval_config = replace(
            config,
            task_type=TaskType.EVALUATION,
            prompt_format=PromptFormat.CHAT,
            few_shot_k=max(0, few_shot_k),
            grammar_prompting=False,
            dataset_item="unused-for-evaluation",
            agentic=None,
        )

        if eval_config.model_host == ModelHost.OPENAI:
            return replace(
                eval_config,
                openai=OpenAIParams(temperature=0.0),
                gemini=None,
                mistral=None,
            )

        if eval_config.model_host == ModelHost.LLAMACPP:
            params = eval_config.llamacpp or LlamaCPPParams()
            return replace(
                eval_config,
                llamacpp=replace(
                    params,
                    temperature=0.0,
                    top_k=1,
                    max_new_tokens=16,
                    stop=["."],
                    parse_tool_calls=False,
                    enable_thinking=False,
                    preserve_thinking=False,
                ),
                gemini=None,
                openai=None,
                mistral=None,
            )

        return eval_config

    @staticmethod
    def _parse_bool(raw_response: str) -> bool | None:
        cleaned = raw_response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`").strip()

        cleaned = cleaned.removeprefix("A:").strip()
        cleaned = cleaned.rstrip(".").strip().lower()

        if cleaned == "true":
            return True
        if cleaned == "false":
            return False

        first_token = cleaned.split(maxsplit=1)[0] if cleaned else ""
        if first_token == "true":
            return True
        if first_token == "false":
            return False

        return None

    @staticmethod
    def _error(error: str) -> dict[str, Any]:
        return {
            "ok": False,
            "metric": "llm_self_eval",
            "decision": None,
            "raw_response": "",
            "error": error,
            "repair_hint": None,
        }


def _load_few_shots(limit: int) -> list[dict[str, Any]]:
    if limit <= 0 or not EVAL_FEW_SHOTS_PATH.exists():
        return []

    examples: list[dict[str, Any]] = []
    for line in EVAL_FEW_SHOTS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        examples.append(json.loads(line))
        if len(examples) >= limit:
            break

    return examples
