from dataclasses import dataclass
from typing import Callable, Protocol

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import EvaluationPayload
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.units import EvaluationUnit


@dataclass(frozen=True)
class PreparedEvaluation:
    config: EvaluationConfig
    unit: EvaluationUnit


class EvaluationPreparator(Protocol):
    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]: ...


Evaluator = Callable[[EvaluationConfig, EvaluationUnit], EvaluationPayload]
