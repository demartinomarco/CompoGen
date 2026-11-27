"""Execution context for UML diagram generation tools.

This module defines the data structures used to pass internal state to tools
callable by the LLM without exposing that state in the tool's schema.
"""
from __future__ import annotations

from dataclasses import dataclass

from uml_generator.domains.models import ModelConfig
from uml_generator.inference.provider_registry import ProviderRegistry


@dataclass(frozen=True)
class DiagramToolContext:
    """Hidden execution context for model-callable diagram tools.

    The LLM only sees explicit tool arguments, such as {"diagram": "..."}.
    Reference diagrams, specifications, model config and provider access stay
    internal to avoid leaking the answer through tool schemas.

    Attributes:
        reference_diagram: The original diagram used as a reference.
        dataset_item: The specific item from the dataset being processed.
        experiment_run_id: Identifier for the current experiment run.
        specification: The UML specification or requirements.
        model_config: Configuration settings for the model.
        provider_registry: Registry of available model providers.
        embedding_model: Name or ID of the embedding model used.
        llm_eval_few_shot_k: Number of few-shot examples for LLM evaluation.
        exclude_item_ids: Items the agent must never see (target + leak filter; MCP tools, M4).
        session_id: Generation session id forwarded to the MCP server.
        allowed_metrics: Metrics the evaluation tool may run (None = any).
        user_reference_diagram: The diagram the user attached for the agent (MCP tools compare only
            against it; ``reference_diagram`` is the target's own diagram, used by the in-process tools).
    """

    reference_diagram: str | None = None
    dataset_item: str | None = None
    experiment_run_id: str | None = None
    specification: str | None = None
    model_config: ModelConfig | None = None
    provider_registry: ProviderRegistry | None = None
    embedding_model: str | None = None
    llm_eval_few_shot_k: int = 0
    exclude_item_ids: tuple[str, ...] = ()
    session_id: str | None = None
    allowed_metrics: tuple[str, ...] | None = None
    user_reference_diagram: str | None = None
