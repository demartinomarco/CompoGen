"""Module for executing LLM-based generation of UML diagrams."""

# backend/src/uml_generator/inference/generation_executor.py
from __future__ import annotations

import time
import uuid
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
    PromptFormat,
    PromptingOptions,
    TaskType,
)
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.mcp_tool_provider import tool_provider_from_env
from uml_generator.inference.prompt_serialization import prompt_request_as_dict
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.inference.streaming import collect_generation_stream, messages_event
from uml_generator.prompts.builders import PromptBuilder, PromptContext
from uml_generator.prompts.few_shot import (
    ExampleReference,
    FewShotSelector,
    RetrievalFewShotSelector,
)
from uml_generator.prompts.retrieval import (
    ExampleRetriever,
    get_example_retriever,
    retriever_index_version,
)
from uml_generator.storage.dataset_store import (
    DatasetItem,
    DatasetStore,
    get_dataset_item,
    get_dataset_store,
)


FREE_TEXT_ITEM_NAME = "free_text"


def free_text_item(specification: str) -> DatasetItem:
    """An ad-hoc dataset item for a free-text specification (no dataset, no diagrams)."""
    return DatasetItem(
        dataset_name="",
        item_name=FREE_TEXT_ITEM_NAME,
        specification_text=specification,
        diagrams=[],
    )


def is_free_text_item(item: DatasetItem) -> bool:
    return not item.dataset_name


@dataclass(frozen=True)
class PreparedPrompt:
    """A built prompt plus everything the generation record needs about how it was built.

    Attributes:
        request: The prompt request sent to the model.
        dataset_item: The target item (an ad-hoc item for free text, see ``free_text_item``).
        few_shot_examples: Examples placed as turns/blocks or in the system message.
        rag_examples: The examples retrieved by RAG without few-shot (rendered as examples).
        examples_in_system: Whether the examples went into the system message (FS + CoT, RAG + CoT).
        excluded_item_ids: Items excluded from example selection (target item + leak filter).
        retrieval_ms: Time spent selecting examples.
        index_version: Version of the retrieval index, when retrieval was used.
    """

    request: PromptRequest
    dataset_item: DatasetItem
    few_shot_examples: list[ExampleReference] = field(default_factory=list)
    rag_examples: list[ExampleReference] = field(default_factory=list)
    examples_in_system: bool = False
    excluded_item_ids: tuple[str, ...] = ()
    retrieval_ms: int = 0
    index_version: str | None = None


def _sample(index: int, example: ExampleReference) -> dict[str, Any]:
    sample: dict[str, Any] = {
        "id": index,
        "specifications": example.specification_text,
        "component": example.diagram,
    }
    if example.reasoning:
        sample["reasoning"] = example.reasoning
    return sample


@dataclass
class GenerationExecutor:
    """Executor for generating UML diagrams using a language model.

    Attributes:
        dataset_store: Store containing the datasets for generation.
        prompt_builder: Builder used to construct the prompt request.
        provider_registry: Registry to retrieve the appropriate LLM client.
        few_shot_selector: Selector for sampling few-shot examples (random selection).
        retriever: Example retriever for RAG and similarity few-shot selection; the process-wide
            retriever (``get_example_retriever``) when None.
    """
    dataset_store: DatasetStore
    prompt_builder: PromptBuilder
    provider_registry: ProviderRegistry
    few_shot_selector: FewShotSelector
    retriever: ExampleRetriever | None = None

    def __call__(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
    ) -> tuple[str, str, dict[str, Any] | None]:
        """Runs a single generation for the experiment runner.

        Args:
            config: The model configuration for the generation run.
            options: M1 prompting options (None = ICSA behaviour).

        Returns:
            A tuple of the generated diagram, the serialized prompt that was sent,
            and the inference client's generation info (if it reports any).
        """
        request = self.prepare_prompt(config, options).request

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)
        print("Starting generation")
        result = client.generate(config, request)
        print("Generation done")
        sent_prompt = self._serialize_request(request)

        return result.text, sent_prompt, client.generation_info()

    def stream(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
        prepared: PreparedPrompt | None = None,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams the generation process as a sequence of events.

        Args:
            config: Configuration for the model and generation task.
            options: M1 prompting options (None = ICSA behaviour).
            prepared: An already built prompt (``prepare_prompt``), to avoid building it twice.

        Yields:
            Generation stream events, including prompt messages and model tokens.
        """
        request = (prepared or self.prepare_prompt(config, options)).request
        yield messages_event(prompt_request_as_dict(request)["messages"])

        print("Initializing LLM")
        client = self.provider_registry.get_client(config)

        print("Starting generation")
        yield from client.stream_generate(config, request)

        print("Generation done")

    def _build_generation_request(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
    ) -> tuple[PromptRequest, DatasetItem]:
        """Constructs a prompt request based on the provided configuration.

        Args:
            config: Configuration for the model and generation task.
            options: M1 prompting options (None = ICSA behaviour).

        Returns:
            A tuple containing the constructed PromptRequest and the selected DatasetItem.
        """
        prepared = self.prepare_prompt(config, options)
        return prepared.request, prepared.dataset_item

    def resolve_dataset_item(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
    ) -> DatasetItem:
        """The target item: the config's dataset item, or an ad-hoc item for free text.

        ``options.specification`` replaces the item's text when given (the user may have edited it).

        Raises:
            ValueError: For free text without a specification.
            KeyError: If the specified dataset item is not found.
        """
        specification = options.specification if options is not None else None
        if not config.dataset_item:
            if not specification:
                raise ValueError(
                    "A free-text generation (empty dataset_item) needs PromptingOptions.specification."
                )
            return free_text_item(specification)

        try:
            dataset_item = get_dataset_item(config.dataset_item)
        except KeyError:
            dataset_item = None
        if dataset_item is None:
            available = ", ".join(sorted(get_dataset_store().keys()))
            raise KeyError(
                f"Dataset item '{config.dataset_item}' not found. Available items: {available}"
            )
        if specification and specification != dataset_item.specification_text:
            dataset_item = replace(dataset_item, specification_text=specification)
        return dataset_item

    def _retriever(self) -> ExampleRetriever:
        if self.retriever is None:
            self.retriever = get_example_retriever()
        return self.retriever

    def prepare_prompt(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
    ) -> PreparedPrompt:
        """Selects the examples and builds the prompt (PLAN §3.4 matrix).

        - Few-shot: random (ICSA selector) or similarity-based (Few-shot + RAG) examples as
          user/assistant turns (chat) or blocks (text).
        - RAG without few-shot: ``rag_k`` reference systems in one user message before the target.
        - CoT (chat): few-shot examples go into the system message, unless they carry reasoning traces
          (then they stay turns, with the trace).

        Raises:
            ValueError: If the task type is not GENERATION.
            KeyError: If the specified dataset item is not found.
        """
        if config.task_type != TaskType.GENERATION:
            raise ValueError(
                f"GenerationExecutor received non-generation config: {config.task_type}"
            )

        dataset_item = self.resolve_dataset_item(config, options)
        excluded = list(options.exclude_item_ids) if options is not None else []
        if not is_free_text_item(dataset_item):
            excluded.insert(0, dataset_item.make_item_id())
        excluded_ids = tuple(dict.fromkeys(excluded))

        started = time.perf_counter()
        index_version: str | None = None

        print("Sampling few-shot examples")
        few_shot_examples: list[ExampleReference] = []
        if config.few_shot_k > 0:
            selector = self.few_shot_selector
            datasets = None
            if options is not None:
                datasets = options.few_shot_datasets
                if options.few_shot_selection != "random":
                    selector = RetrievalFewShotSelector(
                        self._retriever(),
                        options.few_shot_selection,  # type: ignore[arg-type]
                        target=options.rag_target,
                    )
                    if datasets is None:
                        datasets = options.rag_datasets
                    index_version = retriever_index_version(self._retriever())
            if options is None:
                # ICSA call, unchanged
                few_shot_examples = selector.select(
                    task_type=config.task_type,
                    dataset_item=dataset_item,
                    k=config.few_shot_k,
                    seed=config.seed,
                )
            else:
                few_shot_examples = selector.select(
                    task_type=config.task_type,
                    dataset_item=dataset_item,
                    k=config.few_shot_k,
                    seed=config.seed,
                    exclude_item_ids=excluded_ids,
                    datasets=datasets,
                )

        rag_examples: list[ExampleReference] = []
        if options is not None and options.rag_enabled and config.few_shot_k <= 0:
            retriever = self._retriever()
            hits = retriever.retrieve(
                dataset_item.specification_text,
                k=options.rag_k,
                mode=options.rag_mode,  # type: ignore[arg-type]
                datasets=list(options.rag_datasets) if options.rag_datasets is not None else None,
                exclude_item_ids=frozenset(excluded_ids),
                target=options.rag_target,  # type: ignore[arg-type]
            )
            rag_examples = [
                ExampleReference(
                    specification_text=hit.specification,
                    diagram=hit.diagram,
                    item_id=hit.item_id,
                    diagram_id=hit.diagram_id,
                    score=hit.score,
                    selector=options.rag_mode,
                )
                for hit in hits
                if hit.item_id not in excluded_ids
            ]
            index_version = retriever_index_version(retriever)
        retrieval_ms = int((time.perf_counter() - started) * 1000)

        cot = bool(options is not None and options.cot)
        # The layout follows the prompting technique, not how the examples were picked (few-shot
        # random or similarity, or RAG alone): without CoT they are user/assistant turns (blocks in
        # the text format); under CoT, examples without a reasoning trace are compacted into the
        # system message (an example answer without reasoning would contradict the reasoning
        # expected for the target). So RAG alone renders like Few-shot + RAG with k = rag.k.
        examples = few_shot_examples or rag_examples
        examples_in_system = (
            cot
            and config.prompt_format == PromptFormat.CHAT
            and bool(examples)
            and not any(example.reasoning for example in examples)
        )

        if examples_in_system:
            prompt_data: list[dict[str, Any]] = []
            system_examples = [_sample(i + 1, e) for i, e in enumerate(examples)]
        else:
            prompt_data = [_sample(i + 1, e) for i, e in enumerate(examples)]
            system_examples = []

        prompt_data.append(
            {
                "id": len(prompt_data) + 1,
                "specifications": dataset_item.specification_text,
                "component": None,
            }
        )

        variables: dict[str, Any] = {"data": prompt_data, **self._extra_prompt_variables(config)}
        if options is not None:
            variables["cot"] = cot
            # The templates' reference-systems block (`rag_examples`) is no longer used: RAG examples
            # are rendered as examples (above). Kept empty so the templates stay unchanged.
            variables["rag_examples"] = []
            variables["examples_in_system"] = system_examples

        print("Building prompt")
        request = self.prompt_builder.build(
            PromptContext(
                task_type=config.task_type,
                prompt_format=config.prompt_format,
                variables=variables,
            ),
            config,
        )

        return PreparedPrompt(
            request=request,
            dataset_item=dataset_item,
            few_shot_examples=few_shot_examples,
            rag_examples=rag_examples,
            examples_in_system=examples_in_system,
            excluded_item_ids=excluded_ids,
            retrieval_ms=retrieval_ms,
            index_version=index_version,
        )

    def _extra_prompt_variables(self, config: ModelConfig) -> dict[str, Any]:
        """Template variables beyond the ICSA ones (only used inside conditional template blocks)."""
        return {}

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
        tool_provider: Provider of the agent tools (``tool_specs()`` / ``execute()``): the MCP client
            adapter (``McpToolProvider``, services) or the in-process ``DiagramToolProvider``. The
            default follows ``AGENTIC_TOOL_BACKEND`` and is in-process for offline CLI runs.
    """
    tool_provider: Any = field(default_factory=lambda: tool_provider_from_env("inprocess"))

    def __call__(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
    ) -> tuple[str, str, dict[str, Any] | None]:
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
            return super().__call__(config, options)

        result, sent_prompt, _ = collect_generation_stream(self.stream(config, options))
        serialized_prompt = "\n\n".join(
            f"[{message['role']}]\n{message['content']}" for message in sent_prompt["messages"]
        )
        client = self.provider_registry.get_client(config)

        return result.text, serialized_prompt, client.generation_info()

    def stream(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
        prepared: PreparedPrompt | None = None,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams an agentic generation process.

        Args:
            config: Configuration for the model and agentic task.
            options: M1 prompting options (None = ICSA behaviour).
            prepared: An already built prompt (``prepare_prompt``).

        Yields:
            Generation stream events, including tool calls and tool results.

        Raises:
            ValueError: If the agentic mode is unsupported or if a text-completion 
                prompt is used with MODEL_TOOLS.
        """
        prepared = prepared or self.prepare_prompt(config, options)
        request, dataset_item = prepared.request, prepared.dataset_item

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
            dataset_item="" if is_free_text_item(dataset_item) else dataset_item.make_item_id(),
            experiment_run_id=None,
            specification=dataset_item.specification_text,
            model_config=config,
            provider_registry=self.provider_registry,
            embedding_model=config.agentic.embedding_model if config.agentic else None,
            llm_eval_few_shot_k=(
                config.agentic.llm_eval_few_shot_k if config.agentic else 0
            ),
            # Hidden context of the MCP tools (M4): never part of the tool schemas.
            exclude_item_ids=prepared.excluded_item_ids,
            session_id=(options.session_id if options is not None else None) or uuid.uuid4().hex,
            allowed_metrics=options.agentic_metrics if options is not None else None,
            user_reference_diagram=options.agentic_reference_diagram if options is not None else None,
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

    def _extra_prompt_variables(self, config: ModelConfig) -> dict[str, Any]:
        """``agent_tools``: the names of the tools the agent actually gets (MCP or in-process), so the
        agentic prompt block names only those (``base.jinja``, inside ``{% if agentic %}``)."""
        if not config.agentic or config.agentic.mode == AgenticMode.OFF:
            return {}
        names = [t.name for t in self._tool_specs(enabled_tools=config.agentic.enabled_tools)]
        return {"agent_tools": names}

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

        names = [tool.name for tool in self._tool_specs(enabled_tools=enabled_tools)]
        tool_names = ", ".join(names)

        if hasattr(self.tool_provider, "tool_use_instructions"):
            instructions = self.tool_provider.tool_use_instructions(names)
        else:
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
