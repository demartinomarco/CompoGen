from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from uml_generator.domains.models import ModelConfig, TaskType
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import PromptContext, PromptBuilder
from uml_generator.prompts.few_shot import FewShotSelector
from uml_generator.storage.dataset_store import DatasetReference, load_dataset_store


@dataclass
class GenerationExecutor:
    dataset_store: dict[str, DatasetReference]
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry
    few_shot_selector: FewShotSelector
    few_shot_k: int = 2

    def __call__(self, config: ModelConfig) -> tuple[str, str]:
        if config.task_type != TaskType.GENERATION:
            raise ValueError(
                f"GenerationExecutor received non-generation config: {config.task_type}"
            )

        dataset_item = self.dataset_store.get(config.dataset_item)
        if dataset_item is None:
            available = ", ".join(sorted(self.dataset_store.keys()))
            raise KeyError(
                f"Dataset item '{config.dataset_item}' not found. Available items: {available}"
            )

        few_shot_examples: list[DatasetReference] = []
        if config.few_shot:
            few_shot_examples = self.few_shot_selector.select(
                task_type=config.task_type,
                dataset_id=config.dataset_item,
                dataset_store=self.dataset_store,
                k=self.few_shot_k,
                seed=config.seed,
            )

        request = self.prompt_builder.build(
            PromptContext(
                task_type=config.task_type,
                prompt_format=config.prompt_format,
                variables={
                    "reference_text": dataset_item.reference_text,
                    "reference_diagram": dataset_item.reference_diagram,
                    "few_shot_examples": few_shot_examples,
                    "grammar_prompting": config.grammar_prompting,
                    "dataset_id": dataset_item.dataset_id,
                },
            )
        )

        client = self.provider_registry.get_client(config)
        generated_diagram = client.generate(config, request)
        sent_prompt = self._serialize_request(request)

        return generated_diagram, sent_prompt

    @staticmethod
    def from_dataset_root(
        *,
        dataset_root: Path,
        dataset_prefix: str,
        prompt_builder: PromptBuilder,
        provider_registry: ProviderRegistry,
        few_shot_selector: FewShotSelector,
        few_shot_k: int = 2,
    ) -> "GenerationExecutor":
        dataset_store = load_dataset_store(dataset_root, dataset_prefix=dataset_prefix)
        return GenerationExecutor(
            dataset_store=dataset_store,
            prompt_builder=prompt_builder,
            provider_registry=provider_registry,
            few_shot_selector=few_shot_selector,
            few_shot_k=few_shot_k,
        )

    @staticmethod
    def _serialize_request(request) -> str:
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return "\n\n".join(
                f"[{message.role}]\n{message.content}" for message in request.messages
            )

        raise ValueError("Invalid PromptRequest.")