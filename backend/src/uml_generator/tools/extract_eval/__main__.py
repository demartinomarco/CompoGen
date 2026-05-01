from __future__ import annotations

import csv
import logging
import math
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.domains.evaluation_payloads import MatrixResult, SyntaxResult
from uml_generator.domains.models import Experiment
from uml_generator.presets.evaluation.evaluation_common import (
    group_id_for_generated_evaluation,
)
from uml_generator.storage.evaluation_store import load_all_evaluations
from uml_generator.storage.experiment_store import load_all_experiments
from uml_generator.storage.json_io import timestamp_slug

LOGGER = logging.getLogger(__name__)

DEFAULT_EXPERIMENT_ROOT = Path("experiments")
DEFAULT_EVALUATION_ROOT = Path("evaluations")
DEFAULT_OUTPUT = Path("evaluations_aggregated.csv")

BASE_COLUMNS = [
    "experiment_id",
    "experiment_date",
    "experiment_path",
    "reference_name",
    "syntax_correct",
    "syntax_error",
]

# Rename evaluator prefixes into the requested CSV column names.
# Everything not listed here will keep its evaluator name as the metric prefix.
EVALUATOR_COLUMN_PREFIXES = {
    # Existing graph evaluator names look like:
    # graph_similarity_diagram_base_00
    # graph_similarity_diagram_base_01
    "graph_similarity_diagram_base_00": "graph_greedy_matched_fraction_diagonal_base_00",
    "graph_similarity_diagram_base_01": "graph_greedy_matched_fraction_diagonal_base_01",
    # Add or adjust these names if your LLM evaluator presets use different names.
    "self_semantic_score_extrinsic": "self_semantic_score_extrinsic",
    "self_semantic_score_intrinsic": "self_semantic_score_intrinsic",
    "gemini_semantic_score_extrinsic": "gemini_semantic_score_extrinsic",
    "gemini_semantic_score_intrinsic": "gemini_semantic_score_intrinsic",
}


def experiment_key(group_id: str, run_id: str) -> tuple[str, str]:
    return group_id, run_id


def make_experiment_id(group_id: str, run_id: str) -> str:
    return f"{group_id}__{run_id}"


def experiment_path(root_dir: Path, experiment: Experiment) -> Path:
    return (
        root_dir
        / "groups"
        / experiment.group_id
        / "runs"
        / experiment.run_id
        / timestamp_slug(experiment.date)
    )


def normalize_scalar(value: Any) -> Any:
    if value is None:
        return ""

    if isinstance(value, float):
        if math.isnan(value):
            return ""
        return value

    if isinstance(value, bool):
        return int(value)

    return value


def metric_prefix(evaluator_name: str) -> str:
    return EVALUATOR_COLUMN_PREFIXES.get(evaluator_name, evaluator_name)


def ensure_row(
    rows: dict[tuple[str, str], dict[str, Any]],
    *,
    experiment: Experiment,
    experiment_root: Path,
) -> dict[str, Any]:
    key = experiment_key(experiment.group_id, experiment.run_id)

    if key not in rows:
        rows[key] = {
            "experiment_id": make_experiment_id(experiment.group_id, experiment.run_id),
            "experiment_date": experiment.date.isoformat(),
            "experiment_path": str(experiment_path(experiment_root, experiment)),
            "reference_name": experiment.model_config.dataset_item,
            "syntax_correct": "",
            "syntax_error": "",
        }

    return rows[key]


def add_syntax_result(
    rows: dict[tuple[str, str], dict[str, Any]],
    *,
    evaluation: EvaluationResult,
    experiment: Experiment | None,
    experiment_root: Path,
) -> None:
    LOGGER.debug(
        "add_syntax_result called: evaluator=%s group=%s run=%s result_type=%s result=%r experiment_found=%s",
        evaluation.evaluator_name,
        evaluation.experiment_group_id,
        evaluation.experiment_run_id,
        type(evaluation.result).__name__,
        evaluation.result,
        experiment is not None,
    )

    if not isinstance(evaluation.result, SyntaxResult):
        LOGGER.debug(
            "Skipping syntax branch because result is not SyntaxResult: evaluator=%s group=%s run=%s result_type=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
            type(evaluation.result).__name__,
        )
        return

    if experiment is None:
        LOGGER.warning(
            "Skipping syntax evaluation because matching experiment was not found: "
            "evaluator=%s group=%s run=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
        )
        return

    row = ensure_row(
        rows,
        experiment=experiment,
        experiment_root=experiment_root,
    )

    row["syntax_correct"] = int(evaluation.result.is_valid)
    row["syntax_error"] = "; ".join(evaluation.result.errors)

    LOGGER.debug(
        "Stored syntax result: experiment_id=%s reference_name=%s syntax_correct=%r syntax_error=%r",
        row.get("experiment_id"),
        row.get("reference_name"),
        row.get("syntax_correct"),
        row.get("syntax_error"),
    )


def matrix_row_values(matrix: list[list[float]], row_index: int) -> list[float]:
    if row_index >= len(matrix):
        return []

    values = matrix[row_index]

    # Defensive tolerance in case a diagonal is serialized as a flat list in a
    # local branch despite MatrixResult typing it as list[list[float]].
    if not isinstance(values, list):
        return [values]

    return values


def add_matrix_result(
    rows: dict[tuple[str, str], dict[str, Any]],
    *,
    evaluation: EvaluationResult,
    experiments_by_evaluation_group_and_dataset_item: dict[tuple[str, str], Experiment],
    experiment_root: Path,
) -> set[str]:
    if not isinstance(evaluation.result, MatrixResult):
        return set()

    added_columns: set[str] = set()
    prefix = metric_prefix(evaluation.evaluator_name)
    item_names = evaluation.result.item_names
    matrix = evaluation.result.matrix

    for row_index, dataset_item in enumerate(item_names):
        experiment = experiments_by_evaluation_group_and_dataset_item.get(
            (
                evaluation.experiment_group_id,
                dataset_item,
            )
        )

        if experiment is None:
            print(
                "Skipping matrix row because matching experiment was not found: "
                f"evaluation_group={evaluation.experiment_group_id}, "
                f"dataset_item={dataset_item}, "
                f"evaluator={evaluation.evaluator_name}"
            )
            continue

        row = ensure_row(
            rows,
            experiment=experiment,
            experiment_root=experiment_root,
        )

        values = matrix_row_values(matrix, row_index)

        # Diagonal/group-per-item result:
        # item_names[i] belongs to exactly one experiment, and matrix[i][0]
        # or matrix[i][i] is the value associated to that same experiment.
        if len(values) == 1:
            column = prefix
            row[column] = normalize_scalar(values[0])
            added_columns.add(column)
            continue

        # Full matrix result:
        # The row still belongs to exactly one experiment, but each value gets
        # a separate column named by the compared item.
        for col_index, value in enumerate(values):
            if col_index >= len(item_names):
                column = f"{prefix}/{col_index}"
            else:
                column = f"{prefix}/{item_names[col_index]}"

            row[column] = normalize_scalar(value)
            added_columns.add(column)

    return added_columns


def object_to_dict(obj: Any) -> dict[str, Any]:
    if is_dataclass(obj):
        return asdict(obj)
    if isinstance(obj, dict):
        return obj
    return {}


def add_score_like_result(
    rows: dict[tuple[str, str], dict[str, Any]],
    *,
    evaluation: EvaluationResult,
    experiment: Experiment | None,
    experiment_root: Path,
) -> set[str]:
    """
    Handles future/optional single-experiment LLM-style evaluation payloads that
    have a `score` attribute or {"score": ...} shape.
    """
    result = evaluation.result

    if isinstance(result, (SyntaxResult, MatrixResult)):
        return set()

    score = getattr(result, "score", None)
    if score is None:
        result_dict = object_to_dict(result)
        score = result_dict.get("score")

    if score is None:
        return set()

    if experiment is None:
        print(
            "Skipping score-like evaluation because matching experiment was not found: "
            f"group={evaluation.experiment_group_id}, "
            f"run={evaluation.experiment_run_id}, "
            f"evaluator={evaluation.evaluator_name}"
        )
        return set()

    row = ensure_row(
        rows,
        experiment=experiment,
        experiment_root=experiment_root,
    )

    column = metric_prefix(evaluation.evaluator_name)
    row[column] = normalize_scalar(score)
    return {column}


def build_experiments_by_evaluation_group_and_dataset_item(
    experiments: list[Experiment],
) -> dict[tuple[str, str], Experiment]:
    """
    Maps a group-evaluation identity back to the real experiments it summarizes.

    Example:
      evaluation group id:
        gemini__gemini-3-flash-preview__lissa__seed-5__fs-0__gp-1

      item_names[0]:
        lissa/teammates

      resolves to experiment:
        group_id = gemini__gemini-3-flash-preview__fs-0__gp-1
        run_id   = lissa/teammates__seed-5
    """
    mapping: dict[tuple[str, str], Experiment] = {}

    for experiment in experiments:
        try:
            evaluation_group_id = group_id_for_generated_evaluation(experiment)
        except Exception as exc:
            print(
                "Could not compute generated evaluation group id for experiment "
                f"group={experiment.group_id}, run={experiment.run_id}: {exc}"
            )
            continue

        mapping[
            (
                evaluation_group_id,
                experiment.model_config.dataset_item,
            )
        ] = experiment

    return mapping


def aggregate_evaluations(
    *,
    experiment_root: Path,
    evaluation_root: Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    experiments = load_all_experiments(experiment_root)
    evaluations = load_all_evaluations(evaluation_root)

    LOGGER.info("Loaded %d experiments from %s", len(experiments), experiment_root)
    LOGGER.info("Loaded %d evaluations from %s", len(evaluations), evaluation_root)

    syntax_evaluations = [
        evaluation
        for evaluation in evaluations
        if evaluation.evaluator_name == "syntax_check"
    ]
    LOGGER.info("Loaded %d syntax_check evaluations", len(syntax_evaluations))

    for evaluation in syntax_evaluations[:10]:
        LOGGER.debug(
            "Sample syntax evaluation: group=%s run=%s result_type=%s result=%r",
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
            type(evaluation.result).__name__,
            evaluation.result,
        )

    experiments_by_key: dict[tuple[str, str], Experiment] = {
        experiment_key(e.group_id, e.run_id): e for e in experiments
    }

    experiments_by_evaluation_group_and_dataset_item = (
        build_experiments_by_evaluation_group_and_dataset_item(experiments)
    )

    LOGGER.info("Built %d direct experiment lookup keys", len(experiments_by_key))
    LOGGER.info(
        "Built %d group-evaluation lookup keys",
        len(experiments_by_evaluation_group_and_dataset_item),
    )

    rows: dict[tuple[str, str], dict[str, Any]] = {}
    dynamic_columns: set[str] = set()

    # Seed rows from experiments so experiments with missing evaluations still appear.
    for experiment in experiments:
        ensure_row(
            rows,
            experiment=experiment,
            experiment_root=experiment_root,
        )

    LOGGER.info("Seeded %d CSV rows from experiments", len(rows))

    seen_syntax = 0
    written_syntax = 0
    skipped_syntax_no_experiment = 0
    skipped_syntax_wrong_type = 0

    for evaluation in evaluations:
        single_experiment = experiments_by_key.get(
            experiment_key(
                evaluation.experiment_group_id,
                evaluation.experiment_run_id,
            )
        )

        LOGGER.debug(
            "Processing evaluation: evaluator=%s group=%s run=%s result_type=%s direct_experiment_found=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
            type(evaluation.result).__name__,
            single_experiment is not None,
        )

        if evaluation.evaluator_name == "syntax_check":
            seen_syntax += 1

            if not isinstance(evaluation.result, SyntaxResult):
                skipped_syntax_wrong_type += 1
                LOGGER.warning(
                    "syntax_check has unexpected result type: group=%s run=%s type=%s result=%r",
                    evaluation.experiment_group_id,
                    evaluation.experiment_run_id,
                    type(evaluation.result).__name__,
                    evaluation.result,
                )
            elif single_experiment is None:
                skipped_syntax_no_experiment += 1
                LOGGER.warning(
                    "syntax_check has no matching experiment: group=%s run=%s",
                    evaluation.experiment_group_id,
                    evaluation.experiment_run_id,
                )
            else:
                written_syntax += 1

        if isinstance(evaluation.result, SyntaxResult):
            add_syntax_result(
                rows,
                evaluation=evaluation,
                experiment=single_experiment,
                experiment_root=experiment_root,
            )
            continue

        if isinstance(evaluation.result, MatrixResult):
            dynamic_columns.update(
                add_matrix_result(
                    rows,
                    evaluation=evaluation,
                    experiments_by_evaluation_group_and_dataset_item=(
                        experiments_by_evaluation_group_and_dataset_item
                    ),
                    experiment_root=experiment_root,
                )
            )
            continue

        dynamic_columns.update(
            add_score_like_result(
                rows,
                evaluation=evaluation,
                experiment=single_experiment,
                experiment_root=experiment_root,
            )
        )

    LOGGER.info(
        "Syntax summary: seen=%d written=%d skipped_wrong_type=%d skipped_no_experiment=%d",
        seen_syntax,
        written_syntax,
        skipped_syntax_wrong_type,
        skipped_syntax_no_experiment,
    )

    populated_syntax_rows = [
        row for row in rows.values() if row.get("syntax_correct") != ""
    ]
    LOGGER.info(
        "Rows with populated syntax_correct before write: %d/%d",
        len(populated_syntax_rows),
        len(rows),
    )

    for row in populated_syntax_rows[:10]:
        LOGGER.debug(
            "Sample populated syntax row: experiment_id=%s reference_name=%s syntax_correct=%r",
            row.get("experiment_id"),
            row.get("reference_name"),
            row.get("syntax_correct"),
        )

    columns = BASE_COLUMNS + sorted(dynamic_columns)

    LOGGER.debug("CSV columns: %s", columns)

    ordered_rows = sorted(
        rows.values(),
        key=lambda row: (
            str(row.get("experiment_id", "")),
            str(row.get("reference_name", "")),
        ),
    )

    return ordered_rows, columns


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    LOGGER.info("Writing CSV to %s", path)
    LOGGER.info("CSV columns include syntax_correct=%s", "syntax_correct" in columns)

    syntax_rows = [row for row in rows if row.get("syntax_correct") != ""]
    LOGGER.info(
        "Rows with populated syntax_correct at write time: %d/%d",
        len(syntax_rows),
        len(rows),
    )

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()

        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def main() -> None:
    log_path = Path("eval_export_debug.log")

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_path, mode="w", encoding="utf-8"),
        ],
    )

    rows, columns = aggregate_evaluations(
        experiment_root=Path("experiments"),
        evaluation_root=Path("evaluations"),
    )

    write_csv(Path("eval.csv"), rows, columns)

    LOGGER.info("Debug log written to %s", log_path)
    print(f"Wrote {len(rows)} rows and {len(columns)} columns to eval.csv")
    print(f"Debug log written to {log_path}")


if __name__ == "__main__":
    main()
