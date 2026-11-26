"""Map a resolved ``GenerationRequest`` onto the existing ``ModelConfig`` executor path.

The mapping is pure and does not change ``ModelConfig``. Features that ``ModelConfig`` cannot express
yet (RAG, similarity-based few-shot selection, extra exclusions, free-text specifications without a
source item) are reported by ``unsupported_features`` so callers can reject or warn until M1 lands.
"""
from __future__ import annotations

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
    TaskType,
)

GRAMMAR_PATH = "./resources/prompt/generation/grammar.gbnf"
LLAMACPP_REASONING_FORMAT = "deepseek"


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
    if request.agentic.enabled and request.agentic.metrics is not None:
        missing.append("agentic_metrics")
    return missing


def to_model_config(
    request: GenerationRequest,
    *,
    embedding_model: str | None = None,
    context_size: int | None = None,
) -> ModelConfig:
    """Convert a **resolved** request (see ``constraints.resolve_and_validate``) into a ``ModelConfig``.

    Args:
        request: The resolved request. Unresolved ``None`` values get the same defaults as the resolver
            would pick for a chat model.
        embedding_model: Embedding model for the in-process agentic tools (``AgenticConfig``).
        context_size: ``n_ctx`` for llama.cpp (``ModelCapabilities.context_size``).

    Returns:
        A ``ModelConfig`` with ``task_type=generation``. ``dataset_item`` is the source item id, or ``""``
        for free-text specifications (the current executor needs a dataset item; M1 lifts this).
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
        cot = p.cot.enabled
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
        dataset_item=request.source_item_id or "",
        seed=d.seed,
        supports_system_prompt=system_prompt,
        agentic=agentic,
        gemini=gemini,
        openai=openai,
        mistral=mistral,
        llamacpp=llamacpp,
    )
