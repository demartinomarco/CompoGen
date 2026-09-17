"""Evaluation units for UML generation.

This module defines the protocols and data structures used to group experiments
for evaluation purposes.
"""
from dataclasses import dataclass
from typing import Protocol

from uml_generator.domains.models import Experiment


class EvaluationUnit(Protocol):
    """Protocol defining a unit that can be evaluated.

    An EvaluationUnit provides identification for the group and run it belongs to.
    """
    def group_id(self) -> str:
        """Returns the group identifier.

        Returns:
            str: The group ID.
        """
        ...

    def run_id(self) -> str:
        """Returns the run identifier.

        Returns:
            str: The run ID.
        """
        ...


@dataclass(frozen=True)
class SingleEvaluationUnit:
    """An evaluation unit consisting of a single experiment.

    Attributes:
        experiment: The experiment to be evaluated.
    """
    experiment: Experiment

    def group_id(self) -> str:
        """Returns the group identifier of the associated experiment.

        Returns:
            str: The group ID.
        """
        return self.experiment.group_id

    def run_id(self) -> str:
        """Returns the run identifier of the associated experiment.

        Returns:
            str: The run ID.
        """
        return self.experiment.run_id


@dataclass(frozen=True)
class GroupEvaluationUnit:
    """An evaluation unit consisting of a group of experiments.

    Attributes:
        experiments: A list of experiments in the evaluation group.
        evaluation_group_id: The identifier for the evaluation group.
        evaluation_run_id: The identifier for the evaluation run. Defaults to "*".
    """
    experiments: list[Experiment]
    evaluation_group_id: str
    evaluation_run_id: str = "*"

    def group_id(self) -> str:
        """Returns the evaluation group identifier.

        Returns:
            str: The group ID.
        """
        return self.evaluation_group_id

    def run_id(self) -> str:
        """Returns the evaluation run identifier.

        Returns:
            str: The run ID.
        """
        return self.evaluation_run_id
