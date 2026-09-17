from __future__ import annotations

"""Storage utilities for persisting and retrieving evaluation results.

This module provides functions to handle the serialization and deserialization of
evaluation payloads, including support for various result types (Syntax, Matrix,
Mask, etc.), and manages the directory structure for storing these results on disk.
"""

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from uml_generator.domains.evaluation_models import EvaluationConfig, EvaluationResult
from uml_generator.domains.evaluation_payloads import (
    EvaluationPayload,
    LLMBinaryResult,
    MaskResult,
    MatrixResult,
    PairMaskResult,
    SyntaxResult,
)
from uml_generator.domains.models import ModelConfig
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.storage.json_io import (
    dump_json,
    load_json,
    timestamp_slug,
)

_MODEL_CONFIG_ADAPTER = TypeAdapter(ModelConfig)


def _parse_datetime(value: Any) -> datetime:
    """Parses a value into a datetime object.

    Args:
        value: The value to parse. Can be a datetime object or an ISO format string.

    Returns:
        The parsed datetime object.

    Raises:
        TypeError: If the value is neither a datetime nor a string.
    """
    if isinstance(value, datetime):
        return value

    if isinstance(value, str):
        return datetime.fromisoformat(value)

    raise TypeError(
        f"Expected datetime or ISO datetime string, got {type(value).__name__}"
    )


def _restore_model_config(value: Any) -> ModelConfig | None:
    """Restores a ModelConfig from a raw value.

    Args:
        value: The raw value (e.g., a dict) to be restored into a ModelConfig.

    Returns:
        The restored ModelConfig, or None if the input value was None.
    """
    if value is None or isinstance(value, ModelConfig):
        return value

    return _MODEL_CONFIG_ADAPTER.validate_python(value)


def _restore_evaluation_config(payload: Any) -> EvaluationConfig:
    """Restores an EvaluationConfig from a raw payload.

    Args:
        payload: The raw payload to be restored.

    Returns:
        The restored EvaluationConfig. Defaults to a new EvaluationConfig if payload is None.

    Raises:
        TypeError: If the payload is provided but is not a dictionary.
    """
    if isinstance(payload, EvaluationConfig):
        return payload

    if payload is None:
        return EvaluationConfig()

    if not isinstance(payload, dict):
        raise TypeError(f"Unsupported eval_config type: {type(payload).__name__}")

    return EvaluationConfig(
        model_config=_restore_model_config(payload.get("model_config")),
        embedding_model=payload.get("embedding_model"),
    )


def _restore_float_matrix(value: Any) -> list[list[float | None]]:
    """Restores a float matrix from a raw value.

    Args:
        value: The raw value to be restored. Expected to be a list of lists.

    Returns:
        A restored matrix as a list of lists of floats or None.

    Raises:
        TypeError: If the value is not a list.
    """
    if value is None:
        return []

    if not isinstance(value, list):
        raise TypeError(f"Expected matrix list, got {type(value).__name__}")

    restored: list[list[float | None]] = []

    for row in value:
        if not isinstance(row, list):
            restored.append([None if row is None else float(row)])
            continue

        restored.append([None if cell is None else float(cell) for cell in row])

    return restored


def _restore_evaluation_payload(payload: Any) -> EvaluationPayload:
    """Restores an EvaluationPayload from a raw dictionary payload.

    Infers the specific payload type (e.g., SyntaxResult, MatrixResult) based on the keys
    present in the payload dictionary.

    Args:
        payload: The raw payload to restore.

    Returns:
        The restored EvaluationPayload instance.

    Raises:
        TypeError: If the payload is not a dictionary and not already an EvaluationPayload.
        ValueError: If the payload keys do not match any known EvaluationPayload type.
    """
    if isinstance(
        payload, (SyntaxResult, MatrixResult, MaskResult, PairMaskResult, LLMBinaryResult)
    ):
        return payload

    if not isinstance(payload, dict):
        raise TypeError(
            f"Unsupported evaluation payload type: {type(payload).__name__}"
        )

    if "is_valid" in payload and "errors" in payload:
        errors = payload.get("errors") or []
        if not isinstance(errors, list):
            errors = [errors]

        return SyntaxResult(
            is_valid=bool(payload["is_valid"]),
            errors=[str(error) for error in errors],
        )

    if "item_names" in payload and "masks_by_pair" in payload:
        raw_pairs = payload.get("masks_by_pair") or {}
        return PairMaskResult(
            item_names=[str(item) for item in payload.get("item_names", [])],
            masks_by_pair={
                str(k): None if v is None else _restore_float_matrix(v)
                for k, v in raw_pairs.items()
            },
        )

    if "item_names" in payload and "matrix" in payload:
        raw_ref = payload.get("ref_names")
        return MatrixResult(
            item_names=[str(item) for item in payload.get("item_names", [])],
            matrix=_restore_float_matrix(payload.get("matrix")),
            ref_names=[str(r) for r in raw_ref] if raw_ref else None,
        )

    if "masks_by_dataset_item" in payload:
        raw_masks = payload.get("masks_by_dataset_item") or {}
        if not isinstance(raw_masks, dict):
            raise TypeError(
                "Expected masks_by_dataset_item to be a dict, "
                f"got {type(raw_masks).__name__}"
            )

        return MaskResult(
            masks_by_dataset_item={
                str(item_name): _restore_float_matrix(mask)
                for item_name, mask in raw_masks.items()
            },
        )

    if {"eval_type", "reference_id", "decision", "raw_response", "prompt"} <= set(
        payload.keys()
    ):
        decision = payload.get("decision")

        return LLMBinaryResult(
            eval_type=str(payload.get("eval_type")),
            reference_id=(
                None
                if payload.get("reference_id") is None
                else str(payload.get("reference_id"))
            ),
            decision=None if decision is None else bool(decision),
            raw_response=str(payload.get("raw_response", "")),
            prompt=str(payload.get("prompt", "")),
        )

    raise ValueError(
        f"Could not infer evaluation payload type from keys: {sorted(payload.keys())}"
    )


def evaluation_result_from_dict(data: dict[str, Any]) -> EvaluationResult:
    """Creates an EvaluationResult from a dictionary.

    Args:
        data: A dictionary containing the fields of an EvaluationResult.

    Returns:
        An EvaluationResult instance.
    """
    return EvaluationResult(
        evaluator_name=str(data["evaluator_name"]),
        evaluated_at=_parse_datetime(data["evaluated_at"]),
        experiment_group_id=str(data["experiment_group_id"]),
        experiment_run_id=str(data["experiment_run_id"]),
        eval_id=str(data["eval_id"]),
        eval_config=_restore_evaluation_config(data.get("eval_config")),
        result=_restore_evaluation_payload(data.get("result")),
    )


def create_evaluations_root(root_dir: Path) -> Path:
    """Ensures the evaluations root directory exists.

    Args:
        root_dir: The path to the root directory.

    Returns:
        The root directory path.
    """
    root_dir.mkdir(parents=True, exist_ok=True)
    return root_dir


def create_evaluation_group(
    root_dir: Path,
    evaluator_name: str,
    group_id: str,
) -> Path:
    """Creates the directory structure for an evaluation group.

    Args:
        root_dir: The root directory for evaluations.
        evaluator_name: The name of the evaluator.
        group_id: The identifier for the experiment group.

    Returns:
        The path to the created group directory.
    """
    group_dir = root_dir / evaluator_name / "groups" / group_id
    group_dir.mkdir(parents=True, exist_ok=True)
    (group_dir / "runs").mkdir(exist_ok=True)
    return group_dir


def _evaluation_attempt_dir(root_dir: Path, *, eval_result: EvaluationResult) -> Path:
    """Determines the directory for a specific evaluation attempt.

    Args:
        root_dir: The root directory for evaluations.
        eval_result: The evaluation result used to derive the path.

    Returns:
        The path to the evaluation attempt directory.
    """
    return (
        root_dir
        / eval_result.evaluator_name
        / "groups"
        / eval_result.experiment_group_id
        / "runs"
        / eval_result.experiment_run_id
        / timestamp_slug(eval_result.evaluated_at)
    )


def _write_llm_prompt_if_present(
    evaluation_dir: Path,
    evaluation_result: EvaluationResult,
) -> EvaluationResult:
    """Writes the LLM prompt to a separate file if present in the result.

    If the result is an LLMBinaryResult and contains a prompt, the prompt is
    written to 'prompt.txt' in the evaluation directory, and the result's
    prompt field is updated to reference this file.

    Args:
        evaluation_dir: The directory where the prompt file should be saved.
        evaluation_result: The evaluation result containing the prompt.

    Returns:
        The updated EvaluationResult.
    """
    result = evaluation_result.result

    if not isinstance(result, LLMBinaryResult):
        return evaluation_result

    prompt = result.prompt
    if not prompt:
        return evaluation_result

    (evaluation_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    return replace(
        evaluation_result,
        result=replace(
            result,
            prompt="prompt.txt",
        ),
    )


def write_evaluation_result(
    root_dir: Path,
    evaluation_result: EvaluationResult,
) -> Path:
    """Persists an evaluation result to disk.

    Creates the necessary directory structure, handles LLM prompt extraction,
    and writes the evaluation and status JSON files.

    Args:
        root_dir: The root directory for evaluations.
        evaluation_result: The evaluation result to persist.

    Returns:
        The path to the directory containing the persisted result.
    """
    _ = create_evaluation_group(
        root_dir,
        evaluation_result.evaluator_name,
        evaluation_result.experiment_group_id,
    )

    evaluation_dir = _evaluation_attempt_dir(root_dir, eval_result=evaluation_result)
    evaluation_dir.mkdir(parents=True, exist_ok=True)

    evaluation_result = _write_llm_prompt_if_present(evaluation_dir, evaluation_result)

    dump_json(
        evaluation_dir / "evaluation.json",
        evaluation_result,
    )

    dump_json(
        evaluation_dir / "status.json",
        {
            "state": "complete",
            "completed_at": evaluation_result.evaluated_at,
        },
    )

    return evaluation_dir


def _load_complete_evaluation(attempt_dir: Path) -> EvaluationResult | None:
    """Loads an evaluation result from a specific attempt directory.

    Checks for the existence and completeness of the evaluation and status files
    before attempting to load the result.

    Args:
        attempt_dir: The directory containing the evaluation files.

    Returns:
        The restored EvaluationResult, or None if the evaluation is incomplete
        or failed to load.
    """
    status_path = attempt_dir / "status.json"
    evaluation_path = attempt_dir / "evaluation.json"

    if not status_path.exists() or not evaluation_path.exists():
        return None

    try:
        status = load_json(status_path)
    except Exception as exc:
        print(f"Failed to load evaluation status: {status_path}")
        print(f"Error: {exc}")
        return None

    if status.get("state") != "complete":
        return None

    try:
        payload = load_json(evaluation_path)
        return evaluation_result_from_dict(payload)
    except Exception as exc:
        print(f"Failed to load evaluation: {evaluation_path}")
        print(f"Error: {type(exc).__name__}: {exc}")
        return None


def load_all_evaluations(root_dir: Path) -> list[EvaluationResult]:
    """Loads all completed evaluations from the root directory.

    If multiple attempts exist for the same (group, run, evaluator) combination,
    only the latest one (by evaluated_at) is kept.

    Args:
        root_dir: The root directory for evaluations.

    Returns:
        A list of the latest EvaluationResult for each unique combination.
    """
    if not root_dir.exists():
        return []

    latest_results: dict[tuple[str, str, str], EvaluationResult] = {}

    for evaluation_path in root_dir.glob("**/evaluation.json"):
        if ".ipynb_checkpoints" in evaluation_path.parts:
            continue

        stored = _load_complete_evaluation(evaluation_path.parent)
        if stored is None:
            continue

        key = (
            stored.experiment_group_id,
            stored.experiment_run_id,
            stored.evaluator_name,
        )

        existing = latest_results.get(key)
        if existing is None or stored.evaluated_at > existing.evaluated_at:
            latest_results[key] = stored

    return list(latest_results.values())


def load_evaluation_results(
    root_dir: Path,
    evaluator_name: str,
    unit: EvaluationUnit,
) -> EvaluationResult | None:
    """Loads the latest evaluation result for a specific evaluation unit.

    Args:
        root_dir: The root directory for evaluations.
        evaluator_name: The name of the evaluator.
        unit: The evaluation unit (group and run).

    Returns:
        The latest EvaluationResult, or None if no completed evaluations are found.
    """
    group_dir = (
        root_dir / evaluator_name / "groups" / unit.group_id() / "runs" / unit.run_id()
    )

    if not group_dir.exists():
        return None

    candidates: list[EvaluationResult] = []

    for evaluation_path in group_dir.glob("**/evaluation.json"):
        if ".ipynb_checkpoints" in evaluation_path.parts:
            continue

        result = _load_complete_evaluation(evaluation_path.parent)
        if result is not None:
            candidates.append(result)

    if not candidates:
        return None

    return max(candidates, key=lambda result: result.evaluated_at)


def generate_eval_id(evaluator_name: str, eval_unit: EvaluationUnit) -> str:
    """Generates a unique identifier for an evaluation.

    Args:
        evaluator_name: The name of the evaluator.
        eval_unit: The evaluation unit.

    Returns:
        A string identifier in the format 'evaluator__groupid__runid'.
    """
    return f"{evaluator_name}__{eval_unit.group_id()}__{eval_unit.run_id()}"
