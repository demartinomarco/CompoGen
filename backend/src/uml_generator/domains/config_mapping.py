"""Map a resolved ``GenerationRequest`` onto the existing ``ModelConfig`` executor path.

The mapping is pure and does not change ``ModelConfig``. Features that ``ModelConfig`` cannot express
yet (RAG, similarity-based few-shot selection, extra exclusions, free-text specifications without a
source item) are reported by ``unsupported_features``. M1 expresses them with ``PromptingOptions``
(``to_prompting_options``), passed to the executors beside the ``ModelConfig``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from uml_generator.domains.contracts.generation import FewShotSelection, GenerationRequest
from uml_generator.domains.models import (
    AgenticConfig,
    AgenticMode,
    GeminiParams,
    LlamaCPPParams,
    MistralParams,
    ModelConfig,
    ModelHost,
    OpenAIParams,
    PromptFormat,
    PromptingOptions,
    TaskType,
)

if TYPE_CHECKING:
    from uml_generator.storage.dataset_store import DatasetItem

GRAMMAR_PATH = "./resources/prompt/generation/grammar.gbnf"
LLAMACPP_REASONING_FORMAT = "deepseek"


def dataset_item_key(
    item_id: str | None,
    dataset_store: Mapping[str, "DatasetItem"] | None = None,
) -> str:
    """The dataset-store key (``<dataset>/<item>``, what ``ModelConfig.dataset_item`` holds) of a
    contract item id (``<dataset>_<item>``, ``DatasetItem.make_item_id``).

    Store keys are accepted as they are. ``None``/empty (free text) maps to ``""``.

    Raises:
        ValueError: If no dataset item has this id.
    """
    if not item_id:
        return ""
    if dataset_store is None:
        from uml_generator.storage.dataset_store import get_dataset_store

        dataset_store = get_dataset_store()
    if item_id in dataset_store:
        return item_id
    for key, item in dataset_store.items():
        if item.make_item_id() == item_id:
            return key
    raise ValueError(f"Unknown dataset item {item_id!r}.")


def few_shot_k(request: GenerationRequest) -> int:
    """Effective number of few-shot examples (0 when few-shot is off)."""
    fs = request.prompting.few_shot
    return fs.k if fs.enabled else 0


def unsupported_features(request: GenerationRequest) -> list[str]:
    """Request features the current ``ModelConfig`` executor path ignores."""
    p = request.prompting
    missing: list[str] = []
    if request.source_item_id is None:
        missing.append("free_text_specification")
    if p.rag.enabled:
        missing.append("rag")
    if p.few_shot.enabled and p.few_shot.selection not in (None, FewShotSelection.RANDOM):
        missing.append("similarity_few_shot_selection")
    if p.few_shot.enabled and p.few_shot.datasets is not None:
        missing.append("few_shot_datasets")
    extra_exclusions = set(request.exclude_item_ids) - {request.source_item_id}
    if extra_exclusions:
        missing.append("exclude_item_ids")
    return missing


def to_prompting_options(request: GenerationRequest) -> PromptingOptions:
    """The M1 prompting options of a **resolved** request (they go beside the ``ModelConfig``).

    Together, ``to_model_config`` + ``to_prompting_options`` express every feature listed by
    ``unsupported_features`` (``agentic.metrics`` goes to ``agentic_metrics``, M4).
    """
    p = request.prompting
    fs, rag = p.few_shot, p.rag
    selection = fs.selection.value if fs.selection is not None else (
        rag.mode.value if rag.enabled else FewShotSelection.RANDOM.value
    )
    exclude = list(request.exclude_item_ids)
    if request.source_item_id and request.source_item_id not in exclude:
        exclude.insert(0, request.source_item_id)
    return PromptingOptions(
        specification=request.specification,
        source_item_id=request.source_item_id,
        few_shot_selection=selection,
        few_shot_datasets=tuple(fs.datasets) if fs.datasets is not None else None,
        rag_enabled=rag.enabled,
        rag_k=rag.k,
        rag_mode=rag.mode.value,
        rag_datasets=tuple(rag.datasets) if rag.datasets is not None else None,
        rag_target=rag.target.value,
        cot=p.cot.enabled,
        exclude_item_ids=tuple(dict.fromkeys(exclude)),
        agentic_metrics=(
            tuple(m.value for m in request.agentic.metrics)
            if request.agentic.enabled and request.agentic.metrics is not None else None
        ),
        agentic_reference_diagram=request.agentic.reference_diagram if request.agentic.enabled else None,
    )


def to_model_config(
    request: GenerationRequest,
    *,
    embedding_model: str | None = None,
    context_size: int | None = None,
    dataset_store: Mapping[str, "DatasetItem"] | None = None,
) -> ModelConfig:
    """Convert a **resolved** request (see ``constraints.resolve_and_validate``) into a ``ModelConfig``.

    Args:
        request: The resolved request. Unresolved ``None`` values get the same defaults as the resolver
            would pick for a chat model.
        embedding_model: Embedding model for the in-process agentic tools (``AgenticConfig``).
        context_size: ``n_ctx`` for llama.cpp (``ModelCapabilities.context_size``).
        dataset_store: Store used to map ``source_item_id`` to its store key (default: the global
            dataset store).

    Returns:
        A ``ModelConfig`` with ``task_type=generation``. ``dataset_item`` is the dataset-store key of the
        source item (``dataset_item_key``), or ``""`` for free-text specifications (the executor then
        uses an ad-hoc item built from ``PromptingOptions.specification``).
    """
    p = request.prompting
    d = request.decoding
    host = request.model.host
    prompt_format = p.format or PromptFormat.CHAT
    system_prompt = p.system_prompt if p.system_prompt is not None else prompt_format == PromptFormat.CHAT

    agentic = None
    if request.agentic.enabled:
        agentic = AgenticConfig(
            mode=AgenticMode.MODEL_TOOLS,
            max_tool_iterations=request.agentic.max_iterations,
            enabled_tools=tuple(request.agentic.tools) if request.agentic.tools is not None else None,
            embedding_model=embedding_model,
        )

    llamacpp = gemini = openai = mistral = None
    if host == ModelHost.LLAMACPP:
        # Native thinking: CoT, or the agent's reasoning between tool calls (agentic.thinking; CoT is
        # always off in agentic mode, see constraints.agentic_excludes_prompting).
        cot = p.cot.enabled or (request.agentic.enabled and bool(request.agentic.thinking))
        llamacpp = LlamaCPPParams(
            n_ctx=context_size,
            temperature=d.temperature,
            top_k=d.top_k,
            max_new_tokens=d.max_tokens,
            grammar_constrained_generation=p.gcd,
            grammar_path=GRAMMAR_PATH,
            server_jinja=True,
            server_reasoning_format=LLAMACPP_REASONING_FORMAT,
            enable_thinking=cot,
            preserve_thinking=cot,
            parse_tool_calls=request.agentic.enabled,
        )
    elif host == ModelHost.GEMINI:
        gemini = GeminiParams(temperature=d.temperature, top_k=d.top_k)
    elif host == ModelHost.OPENAI:
        openai = OpenAIParams(temperature=d.temperature)
    elif host == ModelHost.MISTRAL:
        mistral = MistralParams(temperature=d.temperature)

    return ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=prompt_format,
        model_host=host,
        model=request.model.model,
        few_shot_k=few_shot_k(request),
        grammar_prompting=p.grammar_prompting,
        dataset_item=dataset_item_key(request.source_item_id, dataset_store),
        seed=d.seed,
        supports_system_prompt=system_prompt,
        agentic=agentic,
        gemini=gemini,
        openai=openai,
        mistral=mistral,
        llamacpp=llamacpp,
    )
