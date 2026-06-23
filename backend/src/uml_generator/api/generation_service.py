from __future__ import annotations

import threading
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from uml_generator.domains.inference import AgenticOutput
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
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
)
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.storage.dataset_store import get_dataset_store


@dataclass
class GenerationService:
    text_executor: AgenticGenerationExecutor
    chat_executor: AgenticGenerationExecutor
    server_manager: LlamaServerManager
    provider_registry: ProviderRegistry

    def __post_init__(self) -> None:
        # The server manager owns one llama-server process. Only llama.cpp
        # generation needs serialization so concurrent requests cannot restart
        # the local server underneath each other.
        self._llamacpp_lock = threading.RLock()

    @classmethod
    def create_default(cls) -> GenerationService:
        template_root = Path("./resources/prompt/generation")
        dataset_store = get_dataset_store()

        server_manager = LlamaServerManager(
            executable="llama-server",
            host="127.0.0.1",
            port=8080,
            default_ctx_size=8192,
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

    def generate(self, config: ModelConfig) -> tuple[str, str, AgenticOutput | None]:
        with self._generation_context(config):
            if config.prompt_format == PromptFormat.TEXT:
                return self.text_executor(config)

            if config.prompt_format == PromptFormat.CHAT:
                return self.chat_executor(config)

            raise ValueError(f"Unsupported prompt format: {config.prompt_format}")

    def registered_hosts(self) -> list[ModelHost]:
        return self.provider_registry.registered_hosts()

    def _generation_context(self, config: ModelConfig) -> Any:
        if config.model_host == ModelHost.LLAMACPP:
            return self._llamacpp_lock

        return nullcontext()

    def close(self) -> None:
        self.server_manager.stop()
