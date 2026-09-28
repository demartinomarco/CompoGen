from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from joblib import Parallel, delayed

from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.domains.models import Experiment
from uml_generator.evalutation.types import (
    EvaluationPreparator,
    Evaluator,
    PreparedEvaluation,
)
from uml_generator.runners.evaluation_planner import (
    append_evaluation_plan_event,
    evaluation_exists,
)
from uml_generator.runners.progress import JobTimer, ProgressTracker, format_duration
from uml_generator.storage.evaluation_store import (
    create_evaluations_root,
    generate_eval_id,
    write_evaluation_result,
)
from uml_generator.storage.experiment_store import load_all_experiments

experiment_root_dir = Path("experiments")
eval_root_dir = Path("evaluations")


@dataclass(frozen=True)
class EvaluationJobResult:
    item: PreparedEvaluation
    result: object | None
    error: str | None = None


def _run_prepared_evaluation_worker(
    item: PreparedEvaluation,
    evaluator: Evaluator,
) -> EvaluationJobResult:
    try:
        return EvaluationJobResult(
            item=item,
            result=evaluator(item.config, item.unit),
        )
    except Exception as exc:
        return EvaluationJobResult(
            item=item,
            result=None,
            error=str(exc),
        )


def _handle_job_result(
    *,
    job_result: EvaluationJobResult,
    evaluator_name: str,
) -> None:
    item = job_result.item
    group_id = item.unit.group_id()
    run_id = item.unit.run_id()

    if job_result.error is not None:
        append_evaluation_plan_event(
            root_dir=eval_root_dir,
            event="failed",
            evaluator_name=evaluator_name,
            eval_config=item.config,
            eval_unit=item.unit,
            message=job_result.error,
        )
        print(f"Failed [group={group_id}] [run={run_id}]: {job_result.error}")
        return

    evaluation_result = EvaluationResult(
        evaluator_name=evaluator_name,
        evaluated_at=datetime.now(),
        experiment_group_id=group_id,
        experiment_run_id=run_id,
        eval_id=generate_eval_id(evaluator_name, item.unit),
        eval_config=item.config,
        result=job_result.result,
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

    # print(f"Saved [group={group_id}] [run={run_id}] -> {path}")


def run_evaluation(
    filter: Callable[[Experiment], bool],
    preparator: EvaluationPreparator,
    evaluator_name: str,
    evaluator: Evaluator,
    *,
    skip_completed: bool = True,
    n_jobs: int = 1,
    prefer: str = "processes",
) -> None:
    """Evaluate the filtered experiments; with n_jobs > 1 in parallel workers (prefer="threads" for
    evaluators that mostly wait on remote APIs). Each result is stored as soon as it arrives, so an
    interrupted run resumes where it stopped."""
    experiments = load_all_experiments(experiment_root_dir)
    create_evaluations_root(eval_root_dir)

    filtered = [e for e in experiments if filter(e)]
    prepared = preparator.prepare(filtered)

    pending: list[PreparedEvaluation] = []

    for item in prepared:
        if skip_completed and evaluation_exists(
            eval_root_dir,
            evaluator_name=evaluator_name,
            eval_unit=item.unit,
            eval_config=item.config,
        ):
            append_evaluation_plan_event(
                root_dir=eval_root_dir,
                event="skipped",
                evaluator_name=evaluator_name,
                eval_config=item.config,
                eval_unit=item.unit,
                message="already completed",
            )
            continue

        pending.append(item)

    print(
        f"Prepared {len(prepared)} evaluation units for "
        f"evaluator={evaluator_name} with n_jobs={n_jobs}; "
        f"pending={len(pending)}"
    )
    if n_jobs == 1:
        tracker = ProgressTracker(total=len(pending), window_size=10)

        for index, item in enumerate(pending, start=1):
            group_id = item.unit.group_id()
            run_id = item.unit.run_id()

            print(
                tracker.status_line(
                    index,
                    evaluator=evaluator_name,
                    group=group_id,
                    run=run_id,
                )
            )

            timer = JobTimer()

            job_result = _run_prepared_evaluation_worker(item, evaluator)

            _handle_job_result(
                job_result=job_result,
                evaluator_name=evaluator_name,
            )

            duration = timer.elapsed_seconds
            tracker.record_job(duration)

            if job_result.error is not None:
                print(
                    f"{tracker.prefix(index)} Failed "
                    f"[job took {format_duration(duration)}] "
                    f"[elapsed={format_duration(tracker.elapsed_seconds())}] "
                    f"[eta={format_duration(tracker.eta_seconds() or 0)}]"
                )
            else:
                print(
                    f"{tracker.prefix(index)} Completed "
                    f"[job took {format_duration(duration)}] "
                    f"[elapsed={format_duration(tracker.elapsed_seconds())}] "
                    f"[eta={format_duration(tracker.eta_seconds() or 0)}]"
                )
    else:
        job_results = Parallel(
            n_jobs=n_jobs,
            prefer=prefer,
            verbose=10,
            return_as="generator_unordered",
        )(delayed(_run_prepared_evaluation_worker)(item, evaluator) for item in pending)

        for job_result in job_results:
            _handle_job_result(
                job_result=job_result,
                evaluator_name=evaluator_name,
            )
