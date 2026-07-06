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
    """

    reference_diagram: str | None = None
    dataset_item: str | None = None
    experiment_run_id: str | None = None
    specification: str | None = None
    model_config: ModelConfig | None = None
    provider_registry: ProviderRegistry | None = None
    embedding_model: str | None = None
    llm_eval_few_shot_k: int = 0
