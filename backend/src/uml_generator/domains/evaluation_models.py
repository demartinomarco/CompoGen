from dataclasses import dataclass
from datetime import datetime

from uml_generator.domains.evaluation_payloads import EvaluationPayload
from uml_generator.domains.models import ModelConfig


@dataclass(frozen=True)
class EvaluationConfig:
    model_config: ModelConfig | None = None
    embedding_model: str | None = None


@dataclass(frozen=True)
class EvaluationResult:
    evaluator_name: str
    evaluated_at: datetime
    experiment_group_id: str
    experiment_run_id: str
    eval_id: str
    eval_config: EvaluationConfig
    result: EvaluationPayload
