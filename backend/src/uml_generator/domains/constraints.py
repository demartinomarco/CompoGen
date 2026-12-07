"""Configuration constraints for generation requests: one source of truth (PLAN §3.5).

``resolve_and_validate`` fills server-side defaults, applies **coercions** (auto-fixes, reported as
``Adjustment``) and detects **violations** (reported as ``Violation``; the request must be rejected with
422). ``RULES`` is the serializable description of the same rules, served by ``GET /v1/capabilities``
so the frontend can disable or coerce controls.

Silent defaults (``None`` -> value) are not reported; only changes to values the client set are.
"""
from __future__ import annotations

from typing import Iterable, Union

from pydantic import Field

from uml_generator.domains.capabilities import CatalogDefaults, CatalogStatus, ModelCapabilities, ModelCatalog
from uml_generator.domains.contracts.agent import (
    AGENT_METRICS,
    AGENT_TOOL_IDS,
    AGENT_TOOLS,
    AgentMetricInfo,
    AgentToolInfo,
)
from uml_generator.domains.contracts.common import ContractModel
from uml_generator.domains.contracts.generation import (
    AGENTIC_MAX_ITERATIONS_MAX,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MAX_TOKENS_THINKING,
    FEW_SHOT_K_MAX,
    FEW_SHOT_K_MIN,
    RAG_K_MAX,
    RAG_K_MIN,
    FewShotSelection,
    GenerationRequest,
)
from uml_generator.domains.contracts.issues import (
    Adjustment,
    ConstraintRule,
    ConstraintViolationResponse,
    RuleKind,
    Violation,
)
from uml_generator.domains.contracts.search import SearchModesRule, search_modes_rules
from uml_generator.domains.models import ModelHost, PromptFormat

Issue = Union[Adjustment, Violation]

# --------------------------------------------------------------------------------------------------
# Rule catalogue
# --------------------------------------------------------------------------------------------------

_V, _C, _S = RuleKind.VIOLATION, RuleKind.COERCION, RuleKind.SCHEMA

RULES: tuple[ConstraintRule, ...] = (
    ConstraintRule(
        id="model_known", kind=_V, fields=["model.host", "model.model", "model.location"],
        description="The model must be in the catalog (discovered from the endpoint, or an API model whose key is set) "
        "with the same host and location.",
    ),
    ConstraintRule(
        id="model_can_generate", kind=_V, fields=["model.model"], requires=["!embedding"],
        description="Embedding models cannot be used for generation.",
    ),
    ConstraintRule(
        id="prompt_format_supported", kind=_V, fields=["prompting.format"], requires=["prompt_formats"],
        description="The prompt format must be one of the model's prompt_formats "
        "(default: chat when supported, else text).",
    ),
    ConstraintRule(
        id="text_only_model", kind=_V,
        fields=["prompting.system_prompt", "prompting.cot.enabled", "agentic.enabled"],
        requires=["prompt_formats"],
        description="Text-only (pre-trained) models: no system prompt, no CoT, no agentic mode.",
    ),
    ConstraintRule(
        id="system_prompt_supported", kind=_V, fields=["prompting.system_prompt"],
        requires=["supports_system_prompt"],
        description="A system prompt needs chat format and a model with supports_system_prompt "
        "(default: the model's flag for chat, false for text).",
    ),
    ConstraintRule(
        id="cot_requires_thinking", kind=_V, fields=["prompting.cot.enabled"], requires=["supports_thinking"],
        description="CoT is native thinking and needs supports_thinking. There is no prompt-level fallback.",
    ),
    ConstraintRule(
        id="cot_requires_chat", kind=_V, fields=["prompting.cot.enabled", "prompting.format"],
        description="CoT (native thinking) needs the chat prompt format: thinking is switched on through the "
        "chat template, which text completion does not use.",
    ),
    ConstraintRule(
        id="agentic_requires_tools", kind=_V, fields=["agentic.enabled"], requires=["supports_tools"],
        description="Agentic mode needs a model with supports_tools.",
    ),
    ConstraintRule(
        id="agentic_requires_chat", kind=_V, fields=["agentic.enabled", "prompting.format"],
        description="Agentic mode needs the chat prompt format.",
    ),
    ConstraintRule(
        id="agentic_thinking_requires_thinking", kind=_V, fields=["agentic.thinking"],
        requires=["supports_thinking"],
        description="Thinking between the agent's tool calls needs a model with native thinking "
        "(supports_thinking). Leave it unset to follow the model.",
    ),
    ConstraintRule(
        id="agentic_tools_known", kind=_V, fields=["agentic.tools"],
        description="agentic.tools must be agent tools listed in `agent_tools` (MCP tools).",
    ),
    ConstraintRule(
        id="reference_matches_excluded_item", kind=_V, fields=["agentic.reference_diagram"],
        description="The agent's reference diagram must not be (a near-copy of) a diagram of an item excluded "
        "for this generation (source item, near-duplicates); checked server-side (domains/reference_guard.py).",
    ),
    ConstraintRule(
        id="gcd_requires_llamacpp", kind=_V, fields=["prompting.gcd"],
        requires=["model_host=llamacpp", "supports_gcd"],
        description="Grammar-constrained decoding only for llama.cpp models with supports_gcd. "
        "API models use grammar prompting instead.",
    ),
    ConstraintRule(
        id="gcd_not_with_cot", kind=_V, fields=["prompting.gcd", "prompting.cot.enabled"],
        description="GCD cannot be combined with CoT (the grammar constrains output from the first token).",
    ),
    ConstraintRule(
        id="gcd_not_with_agentic", kind=_V, fields=["prompting.gcd", "agentic.enabled"],
        description="GCD cannot be combined with agentic mode (tool calls are not grammar-conformant).",
    ),
    ConstraintRule(
        id="max_tokens_within_context", kind=_V, fields=["decoding.max_tokens"], requires=["context_size"],
        description="decoding.max_tokens must not exceed the model's context_size (when known).",
    ),
    ConstraintRule(
        id="source_item_known", kind=_V, fields=["source_item_id"],
        description="source_item_id must be a dataset item id (<dataset>_<item>). Checked by the generation "
        "service, which has the dataset store.",
    ),
    ConstraintRule(
        id="agentic_excludes_prompting", kind=_C,
        fields=["prompting.few_shot.enabled", "prompting.rag.enabled", "prompting.cot.enabled"],
        description="Agentic mode turns few-shot, RAG and CoT off: the agent searches the dataset for examples "
        "with its tools, and reasons with native thinking between tool calls (agentic.thinking).",
    ),
    ConstraintRule(
        id="rag_cot_forces_few_shot", kind=_C,
        fields=["prompting.few_shot.enabled", "prompting.few_shot.k"],
        description="RAG + CoT is coerced to Few-shot + RAG + CoT: few-shot is turned on; if its k is 0 it "
        f"becomes min(rag.k, {FEW_SHOT_K_MAX}).",
    ),
    ConstraintRule(
        id="few_shot_k_zero", kind=_C, fields=["prompting.few_shot.enabled"],
        description="Few-shot enabled with k = 0 is turned off.",
    ),
    ConstraintRule(
        id="few_shot_selection_follows_rag", kind=_C, fields=["prompting.few_shot.selection"],
        description="Few-shot selection is random without RAG and equal to the RAG mode (lexical/semantic) "
        "with RAG.",
    ),
    ConstraintRule(
        id="few_shot_k_range", kind=_S, fields=["prompting.few_shot.k"],
        description=f"few_shot.k in [{FEW_SHOT_K_MIN}, {FEW_SHOT_K_MAX}].",
    ),
    ConstraintRule(
        id="rag_k_range", kind=_S, fields=["prompting.rag.k"],
        description=f"rag.k in [{RAG_K_MIN}, {RAG_K_MAX}].",
    ),
    ConstraintRule(
        id="agentic_max_iterations_range", kind=_S, fields=["agentic.max_iterations"],
        description=f"agentic.max_iterations in [1, {AGENTIC_MAX_ITERATIONS_MAX}].",
    ),
)

RULES_BY_ID: dict[str, ConstraintRule] = {rule.id: rule for rule in RULES}


# --------------------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------------------


class ConstraintViolationError(ValueError):
    """Raised by ``validate_or_raise``; carries the issues for a 422 response."""

    def __init__(self, violations: list[Violation], adjustments: list[Adjustment] | None = None):
        self.violations = violations
        self.adjustments = adjustments or []
        super().__init__("; ".join(f"[{v.rule}] {v.message}" for v in violations))

    def to_response(self) -> ConstraintViolationResponse:
        return ConstraintViolationResponse(violations=self.violations, adjustments=self.adjustments)


def split_issues(issues: Iterable[Issue]) -> tuple[list[Adjustment], list[Violation]]:
    adjustments: list[Adjustment] = []
    violations: list[Violation] = []
    for issue in issues:
        (violations if isinstance(issue, Violation) else adjustments).append(issue)
    return adjustments, violations


# --------------------------------------------------------------------------------------------------
# Resolver
# --------------------------------------------------------------------------------------------------


def _violation(rule: str, field: str, message: str) -> Violation:
    return Violation(rule=rule, field=field, message=message)


def _lookup(
    request: GenerationRequest, capabilities: ModelCapabilities | ModelCatalog
) -> ModelCapabilities | None:
    if isinstance(capabilities, ModelCatalog):
        return capabilities.find(request.model.host, request.model.model)
    if capabilities.model_host == request.model.host and capabilities.model == request.model.model:
        return capabilities
    return None


def resolve_and_validate(
    request: GenerationRequest,
    capabilities: ModelCapabilities | ModelCatalog,
) -> tuple[GenerationRequest, list[Issue]]:
    """Apply defaults and the §3.5 constraints.

    Args:
        request: The validated client request (not modified).
        capabilities: The whole catalog, or the capabilities of the requested model.

    Returns:
        ``(resolved_request, issues)``. If any issue is a ``Violation`` the request must be rejected;
        the returned request is then only partially resolved.
    """
    resolved = request.model_copy(deep=True)
    issues: list[Issue] = []

    caps = _lookup(resolved, capabilities)
    if caps is None:
        issues.append(_violation(
            "model_known", "model.model",
            f"Unknown model {resolved.model.model!r} for host {resolved.model.host.value!r}.",
        ))
        return resolved, issues

    model = resolved.model
    if model.location is None:
        model.location = caps.location
    elif model.location != caps.location:
        issues.append(_violation(
            "model_known", "model.location",
            f"Model {model.model!r} is {caps.location.value}, not {model.location.value}.",
        ))

    if not caps.can_generate:
        issues.append(_violation("model_can_generate", "model.model", f"{model.model!r} is an embedding model."))

    p = resolved.prompting
    formats = caps.prompt_formats or []
    text_only = PromptFormat.CHAT not in formats

    # --- prompt format and system prompt ---------------------------------------------------------
    if p.format is None:
        p.format = PromptFormat.CHAT if not text_only else PromptFormat.TEXT
    elif p.format not in formats:
        issues.append(_violation(
            "prompt_format_supported", "prompting.format",
            f"{model.model!r} supports {[f.value for f in formats]}, not {p.format.value!r}.",
        ))

    if p.system_prompt is None:
        p.system_prompt = bool(caps.supports_system_prompt) and p.format == PromptFormat.CHAT and not text_only
    elif p.system_prompt:
        if text_only:
            issues.append(_violation("text_only_model", "prompting.system_prompt",
                                     f"{model.model!r} is text-only: no system prompt."))
        elif p.format != PromptFormat.CHAT or not caps.supports_system_prompt:
            issues.append(_violation(
                "system_prompt_supported", "prompting.system_prompt",
                "A system prompt needs chat format and a model that supports system prompts.",
            ))

    # --- agentic excludes few-shot / RAG / CoT (coercion, before the CoT checks) -------------------
    if resolved.agentic.enabled:
        for field, setting, label in (
            ("prompting.few_shot.enabled", p.few_shot, "Few-shot"),
            ("prompting.rag.enabled", p.rag, "RAG"),
            ("prompting.cot.enabled", p.cot, "CoT"),
        ):
            if setting.enabled:
                issues.append(Adjustment(
                    rule="agentic_excludes_prompting", field=field, old=True, new=False,
                    message=f"{label} is off in agentic mode.",
                ))
                setting.enabled = False

    # --- CoT -------------------------------------------------------------------------------------
    if p.cot.enabled:
        if text_only:
            issues.append(_violation("text_only_model", "prompting.cot.enabled",
                                     f"{model.model!r} is text-only: no CoT."))
        elif not caps.supports_thinking:
            issues.append(_violation("cot_requires_thinking", "prompting.cot.enabled",
                                     f"{model.model!r} has no native thinking."))
        if not text_only and p.format == PromptFormat.TEXT:
            issues.append(_violation("cot_requires_chat", "prompting.cot.enabled",
                                     "CoT (native thinking) needs the chat prompt format."))

    # --- agentic ---------------------------------------------------------------------------------
    agentic = resolved.agentic.enabled
    if agentic:
        if text_only:
            issues.append(_violation("text_only_model", "agentic.enabled",
                                     f"{model.model!r} is text-only: no agentic mode."))
        else:
            if not caps.supports_tools:
                issues.append(_violation("agentic_requires_tools", "agentic.enabled",
                                         f"{model.model!r} does not support tool calls."))
            if p.format != PromptFormat.CHAT:
                issues.append(_violation("agentic_requires_chat", "agentic.enabled",
                                         "Agentic mode needs the chat prompt format."))
        thinking = resolved.agentic.thinking
        if thinking is None:
            resolved.agentic.thinking = bool(caps.supports_thinking) and not text_only
        elif thinking and (text_only or not caps.supports_thinking):
            issues.append(_violation("agentic_thinking_requires_thinking", "agentic.thinking",
                                     f"{model.model!r} has no native thinking."))
        unknown_tools = sorted(set(resolved.agentic.tools or ()) - set(AGENT_TOOL_IDS))
        if unknown_tools:
            issues.append(_violation("agentic_tools_known", "agentic.tools",
                                     f"Unknown agent tools: {', '.join(unknown_tools)}."))

    # --- GCD -------------------------------------------------------------------------------------
    if p.gcd:
        if model.host != ModelHost.LLAMACPP or not caps.supports_gcd:
            issues.append(_violation(
                "gcd_requires_llamacpp", "prompting.gcd",
                "GCD is only available for llama.cpp models; use grammar prompting instead.",
            ))
        if p.cot.enabled:
            issues.append(_violation("gcd_not_with_cot", "prompting.gcd", "GCD cannot be combined with CoT."))
        if agentic:
            issues.append(_violation("gcd_not_with_agentic", "prompting.gcd",
                                     "GCD cannot be combined with agentic mode."))

    # --- decoding --------------------------------------------------------------------------------
    max_tokens = resolved.decoding.max_tokens
    if max_tokens is not None and caps.context_size is not None and max_tokens > caps.context_size:
        issues.append(_violation(
            "max_tokens_within_context", "decoding.max_tokens",
            f"max_tokens={max_tokens} exceeds the context size {caps.context_size}.",
        ))

    # --- G12: default output cap (silent default, llama.cpp only) -----------------------------------
    if max_tokens is None and model.host == ModelHost.LLAMACPP:
        resolved.decoding.max_tokens = default_max_tokens(
            thinking=p.cot.enabled or (agentic and bool(resolved.agentic.thinking)),
            context_size=caps.context_size,
        )

    # --- coercions: few-shot / RAG / CoT -----------------------------------------------------------
    fs, rag = p.few_shot, p.rag
    if rag.enabled and p.cot.enabled and not fs.enabled:
        issues.append(Adjustment(
            rule="rag_cot_forces_few_shot", field="prompting.few_shot.enabled", old=False, new=True,
            message="RAG + CoT is run as Few-shot + RAG + CoT.",
        ))
        fs.enabled = True
        if fs.k == 0:
            new_k = min(rag.k, FEW_SHOT_K_MAX)
            issues.append(Adjustment(
                rule="rag_cot_forces_few_shot", field="prompting.few_shot.k", old=0, new=new_k,
                message=f"Few-shot k set to min(rag.k, {FEW_SHOT_K_MAX}).",
            ))
            fs.k = new_k

    if fs.enabled and fs.k == 0:
        issues.append(Adjustment(
            rule="few_shot_k_zero", field="prompting.few_shot.enabled", old=True, new=False,
            message="Few-shot with k = 0 is off.",
        ))
        fs.enabled = False

    expected = FewShotSelection(rag.mode.value) if rag.enabled else FewShotSelection.RANDOM
    if fs.selection is None:
        fs.selection = expected
    elif fs.selection != expected:
        if fs.enabled:
            issues.append(Adjustment(
                rule="few_shot_selection_follows_rag", field="prompting.few_shot.selection",
                old=fs.selection.value, new=expected.value,
                message="Few-shot selection is random without RAG and the RAG mode with RAG.",
            ))
        fs.selection = expected

    # --- leak filter (M1 adds near-duplicates) -----------------------------------------------------
    if resolved.source_item_id and resolved.source_item_id not in resolved.exclude_item_ids:
        resolved.exclude_item_ids = [resolved.source_item_id, *resolved.exclude_item_ids]
    resolved.exclude_item_ids = list(dict.fromkeys(resolved.exclude_item_ids))

    return resolved, issues


def default_max_tokens(*, thinking: bool, context_size: int | None) -> int:
    """The output cap used when a llama.cpp request sets none (G12)."""
    cap = DEFAULT_MAX_TOKENS_THINKING if thinking else DEFAULT_MAX_TOKENS
    return min(cap, context_size) if context_size else cap


def validate_or_raise(
    request: GenerationRequest,
    capabilities: ModelCapabilities | ModelCatalog,
) -> tuple[GenerationRequest, list[Adjustment]]:
    """``resolve_and_validate`` that raises ``ConstraintViolationError`` on any violation."""
    resolved, issues = resolve_and_validate(request, capabilities)
    adjustments, violations = split_issues(issues)
    if violations:
        raise ConstraintViolationError(violations, adjustments)
    return resolved, adjustments


# --------------------------------------------------------------------------------------------------
# GET /v1/capabilities
# --------------------------------------------------------------------------------------------------


class Limits(ContractModel):
    few_shot_k_min: int = FEW_SHOT_K_MIN
    few_shot_k_max: int = FEW_SHOT_K_MAX
    rag_k_min: int = RAG_K_MIN
    rag_k_max: int = RAG_K_MAX
    agentic_max_iterations_max: int = AGENTIC_MAX_ITERATIONS_MAX
    default_max_tokens: int = DEFAULT_MAX_TOKENS
    default_max_tokens_thinking: int = DEFAULT_MAX_TOKENS_THINKING


class CapabilitiesResponse(ContractModel):
    """Response of ``GET /v1/capabilities``."""

    models: list[ModelCapabilities]
    defaults: CatalogDefaults | None = Field(
        default=None,
        description="Default generation, judge and embedding models (with fallback and calibration status).",
    )
    catalog_status: CatalogStatus | None = Field(
        default=None, description="Where the model list came from (endpoint discovery or static overlay)."
    )
    rules: list[ConstraintRule]
    limits: Limits = Field(default_factory=Limits)
    search_modes: list[SearchModesRule]
    agent_tools: list[AgentToolInfo] = Field(
        default_factory=lambda: list(AGENT_TOOLS),
        description="Tools the agent can use in agentic mode (MCP tools; `agentic.tools` takes their ids).",
    )
    agent_metrics: list[AgentMetricInfo] = Field(
        default_factory=lambda: list(AGENT_METRICS),
        description="Metrics that can be allowed for the agent's evaluate_diagram tool (`agentic.metrics`): "
        "the intrinsic ones, plus the extrinsic ones (`needs_user_reference`), available when the user "
        "provides a reference diagram (`agentic.reference_diagram`). The agent never compares against "
        "dataset diagrams.",
    )


def capabilities_response(catalog: ModelCatalog) -> CapabilitiesResponse:
    return CapabilitiesResponse(
        models=catalog.models,
        defaults=catalog.defaults,
        catalog_status=catalog.status,
        rules=list(RULES),
        search_modes=search_modes_rules(),
    )
