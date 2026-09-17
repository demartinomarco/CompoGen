from __future__ import annotations

"""Service for orchestrating LLM generations using various providers and executors.

This module provides the GenerationService, which handles the selection of 
LLM providers, prompt construction, and the execution of generation requests 
either as streaming events or a final combined result.
"""

import threading
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from uml_generator.domains.inference import (
    GenerationMetadata,
    GenerationStreamEvent,
    StopReason,
)
from uml_generator.domains.models import (
    ModelConfig,
    ModelHost,
    PromptFormat,
)
from uml_generator.inference.clients.chatgpt_client import OpenAIClient
from uml_generator.inference.clients.gemini_client import GeminiClient
from uml_generator.inference.clients.llama_server_client import LlamaServerClient
from uml_generator.inference.clients.mistral_client import MistralClient
from uml_generator.inference.generation_executor import AgenticGenerationExecutor
from uml_generator.inference.llama_server_process import LlamaServerManager
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.inference.streaming import collect_generation_stream
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
)
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.storage.dataset_store import get_dataset_store


@dataclass(frozen=True)
class GenerationServiceResult:
    """The result of a generation request.

    Attributes:
        messages: The list of messages sent to the LLM.
        generated: A list of generated content fragments (e.g., thinking, output).
        metadata: Metadata associated with the generation process.
    """
    messages: list[dict[str, Any]]
    generated: list[Any]
    metadata: GenerationMetadata


@dataclass
class GenerationService:
    """Service that manages LLM generation across different model hosts and formats.

    Attributes:
        text_executor: Executor for text-based prompt formats.
        chat_executor: Executor for chat-based prompt formats.
        server_manager: Manager for the local llama-server process.
        provider_registry: Registry of available LLM provider clients.
    """
    text_executor: AgenticGenerationExecutor
    chat_executor: AgenticGenerationExecutor
    server_manager: LlamaServerManager
    provider_registry: ProviderRegistry

    def __post_init__(self) -> None:
        """Initializes synchronization primitives.
        """
        self._llamacpp_lock = threading.RLock()

    @classmethod
    def create_default(cls) -> GenerationService:
        """Creates a GenerationService with default configurations.

        Returns:
            A fully initialized GenerationService instance.
        """
        template_root = Path("./resources/prompt/generation")
        dataset_store = get_dataset_store()

        server_manager = LlamaServerManager(
            executable="llama-server",
            host="127.0.0.1",
            port=8080,
            default_ctx_size=32768,
            extra_args=("--reasoning-budget", "8196"),
            default_threads=8,
            default_n_gpu_layers=99,
            jinja=True,
            reasoning_format="deepseek",
            startup_timeout_s=300.0,
            log_path=Path("llama-server.log"),
        )

        registry = ProviderRegistry(
            llamacpp_client=LlamaServerClient(
                server_manager=server_manager,
                model_override="local",
                enable_thinking=False,
                preserve_thinking=False,
                parse_tool_calls=True,
                reasoning_format="deepseek",
                request_timeout=None,
            ),
            openai_client=OpenAIClient(),
            gemini_client=GeminiClient(),
            mistral_client=MistralClient(),
        )

        text_executor = AgenticGenerationExecutor(
            dataset_store=dataset_store,
            prompt_builder=JinjaTextPromptBuilder(
                template_path=template_root / "completion.md.jinja",
                grammar_path=template_root / "grammar.gbnf",
            ),
            provider_registry=registry,
            few_shot_selector=StaticFewShotSelector(),
        )

        chat_executor = AgenticGenerationExecutor(
            dataset_store=dataset_store,
            prompt_builder=JinjaChatPromptBuilder(
                template_path=template_root / "chat.jsonl.jinja",
                grammar_path=template_root / "grammar.gbnf",
            ),
            provider_registry=registry,
            few_shot_selector=StaticFewShotSelector(),
        )

        return cls(
            text_executor=text_executor,
            chat_executor=chat_executor,
            server_manager=server_manager,
            provider_registry=registry,
        )

    def stream_generate(self, config: ModelConfig) -> Iterator[GenerationStreamEvent]:
        """Streams the generation process for a given model configuration.

        Args:
            config: The configuration specifying the model and prompt parameters.

        Yields:
            Events representing the progress of the generation.
        """
        with self._generation_context(config):
            yield from self._executor(config).stream(config)

    def generate(self, config: ModelConfig) -> GenerationServiceResult:
        """Performs a synchronous generation and returns a combined result.

        Args:
            config: The configuration specifying the model and prompt parameters.

        Returns:
            The final result containing messages, generated content, and metadata.
        """
        generation_result, sent_prompt, agentic_output = collect_generation_stream(
            self.stream_generate(config)
        )

        if agentic_output is None:
            generated = [
                *(
                    {
                        "type": "thinking",
                        "content": thought,
                    }
                    for thought in generation_result.thoughts
                ),
                {
                    "type": "output",
                    "content": generation_result.text,
                    "kind": "result",
                    "best_effort": generation_result.metadata.stop_reason
                    != StopReason.STOP,
                },
            ]
            metadata = generation_result.metadata
        else:
            generated = [
                *agentic_output.steps,
                {
                    "type": "output",
                    "content": agentic_output.finalOutput,
                    "kind": "result",
                    "duration": agentic_output.duration,
                    "best_effort": agentic_output.finalOutputBestEffort,
                    "source": agentic_output.finalOutputSource,
                },
            ]
            metadata = agentic_output.metadata

        return GenerationServiceResult(
            messages=self._messages_from_sent_prompt(sent_prompt),
            generated=generated,
            metadata=metadata,
        )

    def registered_hosts(self) -> list[ModelHost]:
        """Retrieves the list of registered model hosts.

        Returns:
            A list of ModelHost enumerations.
        """
        return self.provider_registry.registered_hosts()

    def _executor(self, config: ModelConfig) -> AgenticGenerationExecutor:
        """Selects the appropriate executor based on the prompt format.

        Args:
            config: The configuration specifying the prompt format.

        Returns:
            The executor to be used for the generation.

        Raises:
            ValueError: If the prompt format is not supported.
        """
        if config.prompt_format == PromptFormat.TEXT:
            return self.text_executor
        if config.prompt_format == PromptFormat.CHAT:
            return self.chat_executor
        raise ValueError(f"Unsupported prompt format: {config.prompt_format}")

    def _generation_context(self, config: ModelConfig) -> Any:
        """Provides a context manager for resource synchronization.

        Args:
            config: The configuration specifying the model host.

        Returns:
            A context manager (e.g., a lock or nullcontext).
        """
        if config.model_host == ModelHost.LLAMACPP:
            return self._llamacpp_lock
        return nullcontext()

    def close(self) -> None:
        """Shuts down the server manager and releases resources.
        """
        self.server_manager.stop()

    @staticmethod
    def _messages_from_sent_prompt(sent_prompt: dict[str, Any]) -> list[dict[str, Any]]:
        """Extracts messages from a sent prompt dictionary.

        Args:
            sent_prompt: The dictionary containing the sent prompt data.

        Returns:
            A list of message dictionaries.
        """
        messages = sent_prompt.get("messages", [])
        if not messages:
            prompt = sent_prompt.get("prompt")
            if prompt:
                messages = [{"role": "user", "content": prompt}]
        return messages
