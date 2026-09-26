from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from uml_generator.domains.models import ModelConfig, TaskType
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import PromptBuilder, PromptContext
from uml_generator.prompts.few_shot import ExampleReference, FewShotSelector
from uml_generator.storage.dataset_store import (
    DatasetStore,
    get_dataset_item,
    get_dataset_store,
)


@dataclass
class GenerationExecutor:
    dataset_store: DatasetStore
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry
    few_shot_selector: FewShotSelector

    def __call__(self, config: ModelConfig) -> tuple[str, str, dict[str, Any] | None]:
        if config.task_type != TaskType.GENERATION:
            raise ValueError(
                f"GenerationExecutor received non-generation config: {config.task_type}"
            )

        dataset_item = get_dataset_item(config.dataset_item)
        if dataset_item is None:
            available = ", ".join(sorted(get_dataset_store().keys()))
            raise KeyError(
                f"Dataset item '{config.dataset_item}' not found. Available items: {available}"
            )

        print("Sampling few-shot examples")
        few_shot_examples: list[ExampleReference] = []
        if config.few_shot_k > 0:
            few_shot_examples = self.few_shot_selector.select(
                task_type=config.task_type,
                dataset_item=dataset_item,
                k=config.few_shot_k,
                seed=config.seed,
            )

        prompt_data = [
            {
                "id": i + 1,
                "specifications": example.specification_text,
                "component": example.diagram,
            }
            for i, example in enumerate(few_shot_examples)
        ]

        prompt_data.append(
            {
                "id": len(prompt_data) + 1,
                "specifications": dataset_item.specification_text,
                "component": None,
            }
        )

        print("Building prompt")
        request = self.prompt_builder.build(
            PromptContext(
                task_type=config.task_type,
                prompt_format=config.prompt_format,
                variables={"data": prompt_data},
            ),
            config,
        )

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)
        print("Starting generation")
        generated_diagram = client.generate(config, request)
        print("Generation done")
        sent_prompt = self._serialize_request(request)

        return generated_diagram, sent_prompt, client.generation_info()

    @staticmethod
    def _serialize_request(request) -> str:
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return "\n\n".join(
                f"[{message.role}]\n{message.content}" for message in request.messages
            )

        raise ValueError("Invalid PromptRequest.")
