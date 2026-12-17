#!/usr/bin/env python3
"""Export a pipeline run (./experiments, ./evaluations) into the result layout of results.tar.gz.

The analysis notebooks (backend/notebooks/icsa2027_*.py, calibration.ipynb) do not read the raw
run folders: they read the flat CSV files shipped in results.tar.gz. This script produces those
files from a fresh run, so the notebooks can be applied to re-generated data unchanged.

Written into OUTPUT (default ./results), one file per metric, one row per (diagram, comparison):

  generation/eval_syntax_correctness.csv     syntax_check evaluations
  generation/eval_codebleu_matrix_flat.csv   codebleu_diagram_base_NN evaluations
  generation/eval_embedding_matrix_flat.csv  embedding_{text_diagram,diagram_base_NN} evaluations
  generation/eval_graph_similarity_flat.csv  graph_similarity_diagram_base_NN evaluations
  generation/eval_llm_binary.csv             llm_binary/* evaluations (LLM judges)
  generation/eval_heuristics.csv             architecture heuristics of every generated diagram
  generation/eval_heuristics_groundtruth.csv the same heuristics for the dataset diagrams
  generation/gen_timing.csv                  per-diagram generation time, from experiments/plan.jsonl
  evaluation/evaluation_*_calibration.tar*   raw calibration evaluations, as read by calibration.ipynb
  data/                                      the generation runs (symlink to experiments/groups)

Conventions of the shipped files are kept so the notebooks run unchanged, including the
`extrinsinc` spelling of the LLM-judge mode and the model names without the `-q4_0` suffix in
eval_llm_binary.csv. Run from the pipeline's working directory (it needs ./resources).

Usage: export_results.py [--experiments experiments] [--evaluations evaluations] [--output results]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import tarfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pandas as pd

from uml_generator.domains.evaluation_payloads import LLMBinaryResult, MatrixResult, SyntaxResult
from uml_generator.domains.models import Experiment, LlamaCPPParams, ModelHost
from uml_generator.evalutation.heuristics import HEURISTIC_KEYS, compute_heuristics_from_text, nan_heuristics
from uml_generator.evalutation.plantuml_parser.errors import ParserError
from uml_generator.presets.evaluation.evaluation_common import group_id_for_generated_evaluation
from uml_generator.storage.dataset_store import get_dataset_store
from uml_generator.storage.evaluation_store import load_all_evaluations
from uml_generator.storage.experiment_store import load_all_experiments

KEY_COLUMNS = [
    "generator model host", "generator model name", "few shot numbers", "grammar prompting",
    "grammar constrained decoding", "seed", "dataset name", "item name",
]
COMPARISON_COLUMNS = [
    "comparison dataset name", "comparison item name", "comparison diagram tag", "comparison diagram version",
]
BASE_MATRIX_RE = re.compile(r"diagram_base_(\d+)")
# calibration archives read by notebooks/calibration.ipynb: archive name -> evaluator folders
CALIBRATION_ARCHIVES = {
    "evaluation_codebleu_calibration.tar": ["codebleu_calibration"],
    "evaluation_embedding_calibration.tar": ["embedding_calibration"],
    "evaluation_graph_similarity_calibration.tar": ["graph_similarity_calibration"],
    "evaluation_llm_calibration.tar.gz": ["llm_calibration"],
}
MAX_GENERATION_GAP_S = 300.0  # larger gaps between two completions are breaks, not generation time


# ---------- keys ----------

def split_run_id(run_id: str) -> tuple[str, str]:
    """'se2_exams/20200904__seed-21' -> ('se2_exams', '20200904'); identity runs keep their suffix."""
    dataset, _, rest = run_id.partition("/")
    return dataset, re.sub(r"__seed-\d+$", "", rest)


def gcd_of(experiment: Experiment):
    llamacpp = experiment.model_config.llamacpp
    if isinstance(llamacpp, LlamaCPPParams):
        return bool(llamacpp.grammar_constrained_generation)
    return None


def key_of(experiment: Experiment) -> dict:
    cfg = experiment.model_config
    dataset, item = split_run_id(experiment.run_id)
    return {
        "generator model host": cfg.model_host.value,
        "generator model name": cfg.model,
        "few shot numbers": int(cfg.few_shot_k),
        "grammar prompting": bool(cfg.grammar_prompting),
        "grammar constrained decoding": gcd_of(experiment),
        "seed": int(cfg.seed),
        "dataset name": dataset,
        "item name": item,
    }


def is_generated(experiment: Experiment) -> bool:
    return experiment.model_config.model_host != ModelHost.IDENTITY


def sort_key(experiment: Experiment) -> tuple[str, str]:
    return experiment.group_id, experiment.run_id


# ---------- evaluations ----------

def load_evaluations(evaluation_root: Path, folder_pattern: str) -> list:
    results = []
    for folder in sorted(evaluation_root.glob(folder_pattern)):
        if folder.is_dir():
            results.extend(load_all_evaluations(folder))
    return results


def syntax_rows(experiments_by_key: dict, evaluations: list) -> list[dict]:
    rows = []
    for evaluation in evaluations:
        experiment = experiments_by_key.get((evaluation.experiment_group_id, evaluation.experiment_run_id))
        if experiment is None or not is_generated(experiment) or not isinstance(evaluation.result, SyntaxResult):
            continue
        rows.append((sort_key(experiment), {
            **key_of(experiment),
            "is syntactically correct": bool(evaluation.result.is_valid),
            "syntax errors": "; ".join(evaluation.result.errors),
        }))
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


def matrix_rows(experiments_by_eval_group: dict, evaluations: list, value_column: str,
                with_embedding_model: bool = False) -> list[dict]:
    rows = []
    for evaluation in evaluations:
        result = evaluation.result
        if not isinstance(result, MatrixResult):
            continue
        family = evaluation.evaluator_name.split("/")[0]
        base = BASE_MATRIX_RE.search(family)
        intrinsic = base is None  # embedding_text_diagram: specification vs. diagram
        diagonal = all(isinstance(row, list) and len(row) == 1 for row in result.matrix)
        references = result.ref_names or result.item_names
        for gen_index, dataset_item in enumerate(result.item_names):
            experiment = experiments_by_eval_group.get((evaluation.experiment_group_id, dataset_item))
            if experiment is None:
                continue
            key = key_of(experiment)
            if diagonal:  # one score per diagram, against its own item's reference
                pairs = [(dataset_item, result.matrix[gen_index][0])]
            else:  # matrix[reference][generated]
                pairs = [(references[ref_index], row[gen_index] if gen_index < len(row) else None)
                         for ref_index, row in enumerate(result.matrix)]
            for reference_item, value in pairs:
                ref_dataset, _, ref_item = reference_item.partition("/")
                row = {}
                if with_embedding_model:
                    mode = "intrinsic" if intrinsic else "extrinsic"
                    row = {"embedding model name": evaluation.eval_config.embedding_model, "mode": mode}
                row.update(key)
                if with_embedding_model:
                    row["compared with"] = row["mode"]
                row.update({
                    "comparison dataset name": ref_dataset,
                    "comparison item name": ref_item,
                    "comparison diagram tag": None if intrinsic else "base",
                    "comparison diagram version": None if intrinsic else int(base.group(1)),
                    value_column: None if value is None or (isinstance(value, float) and math.isnan(value)) else value,
                })
                rows.append(((evaluation.evaluator_name, *sort_key(experiment)), row))
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


def short_model_name(name: str) -> str:
    return re.sub(r"-q4_0$", "", name)


def llm_rows(experiments_by_key: dict, evaluations: list) -> list[dict]:
    rows = []
    for evaluation in evaluations:
        result = evaluation.result
        if not isinstance(result, LLMBinaryResult):
            continue
        run_id = re.split(r"__llm-(?:intrinsic|extrinsic)", evaluation.experiment_run_id, maxsplit=1)[0]
        experiment = experiments_by_key.get((evaluation.experiment_group_id, run_id))
        judge = evaluation.eval_config.model_config
        if experiment is None or judge is None:
            continue
        key = key_of(experiment)
        tag = version = None
        if result.eval_type != "intrinsic" and result.reference_id:
            match = re.search(r"v(\d+)(?:_(.+))?$", result.reference_id)
            if match:
                version, tag = int(match.group(1)), match.group(2) or ""
        generated = is_generated(experiment)
        row = {
            "judge model name": short_model_name(judge.model),
            "generator model name": short_model_name(experiment.model_config.model),
            "few shot numbers": key["few shot numbers"] if generated else None,
            "grammar prompting": key["grammar prompting"] if generated else None,
            "grammar constrained decoding": key["grammar constrained decoding"] if generated else None,
            "seed": key["seed"] if generated else None,
            "dataset name": key["dataset name"],
            "item name": key["item name"],
            "mode": "intrinsic" if result.eval_type == "intrinsic" else "extrinsinc",  # sic, as shipped
            "comparison dataset name": key["dataset name"],
            "comparison item name": key["item name"],
            "comparison diagram tag": tag,
            "comparison diagram version": version,
            "decision": result.decision,
        }
        rows.append(((*sort_key(experiment), row["judge model name"], row["mode"], tag or "", version or 0), row))
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


# ---------- heuristics ----------

def heuristics_of(text: str) -> tuple[bool, dict]:
    try:
        return True, compute_heuristics_from_text(text)
    except ParserError:
        return False, nan_heuristics()


def heuristics_rows(experiments: list[Experiment]) -> list[dict]:
    rows = []
    for experiment in sorted(filter(is_generated, experiments), key=sort_key):
        valid, values = heuristics_of(experiment.generated_diagram)
        rows.append({**key_of(experiment), "is syntactically correct": valid, **values})
    return rows


def groundtruth_heuristics_rows() -> list[dict]:
    rows = []
    for item in get_dataset_store().values():
        for diagram in sorted(item.diagrams, key=lambda d: (d.version, d.tag)):
            valid, values = heuristics_of(diagram.content)
            file_name = f"component_{diagram.version:02d}" + (f"_{diagram.tag}" if diagram.tag else "") + ".puml"
            rows.append({
                "dataset name": item.dataset_name, "item name": item.item_name, "diagram file": file_name,
                "tag": diagram.tag, "version": diagram.version, "is syntactically correct": valid, **values,
            })
    return rows


# ---------- timing ----------

def generation_timing_rows(experiment_root: Path, experiments_by_key: dict) -> list[dict]:
    """Per-diagram generation time: the gap between consecutive plan events of the same host.

    The runner generates one diagram at a time per process (one process per host), so the time
    between a 'completed' event and the previous event of that host is the generation time.
    The first diagram of a session (no previous event, or a gap > MAX_GENERATION_GAP_S) is NaN.
    """
    plan = experiment_root / "plan.jsonl"
    if not plan.exists():
        return []
    events_by_host = defaultdict(list)
    for line in plan.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("event") not in ("completed", "skipped", "failed"):
            continue
        host = event["group_id"].split("__", 1)[0]
        events_by_host[host].append((datetime.fromisoformat(event["time"]), event))
    durations = {}
    for events in events_by_host.values():
        events.sort(key=lambda e: e[0])
        previous = None
        for time, event in events:
            if event["event"] == "completed":
                gap = (time - previous).total_seconds() if previous is not None else None
                durations[(event["group_id"], event["run_id"])] = (
                    gap if gap is not None and gap <= MAX_GENERATION_GAP_S else None)
            previous = time
    rows = []
    for key in sorted(durations):
        experiment = experiments_by_key.get(key)
        if experiment is not None and is_generated(experiment):
            rows.append({**key_of(experiment), "generation_duration_s": durations[key]})
    return rows


# ---------- output ----------

def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    frame = pd.DataFrame(rows, columns=columns)
    frame.to_csv(path, index=False)
    print(f"  {path} ({len(frame)} rows)")


def write_calibration_archives(evaluation_root: Path, output: Path) -> None:
    for archive, folders in CALIBRATION_ARCHIVES.items():
        present = [evaluation_root / f for f in folders if (evaluation_root / f).is_dir()]
        if not present:
            continue
        mode = "w:gz" if archive.endswith(".gz") else "w"
        with tarfile.open(output / archive, mode) as tar:
            for folder in present:
                tar.add(folder, arcname=f"evaluations/{folder.name}")
        print(f"  {output / archive}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--experiments", type=Path, default=Path("experiments"))
    parser.add_argument("--evaluations", type=Path, default=Path("evaluations"))
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()

    experiments = load_all_experiments(args.experiments)
    experiments_by_key = {(e.group_id, e.run_id): e for e in experiments}
    experiments_by_eval_group = {
        (group_id_for_generated_evaluation(e), e.model_config.dataset_item): e
        for e in experiments if is_generated(e)
    }
    print(f"Loaded {len(experiments)} experiments from {args.experiments}")

    generation = args.output / "generation"
    calibration = args.output / "evaluation"
    generation.mkdir(parents=True, exist_ok=True)
    calibration.mkdir(parents=True, exist_ok=True)
    data_link = args.output / "data"
    if not data_link.exists() and (args.experiments / "groups").is_dir():
        data_link.symlink_to((args.experiments / "groups").resolve(), target_is_directory=True)

    ev = args.evaluations
    write_csv(generation / "eval_syntax_correctness.csv",
              syntax_rows(experiments_by_key, load_evaluations(ev, "syntax_check")),
              KEY_COLUMNS + ["is syntactically correct", "syntax errors"])
    write_csv(generation / "eval_codebleu_matrix_flat.csv",
              matrix_rows(experiments_by_eval_group, load_evaluations(ev, "codebleu_diagram_base_*"), "codebleu value"),
              KEY_COLUMNS + COMPARISON_COLUMNS + ["codebleu value"])
    write_csv(generation / "eval_embedding_matrix_flat.csv",
              matrix_rows(experiments_by_eval_group,
                          load_evaluations(ev, "embedding_diagram_base_*") + load_evaluations(ev, "embedding_text_diagram"),
                          "cosine similarity value", with_embedding_model=True),
              ["embedding model name", "mode"] + KEY_COLUMNS + ["compared with"] + COMPARISON_COLUMNS
              + ["cosine similarity value"])
    write_csv(generation / "eval_graph_similarity_flat.csv",
              matrix_rows(experiments_by_eval_group, load_evaluations(ev, "graph_similarity_diagram_base_*"),
                          "graph similarity value"),
              KEY_COLUMNS + COMPARISON_COLUMNS + ["graph similarity value"])
    write_csv(generation / "eval_llm_binary.csv",
              llm_rows(experiments_by_key, load_evaluations(ev, "llm_binary")),
              ["judge model name", "generator model name", "few shot numbers", "grammar prompting",
               "grammar constrained decoding", "seed", "dataset name", "item name", "mode"]
              + COMPARISON_COLUMNS + ["decision"])
    write_csv(generation / "eval_heuristics.csv", heuristics_rows(experiments),
              KEY_COLUMNS + ["is syntactically correct"] + list(HEURISTIC_KEYS))
    write_csv(generation / "eval_heuristics_groundtruth.csv", groundtruth_heuristics_rows(),
              ["dataset name", "item name", "diagram file", "tag", "version", "is syntactically correct"]
              + list(HEURISTIC_KEYS))
    write_csv(generation / "gen_timing.csv", generation_timing_rows(args.experiments, experiments_by_key),
              KEY_COLUMNS + ["generation_duration_s"])
    write_calibration_archives(ev, calibration)


if __name__ == "__main__":
    main()
