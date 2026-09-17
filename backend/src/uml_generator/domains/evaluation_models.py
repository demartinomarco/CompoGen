"""Domain models for the evaluation pipeline.

This module defines the configuration and result structures used to track and
persist evaluation measurements across different models and experiment runs.
"""

from dataclasses import dataclass
from datetime import datetime

from uml_generator.domains.evaluation_payloads import EvaluationPayload
from uml_generator.domains.models import ModelConfig


@dataclass(frozen=True)
class EvaluationConfig:
    """Configuration settings for a specific evaluation run.

    Attributes:
        model_config (ModelConfig | None): Configuration of the model being evaluated.
        embedding_model (str | None): Name or ID of the embedding model used for semantic evaluation.
    """
    model_config: ModelConfig | None = None
    embedding_model: str | None = None


@dataclass(frozen=True)
class EvaluationResult:
    """The outcome of a single evaluation measurement.

    Attributes:
        evaluator_name (str): Name of the evaluator tool used (e.g., 'CodeBLEU', 'GraphSimilarity').
        evaluated_at (datetime): Timestamp of when the evaluation was performed.
        experiment_group_id (str): ID of the experiment group.
        experiment_run_id (str): ID of the specific run within the group.
        eval_id (str): Unique identifier for this specific evaluation result.
        eval_config (EvaluationConfig): The configuration used for this evaluation.
        result (EvaluationPayload): The actual evaluation payload containing the metric values.
    """
    evaluator_name: str
    evaluated_at: datetime
    experiment_group_id: str
    experiment_run_id: str
    eval_id: str
    eval_config: EvaluationConfig
    result: EvaluationPayload
