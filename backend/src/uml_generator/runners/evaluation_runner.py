from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from src.uml_generator.runners.evaluation_planner import (
    append_evaluation_plan_event,
    evaluation_exists,
)
from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.types import EvaluationPreparator, Evaluator
from uml_generator.storage.evaluation_store import (
    create_evaluations_root,
    generate_eval_id,
    write_evaluation_result,
)
from uml_generator.storage.experiment_store import load_all_experiments

experiment_root_dir = Path("experiments")
eval_root_dir = Path("evaluations")


def run_evaluation(
    filter: Callable[[Experiment], bool],
    preparator: EvaluationPreparator,
    evaluator_name: str,
    evaluator: Evaluator,
    *,
    skip_completed: bool = True,
) -> None:
    experiments = load_all_experiments(experiment_root_dir)
    _ = create_evaluations_root(eval_root_dir)

    filtered = [e for e in experiments if filter(e)]
    prepared = preparator.prepare(filtered)

    for item in prepared:
        group_id = item.unit.group_id()
        run_id = item.unit.run_id()

        print(
            f"Evaluating [group={group_id}] [run={run_id}] [evaluator={evaluator_name}]"
        )

        if skip_completed and evaluation_exists(
            eval_root_dir,
            evaluator_name=evaluator_name,
            eval_unit=item.unit,
            eval_config=item.config,
        ):
            print(
                f"Skipping [group={group_id}] [run={run_id}] [evaluator={evaluator_name}]"
            )
            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="skipped",
                evaluator_name=evaluator_name,
                eval_config=item.config,
                eval_unit=item.unit,
                message="already completed",
            )
            continue

        try:
            result = evaluator(item.config, item.unit)

            evaluation_result = EvaluationResult(
                evaluator_name=evaluator_name,
                evaluated_at=datetime.now(),
                experiment_group_id=group_id,
                experiment_run_id=run_id,
                eval_id=generate_eval_id(evaluator_name, item.unit),
                eval_config=item.config,
                result=result,
            )

            path = write_evaluation_result(eval_root_dir, evaluation_result)

            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="completed",
                evaluator_name=evaluator_name,
                eval_config=item.config,
                eval_unit=item.unit,
                result_path=str(path),
            )

        except Exception as e:
            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="failed",
                evaluator_name=evaluator_name,
                eval_config=item.config,
                eval_unit=item.unit,
                message=str(e),
            )
            raise
