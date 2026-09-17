from __future__ import annotations

"""
This module defines evaluation units specifically for LLM-based evaluation of UML diagrams.
"""

from dataclasses import dataclass

from uml_generator.domains.models import Experiment
from uml_generator.evalutation.units import EvaluationUnit


@dataclass(frozen=True)
class LLMEvaluationUnit(EvaluationUnit):
    """
    An evaluation unit that uses an LLM to evaluate the quality of a generated UML diagram.

    Attributes:
        experiment (Experiment): The experiment context this evaluation unit belongs to.
        specification (str): The specification used for evaluation.
        eval_type (str): The type of evaluation being performed (e.g., 'correctness').
        reference_id (str | None): Optional ID of a reference diagram for comparison.
        reference_diagram (str | None): Optional reference diagram content.
    """
    experiment: Experiment
    specification: str
    eval_type: str
    reference_id: str | None = None
    reference_diagram: str | None = None

    def group_id(self) -> str:
        """
        Returns the group identifier associated with the experiment.

        Returns:
            str: The group ID of the experiment.
        """
        return self.experiment.group_id

    def run_id(self) -> str:
        """
        Generates a unique run identifier for the evaluation.

        The run ID is composed of the experiment's run ID, the evaluation type,
        and optionally the reference ID.

        Returns:
            str: The computed run identifier.
        """
        suffix = f"llm-{self.eval_type}"
        if self.reference_id:
            suffix = f"{suffix}__ref-{self.reference_id}"
        return f"{self.experiment.run_id}__{suffix}"
