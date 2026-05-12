from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import SyntaxResult
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser.errors import ParserError
from uml_generator.evalutation.plantuml_parser.parser import Parser
from uml_generator.evalutation.preparators import SingleEvaluationPreparator
from uml_generator.evalutation.units import EvaluationUnit, SingleEvaluationUnit
from uml_generator.runners.evaluation_runner import run_evaluation

extractor = PlantUMLExtractor()


def syntax_evaluator(
    _: EvaluationConfig,
    unit: EvaluationUnit,
) -> SyntaxResult:
    if not isinstance(unit, SingleEvaluationUnit):
        raise TypeError("syntax_evaluator requires SingleEvaluationUnit")

    diagram = unit.experiment.generated_diagram
    diagram = PlantUMLExtractor.extract(diagram)
    try:
        __ = Parser(text=diagram).parse()
        return SyntaxResult(
            is_valid=True,
            errors=[],
        )
    except ParserError as e:
        return SyntaxResult(
            is_valid=False,
            errors=[e.message],
        )


syntax_preparator = SingleEvaluationPreparator(
    make_config=lambda _: EvaluationConfig(),
)


def run_syntax_check():
    run_evaluation(
        filter=lambda e: True,
        preparator=syntax_preparator,
        evaluator_name="syntax_check",
        evaluator=syntax_evaluator,
    )
