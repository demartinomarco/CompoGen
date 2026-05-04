from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import LLMBinaryResult
from uml_generator.domains.models import TaskType
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.presets.evaluation.llm_evaluator_units import LLMEvaluationUnit
from uml_generator.prompts.builders import PromptBuilder, PromptContext

EVAL_FEW_SHOTS_PATH = Path("resources/prompt/evaluation/data.jsonl")


@dataclass
class LLMEvaluator:
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry

    def __call__(
        self,
        eval_config: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> LLMBinaryResult:
        if not isinstance(unit, LLMEvaluationUnit):
            raise TypeError("LLMEvaluator requires LLMEvaluationUnit")

        model_config = eval_config.model_config
        if model_config is None:
            raise ValueError("LLMEvaluator requires eval_config.model_config")

        if model_config.task_type != TaskType.EVALUATION:
            raise ValueError(
                f"LLMEvaluator requires an evaluation config, got {model_config.task_type}"
            )

        candidate = PlantUMLExtractor.extract(unit.experiment.generated_diagram)

        variables = {
            "few_shots": self._load_hardcoded_few_shots(),
            "specification": unit.specification,
            "candidate": candidate,
            "extrinsic": unit.eval_type == "extrinsic",
            "reference": unit.reference_diagram,
        }

        request = self.prompt_builder.build(
            PromptContext(
                task_type=model_config.task_type,
                prompt_format=model_config.prompt_format,
                variables=variables,
            ),
            model_config,
        )

        client = self.provider_registry.get_client(model_config)
        raw_response = client.generate(model_config, request)
        print("Raw response: " + raw_response)
        prompt = self._serialize_request(request)

        return LLMBinaryResult(
            eval_type=unit.eval_type,
            reference_id=unit.reference_id,
            decision=self._parse_bool(raw_response),
            raw_response=raw_response,
            prompt=prompt,
        )

    @staticmethod
    def _load_hardcoded_few_shots() -> list[dict]:
        if not EVAL_FEW_SHOTS_PATH.exists():
            return []

        examples: list[dict] = []

        for line in EVAL_FEW_SHOTS_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue

            row = json.loads(line)

            examples.append(row)

        return examples

    @staticmethod
    def _serialize_request(request) -> str:
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return "\n\n".join(
                f"[{message.role}]\n{message.content}" for message in request.messages
            )

        raise ValueError("Invalid PromptRequest.")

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
