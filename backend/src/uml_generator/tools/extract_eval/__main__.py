from __future__ import annotations

import argparse
import csv
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from uml_generator.domains.evaluation_models import EvaluationResult
from uml_generator.domains.evaluation_payloads import (
    LLMBinaryResult,
    MatrixResult,
    SyntaxResult,
)
from uml_generator.domains.models import Experiment, ModelHost
from uml_generator.presets.evaluation.evaluation_common import (
    group_id_for_generated_evaluation,
)
from uml_generator.storage.evaluation_store import load_all_evaluations
from uml_generator.storage.experiment_store import load_all_experiments
from uml_generator.storage.json_io import timestamp_slug

LOGGER = logging.getLogger(__name__)

DEFAULT_EXPERIMENT_ROOT = Path("experiments")
DEFAULT_EVALUATION_ROOT = Path("evaluations")
DEFAULT_OUTPUT = Path("eval.csv")
DEFAULT_LOG = Path("eval_export_debug.log")


LLM_SELF_COLUMN = "llm_self"
LLM_BIGGEST_IN_FAMILY_COLUMN = "llm_biggest_in_family"
LLM_GEMINI_COLUMN = "llm_gemini"
LLM_CHATGPT_COLUMN = "llm_chatgpt"

BASE_COLUMNS = [
    "experiment_id",
    "experiment_date",
    "experiment_path",
    "reference_name",
    "syntax_correct",
    "syntax_error",
    LLM_SELF_COLUMN,
    LLM_BIGGEST_IN_FAMILY_COLUMN,
    LLM_GEMINI_COLUMN,
    LLM_CHATGPT_COLUMN,
]

EVALUATOR_COLUMN_PREFIXES = {
    "graph_similarity_diagram_base_00": "graph_greedy_matched_fraction_diagonal_base_00",
    "graph_similarity_diagram_base_01": "graph_greedy_matched_fraction_diagonal_base_01",
}


ExperimentKey = tuple[str, str]


@dataclass
class AggregationStats:
    experiments_loaded: int = 0
    evaluations_loaded: int = 0

    syntax_seen: int = 0
    syntax_written: int = 0
    syntax_skipped_no_experiment: int = 0

    matrix_seen: int = 0
    matrix_values_written: int = 0
    matrix_skipped_no_experiment: int = 0

    llm_seen: int = 0
    llm_written: int = 0
    llm_skipped_no_experiment: int = 0
    llm_skipped_unclassified: int = 0

    score_like_written: int = 0


@dataclass
class AggregationContext:
    experiment_root: Path
    rows: dict[ExperimentKey, dict[str, Any]]
    experiments_by_key: dict[ExperimentKey, Experiment]
    experiments_by_group_eval_and_dataset_item: dict[tuple[str, str], Experiment]
    dynamic_columns: set[str]
    stats: AggregationStats


def experiment_key(group_id: str, run_id: str) -> ExperimentKey:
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

    if isinstance(value, bool):
        return int(value)

    if isinstance(value, float):
        return "" if math.isnan(value) else value

    return value


def metric_prefix(evaluator_name: str) -> str:
    return EVALUATOR_COLUMN_PREFIXES.get(evaluator_name, evaluator_name)


def ensure_row(
    rows: dict[ExperimentKey, dict[str, Any]],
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
            LLM_SELF_COLUMN: "",
            LLM_BIGGEST_IN_FAMILY_COLUMN: "",
            LLM_GEMINI_COLUMN: "",
            LLM_CHATGPT_COLUMN: "",
        }

    return rows[key]


def build_experiments_by_key(
    experiments: list[Experiment],
) -> dict[ExperimentKey, Experiment]:
    return {
        experiment_key(experiment.group_id, experiment.run_id): experiment
        for experiment in experiments
    }


def build_experiments_by_evaluation_group_and_dataset_item(
    experiments: list[Experiment],
) -> dict[tuple[str, str], Experiment]:
    mapping: dict[tuple[str, str], Experiment] = {}

    for experiment in experiments:
        try:
            evaluation_group_id = group_id_for_generated_evaluation(experiment)
        except Exception as exc:
            LOGGER.warning(
                "Could not compute generated evaluation group id for experiment "
                "group=%s run=%s: %s",
                experiment.group_id,
                experiment.run_id,
                exc,
            )
            continue

        mapping[
            (
                evaluation_group_id,
                experiment.model_config.dataset_item,
            )
        ] = experiment

    return mapping


def strip_llm_suffix(run_id: str) -> str:
    for marker in ("__llm-intrinsic", "__llm-extrinsic"):
        if marker in run_id:
            return run_id.split(marker, 1)[0]

    return run_id


def resolve_direct_experiment(
    evaluation: EvaluationResult,
    experiments_by_key: dict[ExperimentKey, Experiment],
) -> Experiment | None:
    direct = experiments_by_key.get(
        experiment_key(
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
        )
    )

    if direct is not None:
        return direct

    if isinstance(evaluation.result, LLMBinaryResult):
        base_run_id = strip_llm_suffix(evaluation.experiment_run_id)
        resolved = experiments_by_key.get(
            experiment_key(
                evaluation.experiment_group_id,
                base_run_id,
            )
        )

        LOGGER.debug(
            "LLM fallback lookup: evaluator=%s original_run=%s base_run=%s found=%s",
            evaluation.evaluator_name,
            evaluation.experiment_run_id,
            base_run_id,
            resolved is not None,
        )

        return resolved

    return None


def classify_llm_evaluator(
    evaluation: EvaluationResult,
    experiment: Experiment,
) -> str | None:
    eval_cfg = evaluation.eval_config.model_config
    gen_cfg = experiment.model_config

    if eval_cfg is None:
        return None

    if eval_cfg.model_host == gen_cfg.model_host and eval_cfg.model == gen_cfg.model:
        return LLM_SELF_COLUMN

    if eval_cfg.model_host == ModelHost.GEMINI:
        return LLM_GEMINI_COLUMN

    if eval_cfg.model_host == ModelHost.OPENAI:
        return LLM_CHATGPT_COLUMN

    if eval_cfg.model_host == ModelHost.LLAMACPP:
        return LLM_BIGGEST_IN_FAMILY_COLUMN

    return None


def llm_decision_label(result: LLMBinaryResult) -> str:
    if result.eval_type == "intrinsic":
        label = "intrinsic"
    elif result.reference_id:
        label = f"extrinsic:{result.reference_id}"
    else:
        label = "extrinsic"

    return f"{label}={normalize_scalar(result.decision)}"


def append_cell_value(row: dict[str, Any], column: str, value: str) -> None:
    existing = str(row.get(column) or "")

    if not existing:
        row[column] = value
        return

    parts = [part.strip() for part in existing.split(";") if part.strip()]
    if value not in parts:
        parts.append(value)

    row[column] = "; ".join(parts)


def add_syntax_result(
    context: AggregationContext,
    *,
    evaluation: EvaluationResult,
    experiment: Experiment | None,
) -> None:
    context.stats.syntax_seen += 1

    if experiment is None:
        context.stats.syntax_skipped_no_experiment += 1
        LOGGER.warning(
            "Skipping syntax evaluation because matching experiment was not found: "
            "evaluator=%s group=%s run=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
        )
        return

    result = evaluation.result
    if not isinstance(result, SyntaxResult):
        return

    row = ensure_row(
        context.rows,
        experiment=experiment,
        experiment_root=context.experiment_root,
    )

    row["syntax_correct"] = normalize_scalar(result.is_valid)
    row["syntax_error"] = "; ".join(result.errors)

    context.stats.syntax_written += 1


def matrix_row_values(
    matrix: list[list[float | None]], row_index: int
) -> list[float | None]:
    if row_index >= len(matrix):
        return []

    values = matrix[row_index]

    if not isinstance(values, list):
        return [values]

    return values


def add_matrix_result(
    context: AggregationContext,
    *,
    evaluation: EvaluationResult,
) -> None:
    result = evaluation.result
    if not isinstance(result, MatrixResult):
        return

    context.stats.matrix_seen += 1

    prefix = metric_prefix(evaluation.evaluator_name)
    item_names = result.item_names
    matrix = result.matrix

    for row_index, dataset_item in enumerate(item_names):
        experiment = context.experiments_by_group_eval_and_dataset_item.get(
            (
                evaluation.experiment_group_id,
                dataset_item,
            )
        )

        if experiment is None:
            context.stats.matrix_skipped_no_experiment += 1
            LOGGER.warning(
                "Skipping matrix row because matching experiment was not found: "
                "evaluation_group=%s dataset_item=%s evaluator=%s",
                evaluation.experiment_group_id,
                dataset_item,
                evaluation.evaluator_name,
            )
            continue

        row = ensure_row(
            context.rows,
            experiment=experiment,
            experiment_root=context.experiment_root,
        )

        values = matrix_row_values(matrix, row_index)

        if len(values) == 1:
            column = prefix
            row[column] = normalize_scalar(values[0])
            context.dynamic_columns.add(column)
            context.stats.matrix_values_written += 1
            continue

        # Comparison matrices are matrix[reference][generated] (compute_pairwise_matrix,
        # CodeEmbedding.compute_embedding_matrix): this run's scores are its column, one per
        # reference, and the references are named by ref_names (or item_names when square).
        reference_names = result.ref_names or item_names
        values = [
            reference_row[row_index] if row_index < len(reference_row) else None
            for reference_row in matrix
        ]

        for col_index, value in enumerate(values):
            compared_item = (
                str(col_index)
                if col_index >= len(reference_names)
                else reference_names[col_index]
            )

            column = f"{prefix}/{compared_item}"
            row[column] = normalize_scalar(value)
            context.dynamic_columns.add(column)
            context.stats.matrix_values_written += 1


def add_llm_binary_result(
    context: AggregationContext,
    *,
    evaluation: EvaluationResult,
    experiment: Experiment | None,
) -> None:
    result = evaluation.result
    if not isinstance(result, LLMBinaryResult):
        return

    context.stats.llm_seen += 1

    if experiment is None:
        context.stats.llm_skipped_no_experiment += 1
        LOGGER.warning(
            "Skipping LLM evaluation because matching experiment was not found: "
            "evaluator=%s group=%s run=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
        )
        return

    column = classify_llm_evaluator(evaluation, experiment)

    eval_cfg = evaluation.eval_config.model_config
    LOGGER.debug(
        "LLM classification: evaluator=%s eval_host=%s eval_model=%s "
        "gen_host=%s gen_model=%s column=%s eval_type=%s reference_id=%s decision=%r",
        evaluation.evaluator_name,
        eval_cfg.model_host.value if eval_cfg else None,
        eval_cfg.model if eval_cfg else None,
        experiment.model_config.model_host.value,
        experiment.model_config.model,
        column,
        result.eval_type,
        result.reference_id,
        result.decision,
    )

    if column is None:
        context.stats.llm_skipped_unclassified += 1
        LOGGER.warning(
            "Skipping LLM evaluation because evaluator bucket could not be classified: "
            "evaluator=%s group=%s run=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
        )
        return

    row = ensure_row(
        context.rows,
        experiment=experiment,
        experiment_root=context.experiment_root,
    )

    append_cell_value(row, column, llm_decision_label(result))
    context.stats.llm_written += 1


def add_score_like_result(
    context: AggregationContext,
    *,
    evaluation: EvaluationResult,
    experiment: Experiment | None,
) -> None:
    result = evaluation.result

    if isinstance(result, (SyntaxResult, MatrixResult, LLMBinaryResult)):
        return

    score = getattr(result, "score", None)

    if score is None and isinstance(result, dict):
        score = result.get("score")

    if score is None:
        return

    if experiment is None:
        LOGGER.warning(
            "Skipping score-like evaluation because matching experiment was not found: "
            "evaluator=%s group=%s run=%s",
            evaluation.evaluator_name,
            evaluation.experiment_group_id,
            evaluation.experiment_run_id,
        )
        return

    row = ensure_row(
        context.rows,
        experiment=experiment,
        experiment_root=context.experiment_root,
    )

    column = metric_prefix(evaluation.evaluator_name)
    row[column] = normalize_scalar(score)

    context.dynamic_columns.add(column)
    context.stats.score_like_written += 1


def dispatch_evaluation(
    context: AggregationContext,
    evaluation: EvaluationResult,
) -> None:
    experiment = resolve_direct_experiment(
        evaluation,
        context.experiments_by_key,
    )

    LOGGER.debug(
        "Processing evaluation: evaluator=%s group=%s run=%s result_type=%s "
        "experiment_found=%s",
        evaluation.evaluator_name,
        evaluation.experiment_group_id,
        evaluation.experiment_run_id,
        type(evaluation.result).__name__,
        experiment is not None,
    )

    if isinstance(evaluation.result, SyntaxResult):
        add_syntax_result(context, evaluation=evaluation, experiment=experiment)
        return

    if isinstance(evaluation.result, MatrixResult):
        add_matrix_result(context, evaluation=evaluation)
        return

    if isinstance(evaluation.result, LLMBinaryResult):
        add_llm_binary_result(context, evaluation=evaluation, experiment=experiment)
        return

    add_score_like_result(context, evaluation=evaluation, experiment=experiment)


def build_context(
    *,
    experiments: list[Experiment],
    experiment_root: Path,
) -> AggregationContext:
    rows: dict[ExperimentKey, dict[str, Any]] = {}

    for experiment in experiments:
        ensure_row(
            rows,
            experiment=experiment,
            experiment_root=experiment_root,
        )

    return AggregationContext(
        experiment_root=experiment_root,
        rows=rows,
        experiments_by_key=build_experiments_by_key(experiments),
        experiments_by_group_eval_and_dataset_item=(
            build_experiments_by_evaluation_group_and_dataset_item(experiments)
        ),
        dynamic_columns=set(),
        stats=AggregationStats(experiments_loaded=len(experiments)),
    )


def aggregate_evaluations(
    *,
    experiment_root: Path,
    evaluation_root: Path,
) -> tuple[list[dict[str, Any]], list[str], AggregationStats]:
    experiments = load_all_experiments(experiment_root)
    evaluations = load_all_evaluations(evaluation_root)

    context = build_context(
        experiments=experiments,
        experiment_root=experiment_root,
    )
    context.stats.evaluations_loaded = len(evaluations)

    LOGGER.info("Loaded %d experiments from %s", len(experiments), experiment_root)
    LOGGER.info("Loaded %d evaluations from %s", len(evaluations), evaluation_root)
    LOGGER.info("Seeded %d CSV rows from experiments", len(context.rows))
    LOGGER.info(
        "Built %d direct experiment lookup keys", len(context.experiments_by_key)
    )
    LOGGER.info(
        "Built %d group-evaluation lookup keys",
        len(context.experiments_by_group_eval_and_dataset_item),
    )

    for evaluation in evaluations:
        dispatch_evaluation(context, evaluation)

    columns = BASE_COLUMNS + sorted(context.dynamic_columns)

    ordered_rows = sorted(
        context.rows.values(),
        key=lambda row: (
            str(row.get("experiment_id", "")),
            str(row.get("reference_name", "")),
        ),
    )

    log_stats(context.stats, columns, ordered_rows)

    return ordered_rows, columns, context.stats


def log_stats(
    stats: AggregationStats,
    columns: list[str],
    rows: list[dict[str, Any]],
) -> None:
    LOGGER.info(
        "Aggregation summary: experiments=%d evaluations=%d columns=%d rows=%d",
        stats.experiments_loaded,
        stats.evaluations_loaded,
        len(columns),
        len(rows),
    )

    LOGGER.info(
        "Syntax: seen=%d written=%d skipped_no_experiment=%d",
        stats.syntax_seen,
        stats.syntax_written,
        stats.syntax_skipped_no_experiment,
    )

    LOGGER.info(
        "Matrix: seen=%d values_written=%d skipped_no_experiment=%d",
        stats.matrix_seen,
        stats.matrix_values_written,
        stats.matrix_skipped_no_experiment,
    )

    LOGGER.info(
        "LLM: seen=%d written=%d skipped_no_experiment=%d skipped_unclassified=%d",
        stats.llm_seen,
        stats.llm_written,
        stats.llm_skipped_no_experiment,
        stats.llm_skipped_unclassified,
    )

    LOGGER.info("Score-like written=%d", stats.score_like_written)

    for column in (
        LLM_SELF_COLUMN,
        LLM_BIGGEST_IN_FAMILY_COLUMN,
        LLM_GEMINI_COLUMN,
        LLM_CHATGPT_COLUMN,
    ):
        populated = sum(1 for row in rows if row.get(column))
        LOGGER.info("Rows with %s populated: %d/%d", column, populated, len(rows))

    LOGGER.debug("CSV columns: %s", columns)


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    LOGGER.info("Writing CSV to %s", path)

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()

        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def configure_logging(log_path: Path, verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_path, mode="w", encoding="utf-8"),
        ],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Aggregate evaluation results into CSV."
    )
    parser.add_argument(
        "--experiments",
        type=Path,
        default=DEFAULT_EXPERIMENT_ROOT,
        help="Experiment root directory.",
    )
    parser.add_argument(
        "--evaluations",
        type=Path,
        default=DEFAULT_EVALUATION_ROOT,
        help="Evaluation root directory.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output CSV path.",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=DEFAULT_LOG,
        help="Debug log path.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    configure_logging(args.log, args.verbose)

    rows, columns, stats = aggregate_evaluations(
        experiment_root=args.experiments,
        evaluation_root=args.evaluations,
    )

    write_csv(args.output, rows, columns)

    print(
        f"Wrote {len(rows)} rows and {len(columns)} columns to {args.output}. "
        f"LLM evaluations written: {stats.llm_written}/{stats.llm_seen}. "
        f"Debug log: {args.log}"
    )


if __name__ == "__main__":
    main()
