from __future__ import annotations

import json
from dataclasses import dataclass

from uml_generator.domains.evaluation_models import LLMEvaluationOutput
from uml_generator.domains.models import Experiment, ModelConfig, TaskType
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import PromptContext, PromptBuilder
from uml_generator.storage.dataset_store import DatasetReference


@dataclass
class LLMEvaluator:
    evaluator_config: ModelConfig
    dataset_store: dict[str, DatasetReference]
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry
    rubric: str = (
        "Evaluate the candidate diagram for correctness, completeness, consistency "
        "with the specification, and diagram quality."
    )

    def __call__(self, experiment: Experiment) -> LLMEvaluationOutput:
        if self.evaluator_config.task_type != TaskType.EVALUATION:
            raise ValueError(
                f"LLMEvaluator requires an evaluation config, got {self.evaluator_config.task_type}"
            )

        dataset_item = self.dataset_store.get(experiment.model_config.dataset_item)
        if dataset_item is None:
            available = ", ".join(sorted(self.dataset_store.keys()))
            raise KeyError(
                f"Dataset item '{experiment.model_config.dataset_item}' not found. Available items: {available}"
            )

        request = self.prompt_builder.build(
            PromptContext(
                task_type=self.evaluator_config.task_type,
                prompt_format=self.evaluator_config.prompt_format,
                variables={
                    "reference_text": dataset_item.reference_text,
                    "generated_diagram": experiment.generated_diagram,
                    "reference_diagram": dataset_item.reference_diagram,
                    "rubric": self.rubric,
                    "experiment_run_id": experiment.run_id,
                    "experiment_group_id": experiment.group_id,
                },
            )
        )

        client = self.provider_registry.get_client(self.evaluator_config)
        raw_response = client.generate(self.evaluator_config, request)
        prompt = self._serialize_request(request)

        return self._parse_response(raw_response=raw_response, prompt=prompt)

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
    def _parse_response(raw_response: str, prompt: str) -> LLMEvaluationOutput:
        cleaned = raw_response.strip()

        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:].strip()

        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError:
            return LLMEvaluationOutput(
                score=None,
                verdict=None,
                explanation=cleaned,
                raw_response=raw_response,
                prompt=prompt,
            )

        return LLMEvaluationOutput(
            score=payload.get("score"),
            verdict=payload.get("verdict"),
            explanation=str(payload.get("explanation", "")),
            raw_response=raw_response,
            prompt=prompt,
        )