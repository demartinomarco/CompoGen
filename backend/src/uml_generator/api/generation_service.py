from __future__ import annotations

"""Service for orchestrating LLM generations using various providers and executors.

This module provides the GenerationService, which handles the selection of 
LLM providers, prompt construction, and the execution of generation requests 
either as streaming events or a final combined result.
"""

import logging
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterator

from uml_generator.domains.capabilities import (
    PROVIDER_KEY_VARIABLES,
    ModelCatalog,
    ModelRole,
    get_catalog,
)
from uml_generator.domains.inference import (
    GenerationMetadata,
    GenerationStreamEvent,
    StopReason,
)
from uml_generator.domains.models import (
    ModelConfig,
    ModelHost,
    PromptFormat,
    PromptingOptions,
)
from uml_generator.env import load_project_env
from uml_generator.evalutation.embedding_cache import get_remote_embedding
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.clients.chatgpt_client import OpenAIClient
from uml_generator.inference.clients.gemini_client import GeminiClient
from uml_generator.inference.clients.llama_server_client import (
    LLAMA_CPP_BASE_URL_VARIABLE,
    LlamaServerClient,
)
from uml_generator.inference.clients.mistral_client import MistralClient
from uml_generator.inference.generation_executor import (
    AgenticGenerationExecutor,
    PreparedPrompt,
)
from uml_generator.inference.mcp_tool_provider import require_service_tool_backend, tool_provider_from_env
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.inference.streaming import collect_generation_stream
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
)
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.storage.dataset_store import get_dataset_store

logger = logging.getLogger(__name__)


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

    LLM access is remote only (PLAN §3.2): llama.cpp models go through the llama-server /
    llama-swap endpoint in `LLAMA_CPP_BASE_URL` (no local server process is started), API
    models through their providers.

    Attributes:
        text_executor: Executor for text-based prompt formats.
        chat_executor: Executor for chat-based prompt formats.
        provider_registry: Registry of available LLM provider clients.
    """
    text_executor: AgenticGenerationExecutor
    chat_executor: AgenticGenerationExecutor
    provider_registry: ProviderRegistry
    catalog: Callable[[], ModelCatalog] = get_catalog

    @classmethod
    def create_default(cls) -> GenerationService:
        """Creates a GenerationService with default configurations.

        Loads the project `.env`, connects to the llama.cpp endpoint in external mode and
        registers each API provider whose key is configured. Hosts without configuration are
        left out (see `registered_hosts`).

        Returns:
            A fully initialized GenerationService instance.
        """
        load_project_env()
        require_service_tool_backend()

        template_root = Path("./resources/prompt/generation")
        dataset_store = get_dataset_store()

        registry = cls._create_provider_registry()

        # Agentic tools: the MCP server (MCP_SERVICE_URL). AGENTIC_TOOL_BACKEND=inprocess is refused here
        # (services): the in-process tools compare against the target's own diagram (offline CLI only).
        def tool_provider() -> Any:
            return tool_provider_from_env("mcp", embedder_factory=get_remote_embedding, allow_inprocess=False)

        text_executor = AgenticGenerationExecutor(
            dataset_store=dataset_store,
            prompt_builder=JinjaTextPromptBuilder(
                template_path=template_root / "completion.md.jinja",
                grammar_path=template_root / "grammar.gbnf",
            ),
            provider_registry=registry,
            few_shot_selector=StaticFewShotSelector(),
            tool_provider=tool_provider(),
        )

        chat_executor = AgenticGenerationExecutor(
            dataset_store=dataset_store,
            prompt_builder=JinjaChatPromptBuilder(
                template_path=template_root / "chat.jsonl.jinja",
                grammar_path=template_root / "grammar.gbnf",
            ),
            provider_registry=registry,
            few_shot_selector=StaticFewShotSelector(),
            tool_provider=tool_provider(),
        )

        return cls(
            text_executor=text_executor,
            chat_executor=chat_executor,
            provider_registry=registry,
        )

    @staticmethod
    def _create_provider_registry() -> ProviderRegistry:
        """Creates the provider registry from the environment.

        Returns:
            The registry with a client for every configured host.
        """
        llamacpp_client: InferenceClient | None = None
        if os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE):
            # Only the fallback for configs that leave LlamaCPPParams.enable_thinking unset (legacy
            # payloads, ICSA = no thinking). CoT requests set it per request (config_mapping, M1).
            llamacpp_client = LlamaServerClient.from_env(
                enable_thinking=False,
                preserve_thinking=False,
                parse_tool_calls=True,
                reasoning_format="deepseek",
                request_timeout=None,
                stream_tokens=True,  # G13/G14: token deltas, and an abort stops the model
            )
        else:
            logger.warning(
                "%s is not set: llama.cpp models are unavailable.",
                LLAMA_CPP_BASE_URL_VARIABLE,
            )

        return ProviderRegistry(
            llamacpp_client=llamacpp_client,
            openai_client=_optional_client(
                "OpenAI", OpenAIClient, *PROVIDER_KEY_VARIABLES[ModelHost.OPENAI]
            ),
            gemini_client=_optional_client(
                "Gemini", GeminiClient, *PROVIDER_KEY_VARIABLES[ModelHost.GEMINI]
            ),
            mistral_client=_optional_client(
                "Mistral", MistralClient, *PROVIDER_KEY_VARIABLES[ModelHost.MISTRAL]
            ),
        )

    def stream_generate(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
        prepared: PreparedPrompt | None = None,
    ) -> Iterator[GenerationStreamEvent]:
        """Streams the generation process for a given model configuration.

        Args:
            config: The configuration specifying the model and prompt parameters.
            options: M1 prompting options (free text, RAG, similarity few-shot, CoT layout).
            prepared: A prompt already built with ``prepare`` (same config and options).

        Yields:
            Events representing the progress of the generation.
        """
        config = self._with_catalog_defaults(config)
        executor = self._executor(config)
        if options is None and prepared is None:
            yield from executor.stream(config)  # legacy call (ModelConfig-only payloads)
        else:
            yield from executor.stream(config, options, prepared)

    def prepare(
        self,
        config: ModelConfig,
        options: PromptingOptions | None = None,
    ) -> PreparedPrompt:
        """Selects the examples and builds the prompt without calling the model."""
        return self._executor(config).prepare_prompt(config, options)

    def prompt_builder(self, config: ModelConfig) -> Any:
        """The prompt builder used for ``config`` (template paths for the record's hashes)."""
        return self._executor(config).prompt_builder

    def _with_catalog_defaults(self, config: ModelConfig) -> ModelConfig:
        """Fills the agentic embedding model from the catalog default when the config has none.

        Args:
            config: The requested configuration.

        Returns:
            The configuration to run.
        """
        if config.agentic is None or config.agentic.embedding_model:
            return config
        try:
            default = self.catalog().default(ModelRole.EMBEDDING)
        except Exception as exc:  # noqa: BLE001 - the tools report the missing model themselves
            logger.warning("Model catalog unavailable: %s", type(exc).__name__)
            return config
        if default is None or default.model is None:
            return config
        return replace(config, agentic=replace(config.agentic, embedding_model=default.model))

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

    def close(self) -> None:
        """Releases resources. The service owns no server process, so there is nothing to stop.
        """

    @staticmethod
    def _messages_from_sent_prompt(sent_prompt: dict[str, Any]) -> list[dict[str, Any]]:
        """Extracts messages from a sent prompt dictionary.

        Args:
            sent_prompt: The dictionary containing the sent prompt data.

        Returns:
            A list of message dictionaries.
        """
        messages = sent_prompt.get("messages", [])

        if not isinstance(messages, list):
            raise ValueError("Serialized prompt must contain a 'messages' list.")

        return messages


def _optional_client(
    label: str,
    factory: Callable[[], InferenceClient],
    *key_variables: str,
) -> InferenceClient | None:
    """Creates an API client if one of its key variables is set.

    Args:
        label: Provider name for the log.
        factory: Creates the client.
        *key_variables: Environment variables holding the provider key.

    Returns:
        The client, or None if no key is configured or the client cannot be created.
    """
    if not any(os.environ.get(variable) for variable in key_variables):
        logger.info("%s models are unavailable: %s is not set.", label, key_variables[0])
        return None

    try:
        return factory()
    except Exception as exc:  # noqa: BLE001 - a broken provider must not stop the service
        logger.warning("%s client could not be created: %s", label, type(exc).__name__)
        return None
