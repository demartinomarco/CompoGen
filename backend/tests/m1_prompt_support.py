"""Helpers of the M1 prompt-matrix goldens (PLAN §3.4), shared by the test and the generator.

Every row of the matrix is rendered through the real path (`GenerationExecutor.prepare_prompt` with
`PromptingOptions`, the ICSA random selector or the in-process **lexical** retriever, the real templates)
for one dataset item and seed, and serialized like the ICSA `prompt.txt`. Semantic retrieval needs an
embedding endpoint, so the goldens use lexical retrieval (the layout is the same).

Regenerate: `PYTHONPATH=src python tests/golden/make_m1_prompt_goldens.py` (from `backend/`).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from uml_generator.domains.models import ModelConfig, ModelHost, PromptFormat, PromptingOptions, TaskType
from uml_generator.inference.generation_executor import GenerationExecutor, PreparedPrompt
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaChatPromptBuilder, JinjaTextPromptBuilder
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.prompts.retrieval import InProcessExampleRetriever
from uml_generator.storage.dataset_store import get_dataset_store

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = BACKEND_ROOT / "resources" / "prompt" / "generation"
GOLDEN_DIR = Path(__file__).resolve().parent / "golden" / "prompts_m1"

DATASET_ITEM = "se2_exams/20200904"
SOURCE_ITEM_ID = "se2_exams_20200904"
SEED = 21
FEW_SHOT_K = 2
RAG_K = 2


@dataclass(frozen=True)
class MatrixRow:
    """One mode of the §3.4 matrix."""

    name: str
    few_shot_k: int
    options: PromptingOptions
    formats: tuple[PromptFormat, ...]


def _options(**kwargs) -> PromptingOptions:
    return PromptingOptions(source_item_id=SOURCE_ITEM_ID, exclude_item_ids=(SOURCE_ITEM_ID,), **kwargs)


CHAT_TEXT = (PromptFormat.CHAT, PromptFormat.TEXT)
CHAT = (PromptFormat.CHAT,)

# CoT is chat-only (native thinking is a chat-template feature; the service rejects text + CoT).
MATRIX = (
    MatrixRow("fs", FEW_SHOT_K, _options(), CHAT_TEXT),
    MatrixRow("cot", 0, _options(cot=True), CHAT),
    MatrixRow("rag", 0, _options(rag_enabled=True, rag_k=RAG_K, rag_mode="lexical"), CHAT_TEXT),
    MatrixRow("fs_cot", FEW_SHOT_K, _options(cot=True), CHAT),
    MatrixRow("fs_rag", FEW_SHOT_K, _options(rag_enabled=True, rag_k=RAG_K, rag_mode="lexical",
                                             few_shot_selection="lexical"), CHAT_TEXT),
    MatrixRow("rag_cot", 0, _options(rag_enabled=True, rag_k=FEW_SHOT_K, rag_mode="lexical", cot=True), CHAT),
    MatrixRow("fs_rag_cot", FEW_SHOT_K, _options(rag_enabled=True, rag_k=RAG_K, rag_mode="lexical",
                                                 few_shot_selection="lexical", cot=True), CHAT),
)


@dataclass(frozen=True)
class M1Case:
    row: MatrixRow
    prompt_format: PromptFormat
    system: bool

    @property
    def name(self) -> str:
        return f"{self.row.name}__{self.prompt_format.value}__sys-{int(self.system)}"

    @property
    def golden_path(self) -> Path:
        return GOLDEN_DIR / f"{self.name}.txt"

    def config(self) -> ModelConfig:
        return ModelConfig(
            task_type=TaskType.GENERATION,
            prompt_format=self.prompt_format,
            model_host=ModelHost.LLAMACPP,
            model="golden",
            few_shot_k=self.row.few_shot_k,
            grammar_prompting=False,
            dataset_item=DATASET_ITEM,
            seed=SEED,
            supports_system_prompt=self.system,
        )


M1_CASES = [
    M1Case(row, prompt_format, system)
    for row in MATRIX
    for prompt_format in row.formats
    for system in ((True, False) if prompt_format == PromptFormat.CHAT else (False,))
]


def make_executor(prompt_format: PromptFormat, retriever=None) -> GenerationExecutor:
    if prompt_format == PromptFormat.CHAT:
        builder = JinjaChatPromptBuilder(
            template_path=TEMPLATE_ROOT / "chat.jsonl.jinja", grammar_path=TEMPLATE_ROOT / "grammar.gbnf"
        )
    else:
        builder = JinjaTextPromptBuilder(
            template_path=TEMPLATE_ROOT / "completion.md.jinja", grammar_path=TEMPLATE_ROOT / "grammar.gbnf"
        )
    return GenerationExecutor(
        dataset_store=get_dataset_store(),
        prompt_builder=builder,
        provider_registry=ProviderRegistry(),
        few_shot_selector=StaticFewShotSelector(),
        retriever=retriever if retriever is not None else InProcessExampleRetriever(),
    )


def prepare(case: M1Case, **option_overrides) -> PreparedPrompt:
    options = replace(case.row.options, **option_overrides) if option_overrides else case.row.options
    return make_executor(case.prompt_format).prepare_prompt(case.config(), options)


def render(case: M1Case) -> str:
    return GenerationExecutor._serialize_request(prepare(case).request)
