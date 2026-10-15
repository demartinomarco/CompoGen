from __future__ import annotations

"""Tool for aggregating evaluation results and experiments into a CSV file.

This module provides functionality to load evaluation results and experiment data,
align them based on group and run identifiers, and export the aggregated metrics
into a structured CSV format for analysis.
"""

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
    """Tracks statistics regarding the aggregation process.

    Attributes:
        experiments_loaded: Number of experiments found in the root.
        evaluations_loaded: Number of evaluation results found in the root.
        syntax_seen: Total syntax evaluations processed.
        syntax_written: Syntax evaluations successfully written to rows.
        syntax_skipped_no_experiment: Syntax evaluations skipped due to missing experiment.
        matrix_seen: Total matrix evaluations processed.
        matrix_values_written: Number of matrix values written to rows.
        matrix_skipped_no_experiment: Matrix rows skipped due to missing experiment.
        llm_seen: Total LLM evaluations processed.
        llm_written: LLM evaluations successfully written to rows.
        llm_skipped_no_experiment: LLM evaluations skipped due to missing experiment.
        llm_skipped_unclassified: LLM evaluations skipped because the evaluator bucket was unknown.
        score_like_written: Number of scalar score-like evaluations written to rows.
    """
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
    """Context maintaining state during the aggregation of evaluations.

    Attributes:
        experiment_root: Root directory where experiments are stored.
        rows: Mapping from experiment key to its corresponding CSV row data.
        experiments_by_key: Lookup map for experiments by their (group_id, run_id).
        experiments_by_group_eval_and_dataset_item: Lookup map for experiments based on
            evaluation group and dataset item.
        dynamic_columns: Set of columns discovered during the aggregation process.
        stats: Aggregation statistics.
    """
    experiment_root: Path
    rows: dict[ExperimentKey, dict[str, Any]]
    experiments_by_key: dict[ExperimentKey, Experiment]
    experiments_by_group_eval_and_dataset_item: dict[tuple[str, str], Experiment]
    dynamic_columns: set[str]
    stats: AggregationStats


def experiment_key(group_id: str, run_id: str) -> ExperimentKey:
    """Creates a unique key for an experiment.

    Args:
        group_id: The group identifier.
        run_id: The run identifier.

    Returns:
        A tuple acting as a unique key for the experiment.
    """
    return group_id, run_id


def make_experiment_id(group_id: str, run_id: str) -> str:
    """Constructs a string identifier for an experiment.

    Args:
        group_id: The group identifier.
        run_id: The run identifier.

    Returns:
        The formatted experiment ID string.
    """
    return f"{group_id}__{run_id}"


def experiment_path(root_dir: Path, experiment: Experiment) -> Path:
    """Resolves the filesystem path to an experiment's output directory.

    Args:
        root_dir: The root directory of experiments.
        experiment: The experiment object.

    Returns:
        The Path to the experiment's specific run directory.
    """
    return (
        root_dir
        / "groups"
        / experiment.group_id
        / "runs"
        / experiment.run_id
        / timestamp_slug(experiment.date)
    )


def normalize_scalar(value: Any) -> Any:
    """Normalizes scalar values for CSV representation.

    Args:
        value: The value to normalize.

    Returns:
        The normalized value: empty string for None or NaN, integer for booleans,
        otherwise the original value.
    """
    if value is None:
        return ""

    if isinstance(value, bool):
        return int(value)

    if isinstance(value, float):
        return "" if math.isnan(value) else value

    return value


def metric_prefix(evaluator_name: str) -> str:
    """Gets the column prefix for a given evaluator.

    Args:
        evaluator_name: The name of the evaluator.

    Returns:
        The mapped prefix from EVALUATOR_COLUMN_PREFIXES or the original name.
    """
    return EVALUATOR_COLUMN_PREFIXES.get(evaluator_name, evaluator_name)


def ensure_row(
    rows: dict[ExperimentKey, dict[str, Any]],
    *,
    experiment: Experiment,
    experiment_root: Path,
) -> dict[str, Any]:
    """Ensures a row exists in the aggregation map for the given experiment.

    Args:
        rows: The current map of aggregated rows.
        experiment: The experiment to ensure a row for.
        experiment_root: The root directory used to resolve paths.

    Returns:
        The existing or newly created row dictionary.
    """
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
    """Builds a lookup map of experiments indexed by their keys.

    Args:
        experiments: A list of experiments.

    Returns:
        A dictionary mapping ExperimentKey to Experiment.
    """
    return {
        experiment_key(experiment.group_id, experiment.run_id): experiment
        for experiment in experiments
    }


def build_experiments_by_evaluation_group_and_dataset_item(
    experiments: list[Experiment],
) -> dict[tuple[str, str], Experiment]:
    """Builds a lookup map for experiments based on evaluation group and dataset item.

    Args:
        experiments: A list of experiments.

    Returns:
        A dictionary mapping (evaluation_group_id, dataset_item) to Experiment.
    """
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
    """Removes LLM-specific suffixes from a run ID to find the base experiment.

    Args:
        run_id: The run ID to strip.

    Returns:
        The run ID without LLM intrinsic or extrinsic markers.
    """
    for marker in ("__llm-intrinsic", "__llm-extrinsic"):
        if marker in run_id:
            return run_id.split(marker, 1)[0]

    return run_id


def resolve_direct_experiment(
    evaluation: EvaluationResult,
    experiments_by_key: dict[ExperimentKey, Experiment],
) -> Experiment | None:
    """Resolves the experiment associated with an evaluation result.

    Attempts a direct lookup first, then falls back to a base run ID lookup
    if the result is from an LLM binary evaluation.

    Args:
        evaluation: The evaluation result to resolve.
        experiments_by_key: The lookup map of available experiments.

    Returns:
        The matching Experiment or None if not found.
    """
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
    """Classifies an LLM evaluator into a specific CSV column.

    Args:
        evaluation: The evaluation result.
        experiment: The associated experiment.

    Returns:
        The column name (e.g., LLM_SELF_COLUMN) or None if unclassifiable.
    """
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
    """Formats an LLM binary result into a label for the CSV.

    Args:
        result: The LLM binary result.

    Returns:
        A string label combining the evaluation type and the decision.
    """
    if result.eval_type == "intrinsic":
        label = "intrinsic"
    elif result.reference_id:
        label = f"extrinsic:{result.reference_id}"
    else:
        label = "extrinsic"

    return f"{label}={normalize_scalar(result.decision)}"


def append_cell_value(row: dict[str, Any], column: str, value: str) -> None:
    """Appends a value to a CSV cell, separating multiple values by semicolons.

    Args:
        row: The row dictionary.
        column: The column name.
        value: The value to append.
    """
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
    """Processes and adds a syntax evaluation result to the aggregation.

    Args:
        context: The aggregation context.
        evaluation: The evaluation result.
        experiment: The associated experiment, if resolved.
    """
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
    """Extracts values for a specific row from a results matrix.

    Args:
        matrix: The results matrix.
        row_index: The index of the row to extract.

    Returns:
        A list of values for the specified row.
    """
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
    """Processes and adds a matrix evaluation result to the aggregation.

    Args:
        context: The aggregation context.
        evaluation: The evaluation result.
    """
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
    """Processes and adds an LLM binary evaluation result to the aggregation.

    Args:
        context: The aggregation context.
        evaluation: The evaluation result.
        experiment: The associated experiment, if resolved.
    """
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
    """Processes and adds a scalar score-like evaluation result to the aggregation.

    Args:
        context: The aggregation context.
        evaluation: The evaluation result.
        experiment: The associated experiment, if resolved.
    """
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
    """Dispatches an evaluation result to the appropriate handler based on its type.

    Args:
        context: The aggregation context.
        evaluation: The evaluation result to process.
    """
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
    """Initializes the aggregation context with loaded experiments.

    Args:
        experiments: A list of loaded experiments.
        experiment_root: The root directory of experiments.

    Returns:
        An initialized AggregationContext.
    """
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
    """Aggregates evaluations and experiments into a final set of rows and columns.

    Args:
        experiment_root: The root directory of experiments.
        evaluation_root: The root directory of evaluations.

    Returns:
        A tuple containing the list of ordered rows, the list of columns, and the stats.
    """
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
    """Logs a summary of the aggregation process.

    Args:
        stats: The aggregation statistics.
        columns: The final list of columns.
        rows: The final list of aggregated rows.
    """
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
    """Writes the aggregated results to a CSV file.

    Args:
        path: The output CSV path.
        rows: The list of row dictionaries.
        columns: The list of columns to include in the CSV.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    LOGGER.info("Writing CSV to %s", path)

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()

        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def configure_logging(log_path: Path, verbose: bool) -> None:
    """Configures the logging system.

    Args:
        log_path: Path to the log file.
        verbose: Whether to enable debug logging.
    """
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
    """Parses command-line arguments.

    Returns:
        The parsed arguments as a Namespace.
    """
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
    """Main entry point for the evaluation extraction tool.

    Parses arguments, configures logging, aggregates evaluations, and writes the CSV.
    """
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
