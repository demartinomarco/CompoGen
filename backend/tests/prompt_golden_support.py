"""Shared helpers of the ICSA prompt regression test and of its golden-file generator.

The golden prompts cover chat/text x system prompt on/off x grammar prompting on/off x
few-shot k 0..3 (agentic off) for one dataset item and seed. They are rendered through the
real generation path (`GenerationExecutor._build_generation_request`: dataset item, ICSA
few-shot selector, prompt builder) and serialized like the `prompt.txt` of ICSA runs.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from uml_generator.domains.models import (
    AgenticConfig,
    AgenticMode,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.inference.generation_executor import GenerationExecutor
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaChatPromptBuilder, JinjaTextPromptBuilder
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.storage.dataset_store import get_dataset_store

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = BACKEND_ROOT / "resources" / "prompt" / "generation"
GOLDEN_DIR = Path(__file__).resolve().parent / "golden" / "prompts"

DATASET_ITEM = "se2_exams/20200904"
SEED = 21


@dataclass(frozen=True)
class PromptCase:
    """One combination of the prompt matrix."""

    prompt_format: PromptFormat
    supports_system_prompt: bool
    grammar_prompting: bool
    few_shot_k: int

    @property
    def name(self) -> str:
        return (
            f"{self.prompt_format.value}__sys-{int(self.supports_system_prompt)}"
            f"__gp-{int(self.grammar_prompting)}__fs-{self.few_shot_k}"
        )

    @property
    def golden_path(self) -> Path:
        return GOLDEN_DIR / f"{self.name}.txt"

    def config(self, agentic: bool = False) -> ModelConfig:
        return ModelConfig(
            task_type=TaskType.GENERATION,
            prompt_format=self.prompt_format,
            model_host=ModelHost.LLAMACPP,
            model="golden",
            few_shot_k=self.few_shot_k,
            grammar_prompting=self.grammar_prompting,
            dataset_item=DATASET_ITEM,
            seed=SEED,
            supports_system_prompt=self.supports_system_prompt,
            agentic=AgenticConfig(mode=AgenticMode.MODEL_TOOLS) if agentic else None,
        )


PROMPT_CASES = [
    PromptCase(prompt_format, system, grammar, k)
    for prompt_format in (PromptFormat.CHAT, PromptFormat.TEXT)
    for system in (True, False)
    for grammar in (True, False)
    for k in range(4)
]


def render_prompt(case: PromptCase, template_root: Path = TEMPLATE_ROOT, *, agentic: bool = False) -> str:
    """Renders a case with the templates in `template_root`, serialized like ICSA `prompt.txt`."""
    if case.prompt_format == PromptFormat.CHAT:
        builder = JinjaChatPromptBuilder(
            template_path=template_root / "chat.jsonl.jinja",
            grammar_path=template_root / "grammar.gbnf",
        )
    else:
        builder = JinjaTextPromptBuilder(
            template_path=template_root / "completion.md.jinja",
            grammar_path=template_root / "grammar.gbnf",
        )

    executor = GenerationExecutor(
        dataset_store=get_dataset_store(),
        prompt_builder=builder,
        provider_registry=ProviderRegistry(),
        few_shot_selector=StaticFewShotSelector(),
    )
    request, _ = executor._build_generation_request(case.config(agentic=agentic))
    return GenerationExecutor._serialize_request(request)
