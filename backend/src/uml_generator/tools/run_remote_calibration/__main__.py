"""Recalibrates the metrics for the remote llama.cpp backend (``llamacpp-gguf``).

Reuses the ICSA calibration presets (calibration pairs/cases) and fit (5-fold CV × 500 bootstrap), computing
the scores with the remote embedder / judge of ``LLAMA_CPP_BASE_URL``. Writes the calibration sets to
``src/uml_generator/data/calibration_llamacpp-gguf-*.json`` and the raw matrices/decisions (resumable caches)
to ``--work-dir``. Run from ``backend/``::

    python -m uml_generator.tools.run_remote_calibration estimate  [--embedding-model M] [--judge-model J]
    python -m uml_generator.tools.run_remote_calibration embedding [--embedding-model embeddinggemma-2]
    python -m uml_generator.tools.run_remote_calibration structural [--embedding-model ...] [--concurrency 8]
    python -m uml_generator.tools.run_remote_calibration llm [--judge-model qwen3.5-9b] [--concurrency 4]

``--limit N`` runs only the first N pairs/cases (a documented subset; no calibration file is written).
Graph-similarity workers: ``COMPOGEN_EVAL_GRAPH_WORKERS`` (default: half the CPUs, at most 8).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from uml_generator.env import load_project_env
from uml_generator.evaluation_api import recalibration as rc
from uml_generator.evaluation_api.calibration_io import DATA_DIR


def _summary(rows: list[dict]) -> None:
    for r in rows:
        if r.get("dataset") == "all":
            thr = r.get("threshold")
            print(json.dumps({
                "metric": r["metric"], "mode": r["mode"], "model": r["model"],
                "threshold": None if thr is None or thr != thr else round(thr, 4),
                "tpr": round(r["tpr"], 4), "fpr": round(r["fpr"], 4), "f1": round(r["1__f1-score"], 4),
                "support": [int(r["1__support"]), int(r["0__support"])],
            }))


def _estimate(args: argparse.Namespace) -> None:
    from uml_generator.evaluation_api.graph_pool import ParallelGraphSimilarity, default_workers
    from uml_generator.evaluation_api.judges import make_judge
    from uml_generator.evalutation.embedding_cache import get_remote_embedding
    from uml_generator.evalutation.single_diagram import graph_similarity_score

    embedder = get_remote_embedding(args.embedding_model)
    cells = rc.structural_cells()
    sample = cells[:: max(1, len(cells) // args.sample)][: args.sample]
    similarity = ParallelGraphSimilarity()
    started = time.perf_counter()
    for cell in sample:
        graph_similarity_score(cell["left_text"], cell["right_text"], embedder, similarity=similarity)
    per_pair = (time.perf_counter() - started) / len(sample)
    concurrent_pairs = max(1, default_workers() // 2)
    print(json.dumps({"structural": {
        "pairs": len(cells), "seconds_per_pair_sequential": round(per_pair, 1), "concurrent_pairs": concurrent_pairs,
        "estimated_minutes": round(per_pair * len(cells) / concurrent_pairs / 60, 1),
    }}))

    judge = make_judge(args.judge_model, "llamacpp")
    cases = rc.judge_cases()
    sample = cases[:: max(1, len(cases) // args.sample)][: args.sample]
    started = time.perf_counter()
    for case in sample:
        judge.judge(case["specification"], case["candidate"], case["mode"], case["reference"])
    per_case = (time.perf_counter() - started) / len(sample)
    print(json.dumps({"llm": {
        "cases": len(cases), "seconds_per_case_sequential": round(per_case, 2), "concurrency": args.concurrency,
        "estimated_minutes": round(per_case * len(cases) / args.concurrency / 60, 1),
    }}))


def main() -> None:
    """Runs the tool."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=["estimate", "embedding", "structural", "llm"])
    parser.add_argument("--embedding-model", default="embeddinggemma-2")
    parser.add_argument("--judge-model", default="qwen3.5-9b")
    parser.add_argument("--prompt-format", choices=["text", "chat"], default=None)
    parser.add_argument("--concurrency", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sample", type=int, default=6, help="pairs/cases timed by `estimate`")
    parser.add_argument("--work-dir", type=Path, default=Path("evaluations/remote_calibration"))
    parser.add_argument("--out-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    load_project_env()

    if args.kind == "estimate":
        args.concurrency = args.concurrency or 4
        _estimate(args)
    elif args.kind == "embedding":
        _summary(rc.calibrate_embedding(args.embedding_model, work_dir=args.work_dir, out_dir=args.out_dir))
    elif args.kind == "structural":
        _summary(rc.calibrate_structural(
            args.embedding_model, work_dir=args.work_dir, out_dir=args.out_dir,
            concurrency=args.concurrency or 8, limit=args.limit,
        ))
    else:
        _summary(rc.calibrate_judge(
            args.judge_model, work_dir=args.work_dir, out_dir=args.out_dir,
            concurrency=args.concurrency or 4, limit=args.limit, prompt_format=args.prompt_format,
        ))


if __name__ == "__main__":
    main()
