"""Recalibration of the metrics for a remote backend (``llamacpp-gguf``): embeddings, structure, LLM judge.

Same calibration data and fitting as ICSA, with the remote embedder / judge:

- **embedding** (intrinsic + extrinsic): the matrices of ``presets/evaluation/embedding_calibration.py``
  (``make_embedding_specs_for_dataset`` + ``make_calibration_evaluator``) over the identity (ground-truth)
  diagrams, computed with `RemoteEmbeddingClient`;
- **structural**: the role pairs of ``presets/evaluation/graph_similarity_calibration.py`` with masks from the
  remote embedder; only the matrix cells the fit uses are computed (cross-role, non-shuffle specs; diagonal and
  upper triangle), each with the ICSA matching (5000 steps) and the two directions in worker processes;
- **llm**: the calibration cases of ``presets/evaluation/llm_calibration.py`` (``LLMCalibrationPreparator``)
  judged by the remote judge (ICSA prompt, grammar and decoding).

Thresholds are fitted with `calibration_fit` (the ICSA notebook code: 5-fold CV × 500 bootstrap). Raw
matrices / decisions are written to a work directory, the calibration entries to
``src/uml_generator/data/calibration_llamacpp-gguf-*.json``.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from uml_generator.domains.contracts.evaluation import CalibrationEntry, MetricId
from uml_generator.domains.models import Experiment
from uml_generator.evaluation_api import calibration_fit as fit
from uml_generator.evaluation_api.calibration_fit import CalibrationMatrix
from uml_generator.evaluation_api.calibration_io import DATA_DIR, entry_from_row, write_calibration_set

BACKEND = "llamacpp-gguf"
EMBEDDING_METHOD = (
    "presets/evaluation/embedding_calibration.py matrices with the remote embedder; "
    + "5-fold CV (seed 42) x 500 bootstrap PR-optimal thresholds, median; out-of-fold TPR/FPR"
)
STRUCTURAL_METHOD = (
    "presets/evaluation/graph_similarity_calibration.py role pairs (cross-role, non-shuffle cells used by the fit), "
    "masks from the remote embedder, 5000 matching steps; same fit as the embedding metrics"
)
JUDGE_METHOD = "presets/evaluation/llm_calibration.py cases judged through the remote endpoint (ICSA prompt/grammar)"


def _log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def identity_experiments() -> list[Experiment]:
    """In-memory identity runs (``presets/generation/identity.py``): every dataset diagram as a 'generation'."""
    from uml_generator.presets.generation.identity import build_group_id, build_run_id, generate_identity_runs
    from uml_generator.storage.dataset_store import get_dataset_store

    store = get_dataset_store()
    experiments = []
    for cfg in generate_identity_runs():
        diagram = store[cfg.dataset_item].diagrams[cfg.seed].content
        experiments.append(Experiment(
            run_id=build_run_id(cfg), group_id=build_group_id(cfg), generated_diagram=diagram,
            date=datetime(2026, 1, 1), model_config=cfg,
        ))
    return experiments


def slug(model: str) -> str:
    return model.replace("/", "_")


def provenance(model: str) -> dict[str, Any]:
    """Provenance fields recorded on every new entry: the model identity reported by the endpoint now
    (``/v1/models``; None when unavailable), the dataset version of the calibration inputs and the code version."""
    from uml_generator.domains.model_identity import served_model_identity
    from uml_generator.evaluation_api.engine import _code_version
    from uml_generator.storage.dataset_version import current_dataset_version

    return {"model_identity": served_model_identity(model), "dataset_version": current_dataset_version(),
            "code_version": _code_version()}


def _with_provenance(entries: list[CalibrationEntry], model: str) -> list[CalibrationEntry]:
    fields = provenance(model)
    return [e.model_copy(update=fields) for e in entries]


def calibration_path(kind: str, model: str, out_dir: Path = DATA_DIR) -> Path:
    return out_dir / f"calibration_{BACKEND}-{kind}-{slug(model)}.json"


def merge_entries(path: Path, entries: list[CalibrationEntry], replace_metrics: set[MetricId], **meta: Any) -> Path:
    """Writes ``entries`` into a calibration set, replacing the existing entries of ``replace_metrics``."""
    existing: list[CalibrationEntry] = []
    if path.exists():
        raw = json.loads(path.read_text())
        existing = [CalibrationEntry.model_validate(e) for e in raw.get("entries", [])]
        keys = ("$comment", "id", "description", "backend", "version", "method", "source", "provenance_note")
        meta = {**{k.lstrip("$"): raw[k] for k in keys if k in raw}, **meta}
    kept = [e for e in existing if e.metric not in replace_metrics]
    return write_calibration_set(path, entries=kept + entries, **meta)


# --------------------------------------------------------------------------------------------------
# Embedding
# --------------------------------------------------------------------------------------------------


def embedding_matrices(embedder: Any) -> list[CalibrationMatrix]:
    from uml_generator.evalutation.units import GroupEvaluationUnit
    from uml_generator.presets.evaluation import embedding_calibration as preset

    experiments = identity_experiments()
    matrices = []
    for dataset in preset.dataset_names():
        for spec in preset.make_embedding_specs_for_dataset(dataset):
            selected = [
                e for e in experiments
                if preset.is_identity_experiment_for_dataset_and_role(e, dataset_name=dataset, diagram_index=spec.right.index)
            ]
            unit = GroupEvaluationUnit(experiments=selected, evaluation_group_id=f"calibration__{dataset}")
            evaluator = preset.make_calibration_evaluator(spec=spec, dataset_name=dataset, embedder=embedder)
            result = evaluator(None, unit)
            left = preset.TEXT_ROLE_NAME if isinstance(spec, preset.IntrinsicCalibrationMatrixSpec) else spec.left.name
            matrices.append(CalibrationMatrix(
                dataset=dataset, left_role=left, right_role=spec.right.name,
                item_names=result.item_names, matrix=result.matrix, ref_names=result.ref_names,
            ))
    return matrices


def calibrate_embedding(model: str, *, embedder: Any = None, work_dir: Path, out_dir: Path = DATA_DIR) -> list[dict]:
    from uml_generator.evalutation.embedding_cache import get_remote_embedding

    embedder = embedder or get_remote_embedding(model)
    started = time.perf_counter()
    matrices = embedding_matrices(embedder)
    _log(f"embedding matrices: {len(matrices)} in {time.perf_counter() - started:.1f} s")
    _dump(work_dir / f"embedding_{slug(model)}.json", [asdict(m) for m in matrices])

    rows: list[dict] = []
    for mode in ("intrinsic", "extrinsic"):
        scores, labels, groups = fit.pairs_for(matrices, mode)
        _, mode_rows = fit.calibrate(scores, labels, groups, metric="embedding", model=model, mode=mode)
        rows.extend(mode_rows)
    entries = _with_provenance([entry_from_row(r, model=model, backend=BACKEND) for r in rows], model)
    merge_entries(
        calibration_path("embedding", model, out_dir), entries, {MetricId.EMBEDDING_SPEC, MetricId.EMBEDDING_REFERENCE},
        id=f"{BACKEND}-embedding-{slug(model)}",
        description=f"Embedding metrics and structural graph similarity with {model} served by the llama.cpp "
        "endpoint (/v1/embeddings, GGUF), recalibrated in M3.",
        backend=BACKEND, version=date.today().isoformat(), method=EMBEDDING_METHOD,
        source="python -m uml_generator.tools.run_remote_calibration",
    )
    return rows


# --------------------------------------------------------------------------------------------------
# Structural
# --------------------------------------------------------------------------------------------------


def structural_cells(include_lower: bool = False) -> list[dict]:
    """The (dataset, role pair, i, j) cells of the structural calibration that the fit uses."""
    from uml_generator.presets.evaluation import graph_similarity_calibration as preset
    from uml_generator.storage.dataset_store import get_dataset_item

    experiments = identity_experiments()
    cells = []
    for dataset in preset.dataset_names():
        for spec in preset.make_unique_specs_for_dataset(dataset):
            if spec.left == spec.right or "shuffle" in spec.left.name or "shuffle" in spec.right.name:
                continue
            lefts = sorted(
                (e for e in experiments
                 if preset.is_identity_experiment_for_dataset_and_role(e, dataset_name=dataset, diagram_index=spec.left.index)),
                key=lambda e: e.model_config.dataset_item,
            )
            names, left_texts, right_texts = [], [], []
            for experiment in lefts:  # same filtering as make_graph_similarity_calibration_evaluator
                item = get_dataset_item(experiment.model_config.dataset_item)
                right = preset.diagram_at_index(item, spec.right.index)
                if right is None or preset.parse_graph(right) is None:
                    continue
                names.append(experiment.model_config.dataset_item)
                left_texts.append(experiment.generated_diagram)
                right_texts.append(right)
            for i in range(len(names)):
                for j in range(len(names)):
                    if j < i and not include_lower:
                        continue
                    cells.append(dict(dataset=dataset, left=spec.left.name, right=spec.right.name, names=names,
                                      i=i, j=j, left_text=left_texts[i], right_text=right_texts[j]))
    return cells


def calibrate_structural(
    model: str,
    *,
    embedder: Any = None,
    work_dir: Path,
    out_dir: Path = DATA_DIR,
    concurrency: int = 8,
    limit: int | None = None,
    similarity: Any = None,
) -> list[dict]:
    from uml_generator.evaluation_api.graph_pool import ParallelGraphSimilarity
    from uml_generator.evalutation.embedding_cache import get_remote_embedding
    from uml_generator.evalutation.single_diagram import graph_similarity_score

    embedder = embedder or get_remote_embedding(model)
    similarity = similarity or ParallelGraphSimilarity()
    cells = structural_cells()
    if limit is not None:
        cells = cells[:limit]
    cache_path = work_dir / f"structural_cells_{slug(model)}.jsonl"
    done = _load_jsonl(cache_path)
    key = lambda c: f"{c['dataset']}|{c['left']}|{c['right']}|{c['i']}|{c['j']}"
    todo = [c for c in cells if key(c) not in done]
    _log(f"structural: {len(cells)} cells, {len(todo)} to compute ({concurrency} concurrent pairs)")

    started = time.perf_counter()

    def run(cell: dict) -> tuple[str, float | None]:
        score = graph_similarity_score(cell["left_text"], cell["right_text"], embedder, similarity=similarity)
        return key(cell), score

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=concurrency) as pool, cache_path.open("a") as fh:
        for n, (k, score) in enumerate(pool.map(run, todo), start=1):
            done[k] = score
            fh.write(json.dumps({"key": k, "score": score}) + "\n")
            fh.flush()
            if n % 25 == 0 or n == len(todo):
                elapsed = time.perf_counter() - started
                _log(f"structural {n}/{len(todo)} ({elapsed / n:.1f} s/pair wall)")

    matrices: dict[tuple, CalibrationMatrix] = {}
    for cell in cells:
        mkey = (cell["dataset"], cell["left"], cell["right"])
        if mkey not in matrices:
            n = len(cell["names"])
            matrices[mkey] = CalibrationMatrix(cell["dataset"], cell["left"], cell["right"], cell["names"],
                                               [[None] * n for _ in range(n)])
        matrices[mkey].matrix[cell["i"]][cell["j"]] = done.get(key(cell))
    _dump(work_dir / f"structural_{slug(model)}.json", [asdict(m) for m in matrices.values()])

    scores, labels, groups = fit.pairs_by_dataset(list(matrices.values()), "extrinsic")
    _, rows = fit.calibrate(scores, labels, groups, metric="structural", model=model, mode="extrinsic")
    if limit is None:
        entries = _with_provenance([entry_from_row(r, model=model, backend=BACKEND) for r in rows], model)
        merge_entries(
            calibration_path("embedding", model, out_dir), entries, {MetricId.GRAPH_SIMILARITY},
            id=f"{BACKEND}-embedding-{slug(model)}",
            description=f"Embedding metrics and structural graph similarity with {model} served by the llama.cpp "
            "endpoint (/v1/embeddings, GGUF), recalibrated in M3.",
            backend=BACKEND, version=date.today().isoformat(), method=EMBEDDING_METHOD + " | structural: " + STRUCTURAL_METHOD,
            source="python -m uml_generator.tools.run_remote_calibration",
        )
    return rows


# --------------------------------------------------------------------------------------------------
# LLM judge
# --------------------------------------------------------------------------------------------------


def judge_cases() -> list[dict]:
    """The ICSA LLM-calibration cases (``LLMCalibrationPreparator``) as plain dicts."""
    from uml_generator.presets.evaluation.llm_calibration import LLMCalibrationPreparator
    from uml_generator.presets.evaluation.llm_evaluator import EvaluatorSpec
    from uml_generator.evaluation_api.judges import make_llamacpp_judge_config

    spec = EvaluatorSpec(key="remote", config=make_llamacpp_judge_config("remote"))
    cases = []
    for prepared in LLMCalibrationPreparator(spec).prepare(identity_experiments()):
        unit = prepared.unit
        case = unit.calibration_case
        cases.append(dict(
            id=case.id, dataset=case.dataset_name, mode=case.eval_mode, expected=case.expected_decision,
            specification=unit.specification, candidate=unit.experiment.generated_diagram,
            reference=unit.reference_diagram if unit.eval_type == "extrinsic" else None,
        ))
    return cases


def calibrate_judge(
    model: str,
    *,
    judge: Any = None,
    work_dir: Path,
    out_dir: Path = DATA_DIR,
    concurrency: int = 4,
    limit: int | None = None,
    prompt_format: str | None = None,
) -> list[dict]:
    from uml_generator.domains.models import PromptFormat
    from uml_generator.evaluation_api.judges import make_judge

    judge = judge or make_judge(model, "llamacpp", prompt_format=PromptFormat(prompt_format) if prompt_format else None)
    fmt = judge.config.prompt_format.value if hasattr(judge, "config") else "?"
    cases = judge_cases()
    if limit is not None:
        cases = cases[:limit]
    cache_path = work_dir / f"judge_{slug(model)}_{fmt}.jsonl"
    done = _load_jsonl(cache_path)
    todo = [c for c in cases if c["id"] not in done]
    _log(f"judge {model} ({fmt} prompt): {len(cases)} cases, {len(todo)} to run ({concurrency} concurrent)")
    started = time.perf_counter()

    def run(case: dict) -> tuple[str, dict]:
        result = judge.judge(case["specification"], case["candidate"], case["mode"], case["reference"])
        return case["id"], {"decision": result.decision, "raw": result.raw_response}

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=concurrency) as pool, cache_path.open("a") as fh:
        for n, (case_id, result) in enumerate(pool.map(run, todo), start=1):
            done[case_id] = result
            fh.write(json.dumps({"key": case_id, "score": result}) + "\n")
            if n % 100 == 0 or n == len(todo):
                fh.flush()
                _log(f"judge {n}/{len(todo)} ({(time.perf_counter() - started) / n:.2f} s/case wall)")

    records = [dict(dataset=c["dataset"], mode=c["mode"], expected=c["expected"], decision=done[c["id"]]["decision"])
               for c in cases]
    unparsed = sum(r["decision"] is None for r in records)
    rows = fit.judge_rows(records, metric="llm", model=model)
    for row in rows:
        row["unparsed"] = unparsed
    if limit is None:
        entries = _with_provenance(
            [entry_from_row(r, model=model, model_host="llamacpp", backend=BACKEND) for r in rows], model
        )
        merge_entries(
            calibration_path("judge", model, out_dir), entries, {MetricId.LLM_JUDGE_SPEC, MetricId.LLM_JUDGE_REFERENCE},
            id=f"{BACKEND}-judge-{slug(model)}",
            description=f"LLM judge {model} served by the llama.cpp endpoint ({fmt} prompt, GBNF True/False, greedy), "
            "recalibrated in M3 on the ICSA calibration cases.",
            backend=BACKEND, version=date.today().isoformat(), method=JUDGE_METHOD,
            source="python -m uml_generator.tools.run_remote_calibration",
        )
    return rows


# --------------------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------------------


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def _load_jsonl(path: Path) -> dict[str, Any]:
    done: dict[str, Any] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                done[row["key"]] = row["score"]
    return done


def estimate(kind: str, measure: Callable[[], float], n_items: int, concurrency: int) -> dict[str, float]:
    """Cost estimate: measured seconds per item × items / concurrency."""
    seconds = measure()
    return {"seconds_per_item": seconds, "items": n_items, "estimated_minutes": seconds * n_items / max(1, concurrency) / 60}
