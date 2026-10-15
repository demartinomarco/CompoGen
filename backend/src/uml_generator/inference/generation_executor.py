"""Module for executing LLM-based generation of UML diagrams."""

# backend/src/uml_generator/inference/generation_executor.py
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterator, Sequence

from uml_generator.domains.inference import (
    ChatMessage,
    GenerationStreamEvent,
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
from uml_generator.inference.prompt_serialization import prompt_request_as_dict
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.inference.streaming import collect_generation_stream, messages_event
from uml_generator.prompts.builders import PromptBuilder, PromptContext
from uml_generator.prompts.few_shot import ExampleReference, FewShotSelector
from uml_generator.storage.dataset_store import (
    DatasetItem,
    DatasetStore,
    get_dataset_item,
    get_dataset_store,
)


@dataclass
class GenerationExecutor:
    """Executor for generating UML diagrams using a language model.

    Attributes:
        dataset_store: Store containing the datasets for generation.
        prompt_builder: Builder used to construct the prompt request.
        provider_registry: Registry to retrieve the appropriate LLM client.
        few_shot_selector: Selector for sampling few-shot examples.
    """
    dataset_store: DatasetStore
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry
    few_shot_selector: FewShotSelector

    def __call__(self, config: ModelConfig) -> tuple[str, str, dict[str, Any] | None]:
        """Runs a single generation for the experiment runner.

        Args:
            config: The model configuration for the generation run.

        Returns:
            A tuple of the generated diagram, the serialized prompt that was sent,
            and the inference client's generation info (if it reports any).
        """
        request, _ = self._build_generation_request(config)

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)
        print("Starting generation")
        result = client.generate(config, request)
        print("Generation done")
        sent_prompt = self._serialize_request(request)

        return result.text, sent_prompt, client.generation_info()

    def stream(self, config: ModelConfig) -> Iterator[GenerationStreamEvent]:
        """Streams the generation process as a sequence of events.

        Args:
            config: Configuration for the model and generation task.

        Yields:
            Generation stream events, including prompt messages and model tokens.
        """
        request, _ = self._build_generation_request(config)
        yield messages_event(prompt_request_as_dict(request)["messages"])

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)

        print("Starting generation")
        yield from client.stream_generate(config, request)

        print("Generation done")

    def _build_generation_request(
        self,
        config: ModelConfig,
    ) -> tuple[PromptRequest, DatasetItem]:
        """Constructs a prompt request based on the provided configuration.

        Args:
            config: Configuration for the model and generation task.

        Returns:
            A tuple containing the constructed PromptRequest and the selected DatasetItem.

        Raises:
            ValueError: If the task type is not GENERATION.
            KeyError: If the specified dataset item is not found.
        """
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
    """Executor for agentic generation, allowing the model to use tools to refine the output.

    Attributes:
        tool_provider: Provider that handles the execution of diagram tools.
    """
    tool_provider: DiagramToolProvider = field(default_factory=DiagramToolProvider)

    def __call__(self, config: ModelConfig) -> tuple[str, str, dict[str, Any] | None]:
        """Runs a single (possibly tool-augmented) generation for the experiment runner.

        Without an agentic mode this is a plain generation. Otherwise the agentic
        stream is run to completion and collected.

        Args:
            config: The model configuration for the generation run.

        Returns:
            A tuple of the generated diagram, the serialized prompt that was sent,
            and the inference client's generation info (if it reports any).
        """
        agentic_mode = config.agentic.mode if config.agentic else AgenticMode.OFF
        if agentic_mode == AgenticMode.OFF:
            return super().__call__(config)

        result, sent_prompt, _ = collect_generation_stream(self.stream(config))
        serialized_prompt = "\n\n".join(
            f"[{message['role']}]\n{message['content']}" for message in sent_prompt["messages"]
        )
        client = self.provider_registry.get_client(config)

        return result.text, serialized_prompt, client.generation_info()

    def stream(self, config: ModelConfig) -> Iterator[GenerationStreamEvent]:
        """Streams an agentic generation process.

        Args:
            config: Configuration for the model and agentic task.

        Yields:
            Generation stream events, including tool calls and tool results.

        Raises:
            ValueError: If the agentic mode is unsupported or if a text-completion 
                prompt is used with MODEL_TOOLS.
        """
        request, dataset_item = self._build_generation_request(config)

        agentic_mode = config.agentic.mode if config.agentic else AgenticMode.OFF

        if agentic_mode == AgenticMode.OFF:
            yield messages_event(prompt_request_as_dict(request)["messages"])

            print("Initializing LLM")
            client = self.provider_registry.get_client(config)

            print("Starting generation")
            yield from client.stream_generate(config, request)

            print("Generation done")
            return

        if agentic_mode != AgenticMode.MODEL_TOOLS:
            raise ValueError(f"Unsupported agentic mode: {agentic_mode}")

        if request.prompt_text is not None:
            raise ValueError(
                "AgenticMode.MODEL_TOOLS requires a chat prompt. "
                "Text-completion prompts are not supported because no fallback "
                "JSON tool protocol is implemented."
            )

        if (
            config.agentic
            and config.llamacpp
            and config.llamacpp.grammar_constrained_generation == True
        ):
            config = replace(
                config,
                llamacpp=replace(config.llamacpp, grammar_constrained_generation=False),
            )

        enabled_tools = config.agentic.enabled_tools if config.agentic else None

        context = DiagramToolContext(
            reference_diagram=self._select_reference_diagram(dataset_item),
            dataset_item=dataset_item.make_item_id(),
            experiment_run_id=None,
            specification=dataset_item.specification_text,
            model_config=config,
            provider_registry=self.provider_registry,
            embedding_model=config.agentic.embedding_model if config.agentic else None,
            llm_eval_few_shot_k=(
                config.agentic.llm_eval_few_shot_k if config.agentic else 0
            ),
        )

        max_tool_iterations = (
            config.agentic.max_tool_iterations if config.agentic else 4
        )

        request = self._add_tool_use_instructions(
            request,
            enabled_tools=enabled_tools,
        )
        yield messages_event(prompt_request_as_dict(request)["messages"])

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)

        print("Starting agentic generation")

        def execute_tool(call: ToolCall):
            """Inner helper to execute a tool call via the tool provider.

            Args:
                call: The tool call requested by the model.

            Returns:
                The result of the tool execution.
            """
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

        yield from client.stream_generate_with_tools(
            config,
            request,
            tools=self._tool_specs(enabled_tools=enabled_tools),
            tool_executor=execute_tool,
            max_tool_iterations=max_tool_iterations,
        )

        print("Agentic generation done")

    def _tool_specs(
        self,
        enabled_tools: Sequence[str] | None = None,
    ) -> Sequence[ToolSpec]:
        """Retrieves the specifications for the available tools.

        Args:
            enabled_tools: Optional list of tool names to enable.

        Returns:
            A sequence of tool specifications.
        """
        if hasattr(self.tool_provider, "tool_specs"):
            return self.tool_provider.tool_specs(enabled_tools=enabled_tools)

        return self.tool_provider.specs()

    def _add_tool_use_instructions(
        self,
        request: PromptRequest,
        *,
        enabled_tools: Sequence[str] | None = None,
    ) -> PromptRequest:
        """Appends tool-use instructions to the prompt request.

        Args:
            request: The prompt request to modify.
            enabled_tools: Optional list of tool names to include in instructions.

        Returns:
            A new PromptRequest with added tool-use instructions.

        Raises:
            ValueError: If the request does not contain chat messages.
        """
        if request.messages is None:
            raise ValueError("Tool-use instructions require chat messages.")

        tool_names = ", ".join(
            tool.name for tool in self._tool_specs(enabled_tools=enabled_tools)
        )

        instructions = (
            "\n\nBefore returning the final answer, use the available tools to check "
            f"the candidate PlantUML diagram. Available tools: {tool_names}. "
            "Start with syntax_check. If syntax is valid, use the similarity "
            "and evaluation tools to compare against the hidden reference. Use "
            "tool feedback to revise the diagram if needed. When you are done, "
            "return only the final PlantUML diagram and no explanation."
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
        """Selects a reference diagram from a dataset item.

        Args:
            dataset_item: The dataset item containing possible diagrams.

        Returns:
            The content of the base diagram, the first available diagram, 
            or None if no diagrams exist.
        """
        for diagram in dataset_item.diagrams:
            if diagram.tag == "base":
                return diagram.content

        if dataset_item.diagrams:
            return dataset_item.diagrams[0].content

        return None
