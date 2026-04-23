from collections.abc import Callable
from dataclasses import dataclass

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.types import PreparedEvaluation
from uml_generator.evalutation.units import GroupEvaluationUnit, SingleEvaluationUnit
from uml_generator.domains.models import Experiment


@dataclass(frozen=True)
class SingleEvaluationPreparator:
    make_config: Callable[[Experiment], EvaluationConfig]

    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]:
        return [
            PreparedEvaluation(
                config=self.make_config(experiment),
                unit=SingleEvaluationUnit(experiment),
            )
            for experiment in experiments
        ]


@dataclass(frozen=True)
class GroupEvaluationPreparator:
    group_by: Callable[[Experiment], str]
    make_config: Callable[[list[Experiment]], EvaluationConfig]

    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]:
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
