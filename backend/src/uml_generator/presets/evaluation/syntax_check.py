"""Module for performing syntax checks on generated PlantUML diagrams.

This module provides the logic to extract PlantUML code from generated diagrams,
parse it to verify syntactic correctness, and run the evaluation across a dataset.
"""

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import SyntaxResult
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.single_diagram import check_syntax
from uml_generator.evalutation.preparators import SingleEvaluationPreparator
from uml_generator.evalutation.units import EvaluationUnit, SingleEvaluationUnit
from uml_generator.runners.evaluation_runner import run_evaluation

extractor = PlantUMLExtractor()


def syntax_evaluator(
    _: EvaluationConfig,
    unit: EvaluationUnit,
) -> SyntaxResult:
    """Evaluates the syntax of a generated PlantUML diagram.

    Args:
        _: The evaluation configuration.
        unit: The evaluation unit containing the experiment and generated diagram.

    Returns:
        A SyntaxResult indicating whether the diagram is syntactically valid
        and a list of error messages if not.

    Raises:
        TypeError: If the provided unit is not an instance of SingleEvaluationUnit.
    """
    if not isinstance(unit, SingleEvaluationUnit):
        raise TypeError("syntax_evaluator requires SingleEvaluationUnit")

    return check_syntax(unit.experiment.generated_diagram)


syntax_preparator = SingleEvaluationPreparator(
    make_config=lambda _: EvaluationConfig(),
)


def run_syntax_check():
    """Runs the syntax check evaluation over the dataset.

    This function triggers the evaluation runner using the syntax_evaluator
    and syntax_preparator.
    """
    run_evaluation(
        filter=lambda e: True,
        preparator=syntax_preparator,
        evaluator_name="syntax_check",
        evaluator=syntax_evaluator,
    )
