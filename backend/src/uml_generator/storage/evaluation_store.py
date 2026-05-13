from __future__ import annotations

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
    if isinstance(value, datetime):
        return value

    if isinstance(value, str):
        return datetime.fromisoformat(value)

    raise TypeError(
        f"Expected datetime or ISO datetime string, got {type(value).__name__}"
    )


def _restore_model_config(value: Any) -> ModelConfig | None:
    if value is None or isinstance(value, ModelConfig):
        return value

    return _MODEL_CONFIG_ADAPTER.validate_python(value)


def _restore_evaluation_config(payload: Any) -> EvaluationConfig:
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
    root_dir.mkdir(parents=True, exist_ok=True)
    return root_dir


def create_evaluation_group(
    root_dir: Path,
    evaluator_name: str,
    group_id: str,
) -> Path:
    group_dir = root_dir / evaluator_name / "groups" / group_id
    group_dir.mkdir(parents=True, exist_ok=True)
    (group_dir / "runs").mkdir(exist_ok=True)
    return group_dir


def _evaluation_attempt_dir(root_dir: Path, *, eval_result: EvaluationResult) -> Path:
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
    return f"{evaluator_name}__{eval_unit.group_id()}__{eval_unit.run_id()}"
