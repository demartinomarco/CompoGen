from __future__ import annotations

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
    messages: list[dict[str, Any]]
    generated: list[Any]
    metadata: GenerationMetadata


@dataclass
class GenerationService:
    text_executor: AgenticGenerationExecutor
    chat_executor: AgenticGenerationExecutor
    server_manager: LlamaServerManager
    provider_registry: ProviderRegistry

    def __post_init__(self) -> None:
        self._llamacpp_lock = threading.RLock()

    @classmethod
    def create_default(cls) -> GenerationService:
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
        with self._generation_context(config):
            yield from self._executor(config).stream(config)

    def generate(self, config: ModelConfig) -> GenerationServiceResult:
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
        return self.provider_registry.registered_hosts()

    def _executor(self, config: ModelConfig) -> AgenticGenerationExecutor:
        if config.prompt_format == PromptFormat.TEXT:
            return self.text_executor
        if config.prompt_format == PromptFormat.CHAT:
            return self.chat_executor

        raise ValueError(f"Unsupported prompt format: {config.prompt_format}")

    def _generation_context(self, config: ModelConfig) -> Any:
        if config.model_host == ModelHost.LLAMACPP:
            return self._llamacpp_lock

        return nullcontext()

    def close(self) -> None:
        self.server_manager.stop()

    @staticmethod
    def _messages_from_sent_prompt(sent_prompt: dict[str, Any]) -> list[dict[str, Any]]:
        messages = sent_prompt.get("messages", [])

        if not isinstance(messages, list):
            raise ValueError("Serialized prompt must contain a 'messages' list.")

        return messages
