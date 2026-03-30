from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator


# -----------------------------------------------------------------------------
# Shared utilities
# -----------------------------------------------------------------------------

EXPERIMENT_PATH_HASH_RE = re.compile(
    r"""
    /?
    (?P<experiment_id>[0-9a-f]{40})
    __
    [^/]+
    $
    """,
    re.VERBOSE,
)

TRUE_FALSE_RE = re.compile(r"\b(true|false)\b", re.IGNORECASE)


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def ensure_parent_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def extract_experiment_id(experiment_path: str) -> str:
    match = EXPERIMENT_PATH_HASH_RE.search(experiment_path.strip())
    if not match:
        raise ValueError(f"Could not extract experiment_id from experiment_path={experiment_path!r}")
    return match.group("experiment_id")


def safe_get(seq: list[Any], index: int) -> Any | None:
    return seq[index] if 0 <= index < len(seq) else None


def parse_flexible_bool(value: Any) -> bool | None:
    """
    Parse booleans flexibly from values like:
    - True / False
    - "True"
    - " true "
    - "Result: true"
    - "FALSE"
    Returns None if no boolean can be extracted.
    """
    if isinstance(value, bool):
        return value

    if value is None:
        return None

    text = str(value).strip()
    match = TRUE_FALSE_RE.search(text)
    if not match:
        return None

    return match.group(1).lower() == "true"


def iter_evaluation_result_files(root: Path) -> Iterator[Path]:
    for path in sorted(root.rglob("evaluation_results.json")):
        if path.is_file():
            yield path


def get_top_level_source_name(root: Path, file_path: Path) -> str:
    """
    Example:
      root = /.../batch
      file = /.../batch/self_sem_eval_extrinsic/remote:openai/.../evaluation_results.json
      -> self_sem_eval_extrinsic
    """
    rel = file_path.relative_to(root)
    if not rel.parts:
        raise ValueError(f"Could not derive source name for {file_path}")
    return rel.parts[0]


# -----------------------------------------------------------------------------
# Row model
# -----------------------------------------------------------------------------

@dataclass
class ExtractionRow:
    experiment_id: str
    reference_name: str
    values: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.experiment_id, self.reference_name)


# -----------------------------------------------------------------------------
# Extraction
# -----------------------------------------------------------------------------

class EvaluationResultsExtractor:
    @property
    def base_columns(self) -> list[str]:
        return [
            "experiment_id",
            "experiment_date",
            "experiment_path",
            "reference_name",
            "syntax_correct",
            "syntax_error",
            "graph_greedy_matched_fraction_diagonal",
            "self_semantic_score_extrinsic",
            "self_semantic_score_intrinsic",
            "gemini_semantic_score_extrinsic",
            "gemini_semantic_score_intrinsic",
        ]

    def extract_rows_from_path(self, source_path: Path) -> list[ExtractionRow]:
        rows: list[ExtractionRow]

        if source_path.is_file():
            rows = list(self._extract_rows_from_file(source_path, source_name=source_path.parent.name))
        elif source_path.is_dir():
            rows = self._extract_rows_from_root_dir(source_path)
        else:
            raise ValueError(f"Unsupported input path: {source_path}")

        self._copy_gemini_scores_to_self_scores(rows)
        return rows

    def _extract_rows_from_root_dir(self, root: Path) -> list[ExtractionRow]:
        merged: dict[tuple[str, str], ExtractionRow] = {}

        for json_file in iter_evaluation_result_files(root):
            source_name = get_top_level_source_name(root, json_file)

            for row in self._extract_rows_from_file(json_file, source_name=source_name):
                key = row.key
                if key not in merged:
                    merged[key] = row
                else:
                    self._merge_row_values(merged[key], row)

        rows = sorted(
            merged.values(),
            key=lambda row: (row.values.get("experiment_id", ""), row.values.get("reference_name", "")),
        )
        return rows

    def _extract_rows_from_file(self, source_path: Path, *, source_name: str) -> Iterable[ExtractionRow]:
        payload = read_json(source_path)

        results = payload.get("results", [])
        if not isinstance(results, list):
            raise ValueError(f"Expected 'results' to be a list in {source_path}")

        for group in results:
            yield from self._extract_group_rows(group, source_name=source_name)

    def _extract_group_rows(self, group: dict[str, Any], *, source_name: str) -> Iterator[ExtractionRow]:
        experiment_date = group.get("experiment_date")
        experiment_path = group.get("experiment_path", "")
        experiment_id = extract_experiment_id(experiment_path)

        experiments = group.get("experiments", [])
        diagonal = group.get("graph_greedy_matched_fraction_diagonal", [])
        embedding_order = group.get("embedding_order", [])
        embedding_matrix = group.get("embedding_matrix", [])
        text_code_embedding_similarity = group.get("text_code_embedding_similarity", [])

        if not isinstance(experiments, list):
            raise ValueError("Expected 'experiments' to be a list")

        if diagonal is None:
            diagonal = []
        if not isinstance(diagonal, list):
            raise ValueError("Expected 'graph_greedy_matched_fraction_diagonal' to be a list or null")

        if embedding_order is None:
            embedding_order = []
        if embedding_matrix is None:
            embedding_matrix = []

        if not isinstance(embedding_order, list):
            raise ValueError("Expected 'embedding_order' to be a list or null")
        if not isinstance(embedding_matrix, list):
            raise ValueError("Expected 'embedding_matrix' to be a list or null")

        if text_code_embedding_similarity is None:
            text_code_embedding_similarity = []
        if not isinstance(text_code_embedding_similarity, list):
            raise ValueError("Expected 'text_code_embedding_similarity' to be a list or null")

        for index, experiment in enumerate(experiments):
            reference_name = experiment.get("data_id")

            checks = experiment.get("checks", {}) or {}
            metrics = experiment.get("metrics", {}) or {}

            if not isinstance(checks, dict):
                raise ValueError("Expected 'checks' to be a dict")
            if not isinstance(metrics, dict):
                raise ValueError("Expected 'metrics' to be a dict")

            row_values: dict[str, Any] = {
                "experiment_id": experiment_id,
                "experiment_date": experiment_date,
                "experiment_path": experiment_path,
                "reference_name": reference_name,
            }

            if "syntax_correct" in checks:
                row_values["syntax_correct"] = checks.get("syntax_correct")
            if "syntax_error" in checks:
                row_values["syntax_error"] = checks.get("syntax_error")

            diagonal_value = safe_get(diagonal, index)
            if diagonal_value is not None:
                row_values["graph_greedy_matched_fraction_diagonal"] = diagonal_value

            embedding_row = safe_get(embedding_matrix, index)
            if embedding_row is not None:
                if not isinstance(embedding_row, list):
                    raise ValueError("Expected each row of 'embedding_matrix' to be a list")

                for other_index, other_reference_name in enumerate(embedding_order):
                    column_name = self._embedding_column_name(str(other_reference_name))
                    row_values[column_name] = safe_get(embedding_row, other_index)

            text_code_embedding_row = safe_get(text_code_embedding_similarity, index)
            if text_code_embedding_row is not None:
                if not isinstance(text_code_embedding_row, list):
                    raise ValueError("Expected each row of 'text_code_embedding_similarity' to be a list")

                for other_index, other_reference_name in enumerate(embedding_order):
                    column_name = self._text_code_embedding_column_name(str(other_reference_name))
                    row_values[column_name] = safe_get(text_code_embedding_row, other_index)

            semantic_score_column = self._semantic_score_column_for_source(source_name)
            if semantic_score_column is not None:
                parsed_score = parse_flexible_bool(metrics.get("llm_semantic_score"))
                if parsed_score is not None:
                    row_values[semantic_score_column] = parsed_score

            yield ExtractionRow(
                experiment_id=experiment_id,
                reference_name=reference_name,
                values=row_values,
            )

    def _merge_row_values(self, target: ExtractionRow, incoming: ExtractionRow) -> None:
        for key, value in incoming.values.items():
            if key not in target.values or self._is_empty(target.values[key]):
                target.values[key] = value

    @staticmethod
    def _embedding_column_name(other_reference_name: str) -> str:
        return f"embedding_diagr_diagr_{other_reference_name}"

    @staticmethod
    def _text_code_embedding_column_name(other_reference_name: str) -> str:
        return f"embedding_inf_spec_diagr_{other_reference_name}"

    def build_columns(self, rows: list[ExtractionRow]) -> list[str]:
        dynamic_columns: set[str] = set()

        for row in rows:
            for key in row.values:
                if key not in self.base_columns:
                    dynamic_columns.add(key)

        embedding_diagr_columns = sorted(
            col for col in dynamic_columns if col.startswith("embedding_diagr_diagr_")
        )
        embedding_inf_spec_columns = sorted(
            col for col in dynamic_columns if col.startswith("embedding_inf_spec_diagr_")
        )
        other_dynamic_columns = sorted(
            col
            for col in dynamic_columns
            if not col.startswith("embedding_diagr_diagr_")
            and not col.startswith("embedding_inf_spec_diagr_")
        )

        return [
            *self.base_columns,
            *other_dynamic_columns,
            *embedding_diagr_columns,
            *embedding_inf_spec_columns,
        ]

    @staticmethod
    def _semantic_score_column_for_source(source_name: str) -> str | None:
        if source_name == "self_sem_eval_extrinsic":
            return "self_semantic_score_extrinsic"
        if source_name == "self_sem_eval_intrinsic":
            return "self_semantic_score_intrinsic"
        if source_name == "gemini_sem_eval_extrinsic":
            return "gemini_semantic_score_extrinsic"
        if source_name == "gemini_sem_eval_intrinsic":
            return "gemini_semantic_score_intrinsic"
        return None

    def _copy_gemini_scores_to_self_scores(self, rows: list[ExtractionRow]) -> None:
        for row in rows:
            model_host = self._infer_model_host(row.values.get("experiment_path"))
            if model_host != "gemini":
                continue

            if self._is_empty(row.values.get("self_semantic_score_extrinsic")):
                gemini_extrinsic = row.values.get("gemini_semantic_score_extrinsic")
                if not self._is_empty(gemini_extrinsic):
                    row.values["self_semantic_score_extrinsic"] = gemini_extrinsic

            if self._is_empty(row.values.get("self_semantic_score_intrinsic")):
                gemini_intrinsic = row.values.get("gemini_semantic_score_intrinsic")
                if not self._is_empty(gemini_intrinsic):
                    row.values["self_semantic_score_intrinsic"] = gemini_intrinsic

    @staticmethod
    def _infer_model_host(experiment_path: Any) -> str | None:
        if experiment_path is None:
            return None

        text = str(experiment_path)

        # Handles paths like:
        # .../remote:gemini/...
        # .../model_host=gemini/...
        # .../"LLM.model_host":"gemini"/...
        if "self_remote__gemini" in text:
            return "gemini"

        return None

    @staticmethod
    def _is_empty(value: Any) -> bool:
        return value is None or value == ""

# -----------------------------------------------------------------------------
# CSV writing
# -----------------------------------------------------------------------------

def write_rows_to_csv(rows: Iterable[ExtractionRow], csv_path: Path, columns: list[str]) -> None:
    ensure_parent_dir(csv_path)

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()

        for row in rows:
            writer.writerow({column: row.values.get(column) for column in columns})


# -----------------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Recursively extract and merge data from evaluation_results.json files."
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Input file or root directory",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Output CSV file",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    extractor = EvaluationResultsExtractor()
    rows = extractor.extract_rows_from_path(args.input)
    columns = extractor.build_columns(rows)
    write_rows_to_csv(rows, args.output, columns)

    print(f"CSV written to: {args.output}")
    print(f"Rows written: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())