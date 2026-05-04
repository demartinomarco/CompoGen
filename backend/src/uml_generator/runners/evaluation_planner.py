from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.evalutation.units import EvaluationUnit
from uml_generator.storage.evaluation_store import generate_eval_id
from uml_generator.storage.json_io import (
    json_default,
    stable_json,
)


@dataclass
class EvaluationPlanEvent:
    event: str
    time: str
    eval_id: str
    group_id: str
    run_id: str
    evaluator: str
    eval_config: EvaluationConfig
    message: str | None = None
    result_path: str | None = None


_EVALUATION_PLAN_EVENT_ADAPTER = TypeAdapter(EvaluationPlanEvent)
_PLAN_CACHE: list["EvaluationPlanEvent"] = []
_COMPLETED_EVALUATION_CACHE: set[tuple[str, str]] | None = None


def _plan_path(root_dir: Path) -> Path:
    return root_dir / "plan.jsonl"


def _load_plan_events(root_dir: Path) -> list[EvaluationPlanEvent]:
    if _PLAN_CACHE:
        return _PLAN_CACHE

    plan_path = _plan_path(root_dir)
    if not plan_path.exists():
        return _PLAN_CACHE

    with plan_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
                _PLAN_CACHE.append(
                    _EVALUATION_PLAN_EVENT_ADAPTER.validate_python(payload)
                )
            except Exception:
                continue

    return _PLAN_CACHE


def append_evaluation_plan_event(
    root_dir: Path,
    *,
    event: str,
    evaluator_name: str,
    eval_config: EvaluationConfig,
    eval_unit: EvaluationUnit,
    message: str | None = None,
    result_path: str | None = None,
) -> None:
    plan_path = _plan_path(root_dir)
    plan_path.parent.mkdir(parents=True, exist_ok=True)

    plan_event = EvaluationPlanEvent(
        event=event,
        time=datetime.now().isoformat(),
        eval_id=generate_eval_id(evaluator_name, eval_unit),
        group_id=eval_unit.group_id(),
        run_id=eval_unit.run_id(),
        evaluator=evaluator_name,
        eval_config=eval_config,
        message=message,
        result_path=result_path,
    )

    _PLAN_CACHE.append(plan_event)

    global _COMPLETED_EVALUATION_CACHE
    if event == "completed" and _COMPLETED_EVALUATION_CACHE is not None:
        _COMPLETED_EVALUATION_CACHE.add(
            (plan_event.eval_id, stable_json(plan_event.eval_config))
        )

    with plan_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(plan_event, ensure_ascii=False, default=json_default))
        f.write("\n")


def _completed_evaluation_keys(root_dir: Path) -> set[tuple[str, str]]:
    global _COMPLETED_EVALUATION_CACHE

    if _COMPLETED_EVALUATION_CACHE is not None:
        return _COMPLETED_EVALUATION_CACHE

    _COMPLETED_EVALUATION_CACHE = {
        (plan_event.eval_id, stable_json(plan_event.eval_config))
        for plan_event in _load_plan_events(root_dir)
        if plan_event.event == "completed"
    }

    return _COMPLETED_EVALUATION_CACHE


def evaluation_exists(
    root_dir: Path,
    *,
    evaluator_name: str,
    eval_unit: EvaluationUnit,
    eval_config: EvaluationConfig,
) -> bool:
    expected_eval_id = generate_eval_id(evaluator_name, eval_unit)
    expected_config = stable_json(eval_config)

    return (expected_eval_id, expected_config) in _completed_evaluation_keys(root_dir)
