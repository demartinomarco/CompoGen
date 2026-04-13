from __future__ import annotations

from pathlib import Path

from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.inference.clients.llamacpp_client import LlamaCPPClient
from uml_generator.inference.llm_evaluator import LLMEvaluator
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaTextPromptBuilder, TaskChatPromptBuilder
from uml_generator.storage.dataset_store import load_dataset_store

dataset_root = Path("./datasets/polimi")


def build_text_llm_evaluator() -> LLMEvaluator:
    dataset_store = load_dataset_store(dataset_root, dataset_prefix="polimi")

    config = ModelConfig(
        task_type=TaskType.EVALUATION,
        prompt_format=PromptFormat.TEXT,
        model_host=ModelHost.LLAMACPP,
        model="gemma4-20b",
        few_shot=False,
        grammar_prompting=False,
        dataset_item="unused-for-evaluation-config",
        seed=0,
        llamacpp=LlamaCPPParams(
            model_path="./models/gemma4-20b.gguf",
            n_ctx=4096,
            temperature=0.1,
            max_new_tokens=1024,
        ),
    )

    return LLMEvaluator(
        evaluator_config=config,
        dataset_store=dataset_store,
        prompt_builder=JinjaTextPromptBuilder(
            template_by_task={
                TaskType.EVALUATION: "component_diagram_evaluation.jinja2",
            }
        ),
        provider_registry=ProviderRegistry(llamacpp_client=LlamaCPPClient()),
    )


def build_chat_llm_evaluator() -> LLMEvaluator:
    dataset_store = load_dataset_store(dataset_root, dataset_prefix="polimi")

    config = ModelConfig(
        task_type=TaskType.EVALUATION,
        prompt_format=PromptFormat.CHAT,
        model_host=ModelHost.LLAMACPP,
        model="qwen-3-20b",
        few_shot=False,
        grammar_prompting=False,
        dataset_item="unused-for-evaluation-config",
        seed=0,
        llamacpp=LlamaCPPParams(
            model_path="./models/qwen-3-20b.gguf",
            n_ctx=4096,
            temperature=0.1,
            max_new_tokens=1024,
        ),
    )

    return LLMEvaluator(
        evaluator_config=config,
        dataset_store=dataset_store,
        prompt_builder=TaskChatPromptBuilder(),
        provider_registry=ProviderRegistry(llamacpp_client=LlamaCPPClient()),
    )