from pathlib import Path
from typing import Any

from uml_generator.domains.models import Experiment
from uml_generator.runners.evaluation_runner import run_evaluation


def syntax_check(experiment: Experiment) -> dict[str, Any]:
    diagram = experiment.generated_diagram
    is_valid = diagram.strip().startswith("@startuml") and diagram.strip().endswith(
        "@enduml"
    )
    return {
        "valid": is_valid,
        "length": len(diagram),
    }


def line_count(experiment: Experiment) -> int:
    return len(experiment.generated_diagram.splitlines())


def all_experiments(_: Experiment) -> bool:
    return True


def identity(experiment: Experiment) -> Experiment:
    return experiment


def run_syntax_check():
    run_evaluation(
        experiment_root_dir=Path("./experiments"),
        eval_root_dir=Path("./evaluations"),
        filter=all_experiments,
        eval_parameters=identity,
        eval_methods=[syntax_check, line_count],
        skip_completed=True,
    )
