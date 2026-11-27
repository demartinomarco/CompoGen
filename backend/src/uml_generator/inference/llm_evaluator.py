from __future__ import annotations

"""Module for performing LLM-based evaluation of UML diagrams.

This module provides the LLMEvaluator class, which uses a Large Language Model (LLM)
to assess whether a generated UML diagram matches a given specification,
potentially using few-shot examples and reference diagrams.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import LLMBinaryResult
from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig, TaskType
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.presets.evaluation.llm_evaluator_units import LLMEvaluationUnit
from uml_generator.prompts.builders import PromptBuilder, PromptContext

EVAL_FEW_SHOTS_PATH = Path("resources/prompt/evaluation/data.jsonl")


@dataclass
class LLMEvaluator:
    """Evaluator that uses an LLM to determine the correctness of a generated diagram.

    Attributes:
        prompt_builder: The builder used to construct prompts for the LLM.
        provider_registry: The registry used to obtain the appropriate LLM client.
    """
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry

    def __call__(
        self,
        eval_config: EvaluationConfig,
        unit: EvaluationUnit,
    ) -> LLMBinaryResult:
        """Evaluates a generated diagram using the configured LLM.

        Args:
            eval_config: Configuration for the evaluation, including model settings.
            unit: The evaluation unit containing the experiment and specification.

        Returns:
            A binary result indicating the LLM's decision and the raw response.

        Raises:
            TypeError: If the provided unit is not an LLMEvaluationUnit.
            ValueError: If the model configuration is missing or not set for evaluation.
        """
        if not isinstance(unit, LLMEvaluationUnit):
            raise TypeError("LLMEvaluator requires LLMEvaluationUnit")

        model_config = eval_config.model_config
        if model_config is None:
            raise ValueError("LLMEvaluator requires eval_config.model_config")

        if model_config.task_type != TaskType.EVALUATION:
            raise ValueError(
                f"LLMEvaluator requires an evaluation config, got {model_config.task_type}"
            )

        return self.judge(
            model_config,
            specification=unit.specification,
            candidate=unit.experiment.generated_diagram,
            eval_type=unit.eval_type,
            reference=unit.reference_diagram,
            reference_id=unit.reference_id,
        )

    def build_request(
        self,
        model_config: ModelConfig,
        *,
        specification: str,
        candidate: str,
        eval_type: str,
        reference: str | None = None,
    ) -> PromptRequest:
        """Renders the judge prompt for one candidate (the candidate is extracted from the raw output).

        Args:
            model_config: The evaluation model configuration.
            specification: The specification text.
            candidate: The raw candidate output.
            eval_type: ``intrinsic`` or ``extrinsic``.
            reference: The reference diagram (extrinsic).

        Returns:
            The prompt request.
        """
        variables = {
            "few_shots": self._load_hardcoded_few_shots(),
            "specification": specification,
            "candidate": PlantUMLExtractor.extract(candidate),
            "extrinsic": eval_type == "extrinsic",
            "reference": reference,
        }

        return self.prompt_builder.build(
            PromptContext(
                task_type=model_config.task_type,
                prompt_format=model_config.prompt_format,
                variables=variables,
            ),
            model_config,
        )

    def judge(
        self,
        model_config: ModelConfig,
        *,
        specification: str,
        candidate: str,
        eval_type: str,
        reference: str | None = None,
        reference_id: str | None = None,
    ) -> LLMBinaryResult:
        """Judges one candidate diagram (single-diagram form of `__call__`, same prompt and parsing).

        Args:
            model_config: The evaluation model configuration.
            specification: The specification text.
            candidate: The raw candidate output.
            eval_type: ``intrinsic`` or ``extrinsic``.
            reference: The reference diagram (extrinsic).
            reference_id: Identifier of the reference, copied into the result.

        Returns:
            The binary result with the raw response and the serialised prompt.
        """
        request = self.build_request(
            model_config,
            specification=specification,
            candidate=candidate,
            eval_type=eval_type,
            reference=reference,
        )

        client = self.provider_registry.get_client(model_config)
        raw_response = client.generate(model_config, request).text
        print("Raw response: " + raw_response)
        prompt = self._serialize_request(request)

        return LLMBinaryResult(
            eval_type=eval_type,
            reference_id=reference_id,
            decision=self._parse_bool(raw_response),
            raw_response=raw_response,
            prompt=prompt,
        )

    @staticmethod
    def _load_hardcoded_few_shots() -> list[dict]:
        """Loads few-shot examples from a JSONL file.

        Returns:
            A list of dictionaries containing the few-shot examples. Returns an empty
            list if the file does not exist.
        """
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
        """Serializes a PromptRequest into a human-readable string.

        Args:
            request: The prompt request to serialize.

        Returns:
            The serialized prompt text.

        Raises:
            ValueError: If the request contains neither prompt_text nor messages.
        """
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return "\n\n".join(
                f"[{message.role}]\n{message.content}" for message in request.messages
            )

        raise ValueError("Invalid PromptRequest.")

    @staticmethod
    def _parse_bool(raw_response: str) -> bool | None:
        """Parses a boolean value from an LLM's raw text response.

        Attempts to extract 'true' or 'false' from the response, handling common
        LLM formatting such as markdown code blocks or prefixes.

        Args:
            raw_response: The raw string response from the LLM.

        Returns:
            True if the response is parsed as true, False if parsed as false,
            and None if no boolean value could be determined.
        """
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
