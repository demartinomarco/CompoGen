"""This module provides preparators for preparing evaluation units from experiments.
"""
from collections.abc import Callable
from dataclasses import dataclass

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.types import PreparedEvaluation
from uml_generator.evalutation.units import GroupEvaluationUnit, SingleEvaluationUnit
from uml_generator.domains.models import Experiment


@dataclass(frozen=True)
class SingleEvaluationPreparator:
    """Preparator for single experiment evaluations.

    Attributes:
        make_config: A callable that creates an EvaluationConfig for a given Experiment.
    """
    make_config: Callable[[Experiment], EvaluationConfig]

    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]:
        """Prepares evaluations for each experiment individually.

        Args:
            experiments: A list of experiments to be prepared for evaluation.

        Returns:
            A list of prepared evaluations, each containing a config and a single evaluation unit.
        """
        return [
            PreparedEvaluation(
                config=self.make_config(experiment),
                unit=SingleEvaluationUnit(experiment),
            )
            for experiment in experiments
        ]


@dataclass(frozen=True)
class GroupEvaluationPreparator:
    """Preparator for grouped experiment evaluations.

    Attributes:
        group_by: A callable that determines the group key for a given Experiment.
        make_config: A callable that creates an EvaluationConfig for a list of Experiments.
    """
    group_by: Callable[[Experiment], str]
    make_config: Callable[[list[Experiment]], EvaluationConfig]

    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]:
        """Prepares evaluations for groups of experiments.

        Args:
            experiments: A list of experiments to be grouped and prepared for evaluation.

        Returns:
            A list of prepared evaluations, each containing a config and a group evaluation unit.
        """
        grouped: dict[str, list[Experiment]] = {}

        for experiment in experiments:
            key = self.group_by(experiment)
            grouped.setdefault(key, []).append(experiment)

        prepared: list[PreparedEvaluation] = []

        for group_id, group_experiments in grouped.items():
            prepared.append(
                PreparedEvaluation(
                    config=self.make_config(group_experiments),
                    unit=GroupEvaluationUnit(
                        experiments=sorted(
                            group_experiments,
                            key=lambda e: self.group_by(e),
                        ),
                        evaluation_group_id=group_id
                    ),
                )
            )

        return prepared
