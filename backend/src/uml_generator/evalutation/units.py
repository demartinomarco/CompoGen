from dataclasses import dataclass
from typing import Protocol

from uml_generator.domains.models import Experiment


class EvaluationUnit(Protocol):
    def group_id(self) -> str:
        ...

    def run_id(self) -> str:
        ...


@dataclass(frozen=True)
class SingleEvaluationUnit:
    experiment: Experiment

    def group_id(self) -> str:
        return self.experiment.group_id

    def run_id(self) -> str:
        return self.experiment.run_id


@dataclass(frozen=True)
class GroupEvaluationUnit:
    experiments: list[Experiment]
    evaluation_group_id: str
    evaluation_run_id: str = "*"

    def group_id(self) -> str:
        return self.evaluation_group_id

    def run_id(self) -> str:
        return self.evaluation_run_id