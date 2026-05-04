from __future__ import annotations

from dataclasses import dataclass

from uml_generator.domains.models import Experiment
from uml_generator.evalutation.units import EvaluationUnit


@dataclass(frozen=True)
class LLMEvaluationUnit(EvaluationUnit):
    experiment: Experiment
    specification: str
    eval_type: str
    reference_id: str | None = None
    reference_diagram: str | None = None

    def group_id(self) -> str:
        return self.experiment.group_id

    def run_id(self) -> str:
        suffix = f"llm-{self.eval_type}"
        if self.reference_id:
            suffix = f"{suffix}__ref-{self.reference_id}"
        return f"{self.experiment.run_id}__{suffix}"
