# backend/src/uml_generator/inference/generation_executor.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from uml_generator.domains.inference import (
    AgenticOutput,
    ChatMessage,
    PromptRequest,
    ToolCall,
    ToolSpec,
)
from uml_generator.domains.models import (
    AgenticMode,
    ModelConfig,
    TaskType,
)
from uml_generator.inference.diagram_tools import (
    DiagramToolContext,
    DiagramToolProvider,
)
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import PromptBuilder, PromptContext
from uml_generator.prompts.few_shot import ExampleReference, FewShotSelector
from uml_generator.storage.dataset_store import (
    DatasetItem,
    DatasetStore,
    get_dataset_item,
    get_dataset_store,
)

GenerationResult = tuple[str, str]
DetailedGenerationResult = tuple[str, str, AgenticOutput | None]


@dataclass
class GenerationExecutor:
    dataset_store: DatasetStore
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry
    few_shot_selector: FewShotSelector

    def __call__(self, config: ModelConfig) -> tuple[str, str, AgenticOutput | None]:
        request, _ = self._build_generation_request(config)

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)

        print("Starting generation")
        generated_diagram = client.generate(config, request)

        print("Generation done")
        sent_prompt = self._serialize_request(request)

        return generated_diagram, sent_prompt, None

    def _build_generation_request(
        self,
        config: ModelConfig,
    ) -> tuple[PromptRequest, DatasetItem]:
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

        return request, dataset_item

    @staticmethod
    def _serialize_request(request: PromptRequest) -> str:
        if request.prompt_text is not None:
            return request.prompt_text

        if request.messages is not None:
            return "\n\n".join(
                f"[{message.role}]\n{message.content}" for message in request.messages
            )

        raise ValueError("Invalid PromptRequest.")


@dataclass
class AgenticGenerationExecutor(GenerationExecutor):
    tool_provider: DiagramToolProvider = field(default_factory=DiagramToolProvider)

    def __call__(self, config: ModelConfig) -> tuple[str, str, AgenticOutput | None]:
        request, dataset_item = self._build_generation_request(config)

        agentic_mode = config.agentic.mode if config.agentic else AgenticMode.OFF

        if agentic_mode == AgenticMode.OFF:
            print("Initializing LLM")
            client = self.provider_registry.get_client(config)

            print("Starting generation")
            generated_diagram = client.generate(config, request)

            print("Generation done")
            return generated_diagram, self._serialize_request(request), None

        if agentic_mode != AgenticMode.MODEL_TOOLS:
            raise ValueError(f"Unsupported agentic mode: {agentic_mode}")

        if request.prompt_text is not None:
            raise ValueError(
                "AgenticMode.MODEL_TOOLS requires a chat prompt. "
                "Text-completion prompts are not supported because no fallback "
                "JSON tool protocol is implemented."
            )

        agentic_request = self._add_tool_use_instructions(request)

        context = DiagramToolContext(
            reference_diagram=self._select_reference_diagram(dataset_item),
            dataset_item=dataset_item.make_item_id(),
            experiment_run_id=None,
        )

        max_tool_iterations = (
            config.agentic.max_tool_iterations if config.agentic else 4
        )

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)

        print("Starting agentic generation")

        def execute_tool(call: ToolCall):
            print(f"[agentic][executor] executing tool={call.name!r}")
            print(f"[agentic][executor] call_id={call.call_id!r}")
            print(f"[agentic][executor] arguments={call.arguments!r}")

            result = self.tool_provider.execute(
                tool_name=call.name,
                arguments=call.arguments,
                context=context,
                call_id=call.call_id,
            )

            print(f"[agentic][executor] tool result name={result.name!r}")
            print(f"[agentic][executor] tool result content={result.content!r}")

            return result

        agentic_output = client.generate_with_tools(
            config,
            agentic_request,
            tools=self._tool_specs(),
            tool_executor=execute_tool,
            max_tool_iterations=max_tool_iterations,
        )

        print("Agentic generation done")
        return (
            agentic_output.finalOutput,
            self._serialize_request(agentic_request),
            agentic_output,
        )

    def _tool_specs(self) -> Sequence[ToolSpec]:
        if hasattr(self.tool_provider, "tool_specs"):
            return self.tool_provider.tool_specs()

        return self.tool_provider.specs()

    @staticmethod
    def _add_tool_use_instructions(request: PromptRequest) -> PromptRequest:
        if request.messages is None:
            raise ValueError("Tool-use instructions require chat messages.")

        instructions = (
            "\n\nBefore returning the final answer, use the available tools to check "
            "the candidate PlantUML diagram. First call syntax_check with the "
            "diagram. If syntax is valid, call codebleu_check with the same "
            "diagram. Use tool feedback to revise the diagram if needed. When "
            "you are done, return only the final PlantUML diagram and no "
            "explanation."
        )

        messages = list(request.messages)

        for index in range(len(messages) - 1, -1, -1):
            if messages[index].role == "user":
                old = messages[index]
                messages[index] = ChatMessage(
                    role=old.role,
                    content=old.content + instructions,
                )
                return PromptRequest(messages=messages)

        messages.append(ChatMessage(role="user", content=instructions.strip()))
        return PromptRequest(messages=messages)

    @staticmethod
    def _select_reference_diagram(dataset_item: DatasetItem) -> str | None:
        for diagram in dataset_item.diagrams:
            if diagram.tag == "base":
                return diagram.content

        if dataset_item.diagrams:
            return dataset_item.diagrams[0].content

        return None
