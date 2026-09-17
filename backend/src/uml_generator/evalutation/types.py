"""Types and protocols for the evaluation process of UML generation.

This module defines the data structures and interfaces used to prepare and execute
evaluations against generated UML diagrams.
"""
from dataclasses import dataclass
from typing import Callable, Protocol

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import EvaluationPayload
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.units import EvaluationUnit


@dataclass(frozen=True)
class PreparedEvaluation:
    """A pairing of evaluation configuration and unit for a single evaluation run.

    Attributes:
        config: The configuration settings for the evaluation.
        unit: The specific unit of work or artifact being evaluated.
    """
    config: EvaluationConfig
    unit: EvaluationUnit


class EvaluationPreparator(Protocol):
    """Protocol for components that prepare evaluations from a set of experiments."""

    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]:
        """Prepares the evaluations based on the provided experiments.

        Args:
            experiments: A list of experiments to be evaluated.

        Returns:
            A list of prepared evaluations ready for execution.
        """
        ...


Evaluator = Callable[[EvaluationConfig, EvaluationUnit], EvaluationPayload]
