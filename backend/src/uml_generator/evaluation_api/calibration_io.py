"""Reading calibration matrices / CSV rows and writing the shipped calibration sets.

Calibration sets are JSON files ``src/uml_generator/data/calibration_<id>.json`` (package data, loaded by
``domains.contracts.evaluation.load_calibration_sets``)::

    {"id": ..., "description": ..., "backend": "st-hf" | "llamacpp-gguf" | null, "version": "YYYY-MM-DD",
     "method": ..., "source": ..., "entries": [CalibrationEntry, ...]}
"""
from __future__ import annotations

import json
import math
import re
import tarfile
from pathlib import Path
from typing import Any, Iterable

from uml_generator.domains.contracts.evaluation import CalibrationEntry, MetricId, MetricMode
from uml_generator.evaluation_api.calibration_fit import CalibrationMatrix

KNOWN_DATASETS = ("se2_exams", "lissa")

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
"""Package data directory (``src/uml_generator/data``) where calibration sets are written."""

MIN_F1_SELECTED = 0.7


def metric_id(csv_metric: str, mode: str) -> MetricId:
    """Maps the (metric, mode) of the calibration CSVs to the API metric id."""
    table = {
        ("codebleu", "extrinsic"): MetricId.CODEBLEU,
        ("embedding", "intrinsic"): MetricId.EMBEDDING_SPEC,
        ("embedding", "extrinsic"): MetricId.EMBEDDING_REFERENCE,
        ("llm", "intrinsic"): MetricId.LLM_JUDGE_SPEC,
        ("llm", "extrinsic"): MetricId.LLM_JUDGE_REFERENCE,
        ("structural", "extrinsic"): MetricId.GRAPH_SIMILARITY,
    }
    return table[(csv_metric, mode)]


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    value = float(value)
    return None if math.isnan(value) else value


def entry_from_row(
    row: dict[str, Any],
    *,
    model: str | None,
    model_host: str | None = None,
    backend: str | None = None,
) -> CalibrationEntry:
    """Builds a registry entry from one row of a calibration CSV / `report_row` dict."""
    f1 = _num(row.get("1__f1-score"))
    dataset = row["dataset"]
    return CalibrationEntry(
        metric=metric_id(row["metric"], row["mode"]),
        mode=MetricMode(row["mode"]),
        model=model,
        model_host=model_host,
        backend=backend,
        dataset=dataset,
        threshold=_num(row.get("threshold")),
        tpr=float(row["tpr"]),
        fpr=float(row["fpr"]),
        precision=_num(row.get("1__precision")),
        f1=f1,
        accuracy=_num(row.get("accuracy")),
        support_positive=int(float(row["1__support"])) if _num(row.get("1__support")) is not None else None,
        support_negative=int(float(row["0__support"])) if _num(row.get("0__support")) is not None else None,
        selected=(f1 is not None and f1 >= MIN_F1_SELECTED) if dataset == "all" else None,
    )


def write_calibration_set(
    path: Path,
    *,
    id: str,
    description: str,
    backend: str | None,
    version: str,
    method: str,
    source: str,
    entries: Iterable[CalibrationEntry],
    comment: list[str] | None = None,
    provenance_note: str | None = None,
) -> Path:
    """Writes a calibration set file (stable formatting, entries in the given order)."""
    payload: dict[str, Any] = {}
    if comment:
        payload["$comment"] = comment
    payload.update(
        id=id, description=description, backend=backend, version=version, method=method, source=source,
        **({"provenance_note": provenance_note} if provenance_note else {}),
        entries=[e.model_dump(mode="json", exclude_none=True) for e in entries],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def parse_role_folder(folder: str, model_suffix: str | None = None) -> tuple[str, str, str]:
    """``<dataset>_<left>__<right>[_<model>]`` → (dataset, left role, right role)."""
    base = folder
    if model_suffix:
        suffix = "_" + model_suffix.replace("/", "_")
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    left_part, right_role = base.split("__", 1)
    for ds in KNOWN_DATASETS:
        if left_part.startswith(ds + "_"):
            return ds, left_part[len(ds) + 1:], right_role
    raise ValueError(f"Cannot parse folder: {folder}")


def load_latest_evaluations(*tar_paths: Path) -> dict[str, dict]:
    """evaluator name → most recent evaluation.json across the archives (the notebook's loader, same order)."""
    latest: dict[str, dict] = {}
    for tar_path in tar_paths:
        with tarfile.open(tar_path) as tar:
            for member in tar.getmembers():
                if not member.name.endswith("/evaluation.json"):
                    continue
                fobj = tar.extractfile(member)
                if fobj is None:
                    continue
                data = json.loads(fobj.read())
                name = data["evaluator_name"]
                if name not in latest or data["evaluated_at"] > latest[name]["evaluated_at"]:
                    latest[name] = data
    return latest


def matrices_from_evaluations(
    evaluations: Iterable[dict],
    *,
    model_suffix: str | None = None,
    model: str | None = None,
) -> list[CalibrationMatrix]:
    """Calibration matrices from evaluation.json payloads (optionally only those of one embedding model)."""
    matrices = []
    for data in evaluations:
        if model is not None and (data.get("eval_config") or {}).get("embedding_model") not in (None, model):
            continue
        folder = data["evaluator_name"].split("/")[-1]
        suffix = model_suffix if model_suffix is not None else (data.get("eval_config") or {}).get("embedding_model")
        try:
            ds, left, right = parse_role_folder(folder, suffix)
        except ValueError:
            continue
        result = data["result"]
        matrices.append(CalibrationMatrix(
            dataset=ds, left_role=left, right_role=right,
            item_names=result["item_names"], matrix=result["matrix"], ref_names=result.get("ref_names"),
        ))
    return matrices


def split_judge_key(key: str) -> tuple[str | None, str]:
    """``llamacpp__Qwen3-8B-Q4_K_M`` → (``llamacpp``, ``Qwen3-8B-Q4_K_M``)."""
    match = re.fullmatch(r"(llamacpp|gemini|openai|mistral)__(.+)", key)
    return (match.group(1), match.group(2)) if match else (None, key)
