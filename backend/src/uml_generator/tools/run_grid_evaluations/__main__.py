from __future__ import annotations

import argparse
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from uml_generator.core.uml_evaluator import run_evaluation
from uml_generator.tools._grid_common import (
    Job,
    RunnerPaths,
    build_jobs,
    load_latest_job_event,
    make_job_id,
    plan_jobs_into_registry,
    run_jobs,
    select_jobs,
    write_planned_jobs_csv,
    write_status_snapshot_csv,
)
from uml_generator.utils.config import settings

# -----------------------------
# Helpers: experiment discovery
# -----------------------------


def is_timestamp_folder(name: str) -> bool:
    return (
        len(name) == 19
        and name[4] == "-"
        and name[7] == "-"
        and name[10] == "_"
        and name[13] == "-"
        and name[16] == "-"
    )


def list_all_job_ids(experiments_root: Path) -> List[str]:
    if not experiments_root.exists():
        return []
    return sorted([p.name for p in experiments_root.iterdir() if p.is_dir()])


def list_timestamp_runs_under_job(experiments_root: Path, job_id: str) -> List[Path]:
    out: List[Path] = []
    job_dir = experiments_root / job_id
    if not job_dir.is_dir():
        return out
    for child in job_dir.iterdir():
        if child.is_dir() and is_timestamp_folder(child.name):
            out.append(child)
    out.sort()
    return out


def symlink_or_copy(src: Path, dst: Path) -> None:
    try:
        os.symlink(src.resolve(), dst)
    except Exception:
        shutil.copytree(src, dst)


def make_flat_union_dir(tmp_base: Path, experiments_root: Path) -> Path:
    """
    Creates: tmp_base/union_all/ containing symlinks to every timestamp folder
    under experiments_root/by_id/<job_id>/<timestamp>.
    """
    union_dir = tmp_base / "union_all"
    if union_dir.exists():
        shutil.rmtree(union_dir)
    union_dir.mkdir(parents=True, exist_ok=True)

    for gen_job_id in list_all_job_ids(experiments_root):
        runs = list_timestamp_runs_under_job(experiments_root, gen_job_id)
        if not runs:
            continue
        newest = runs[-1]
        link_name = union_dir / f"{gen_job_id}__{newest.name}"
        symlink_or_copy(newest, link_name)

    return union_dir


def make_flat_subset_dir(tmp_base: Path, gen_job_id: str, runs: List[Path]) -> Path:
    subset_dir = tmp_base / f"subset_{gen_job_id}"
    if subset_dir.exists():
        shutil.rmtree(subset_dir)
    subset_dir.mkdir(parents=True, exist_ok=True)

    for run in runs:
        link_name = subset_dir / run.name
        symlink_or_copy(run, link_name)

    return subset_dir


def make_flat_group_subset_dir(
    tmp_base: Path, group_name: str, runs: List[tuple[str, Path]]
) -> Path:
    """
    runs: list of (gen_job_id, run_dir). Symlink each run, prefixing with gen_job_id.
    """
    subset_dir = tmp_base / f"group_{group_name}"
    if subset_dir.exists():
        shutil.rmtree(subset_dir)
    subset_dir.mkdir(parents=True, exist_ok=True)

    for gen_job_id, run in runs:
        link_name = subset_dir / f"{gen_job_id}__{run.name}"
        symlink_or_copy(run, link_name)

    return subset_dir


# -----------------------------
# Read model params from TOML snapshot
# -----------------------------


def _toml_load(path: Path) -> Dict[str, Any]:
    # py>=3.11: tomllib; otherwise tomli is commonly installed
    try:
        import tomllib as _toml
    except Exception:
        import tomli as _toml  # type: ignore
    return _toml.loads(path.read_text(encoding="utf-8", errors="ignore"))


def flatten(d: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(flatten(v, key))
        else:
            out[key] = v
    return out


def read_params_from_run(run_dir: Path) -> Dict[str, Any]:
    cfg = run_dir / "experiment_config.toml"
    if not cfg.exists():
        return {}
    raw = _toml_load(cfg)
    flat = flatten(raw)

    # Keep only LLM.* keys (plus anything else you might need)
    params = {k: v for k, v in flat.items() if k.startswith("LLM.")}
    return params


def infer_llama_cpp_mode(model_path: str, rule: Dict[str, Any]) -> str:
    mode_rule = rule.get("llama_cpp_mode_by_model", {})
    for item in mode_rule.get("contains", []):
        if item.get("substr") and item["substr"] in model_path:
            return item.get("mode", mode_rule.get("default_mode", "chat"))
    return mode_rule.get("default_mode", "chat")


# -----------------------------
# Dynaconf apply
# -----------------------------


def apply_dynaconf_params(params: Dict[str, Any]) -> None:
    for path, value in params.items():
        settings.set(path, value)


# -----------------------------
# Build evaluation jobs
# -----------------------------


@dataclass(frozen=True)
class EvalJob:
    job: Job
    experiments_location: str


def build_evaluation_jobs(spec: Dict[str, Any]) -> List[EvalJob]:
    defaults = spec.get("defaults", {})
    out_cfg = spec.get("output", {})
    rules = spec.get("rules", {})

    experiments_root = Path(
        defaults.get("Evaluation.experiments_root", "./experiments/by_id")
    )
    tmp_base = Path("./evaluations/tmp_roots")
    tmp_base.mkdir(parents=True, exist_ok=True)

    # 1) Static jobs from grids (phase 1/2/3-all/4/5)
    base_jobs = build_jobs(spec)

    # Prepare union_all once (used by all "scope=all")
    union_all = make_flat_union_dir(tmp_base, experiments_root)

    jobs: List[EvalJob] = []
    for j in base_jobs:
        scope = j.params.get("Evaluation.scope", "all")
        if scope == "all":
            params = dict(j.params)
            if "LLM.LLamaCPPModel.model_path" in params:
                params["LLM.LLamaCPPModel.model_path_all"] = params[
                    "LLM.LLamaCPPModel.model_path"
                ]
            params["Evaluation.experiments_location"] = str(union_all)
            job_id = make_job_id(params)
            jobs.append(
                EvalJob(
                    Job(job_id=job_id, params=params, grid_name=j.grid_name),
                    str(union_all),
                )
            )
        else:
            # reserved for future scopes
            params = dict(j.params)
            params["Evaluation.experiments_location"] = str(union_all)
            job_id = make_job_id(params)
            jobs.append(
                EvalJob(
                    Job(job_id=job_id, params=params, grid_name=j.grid_name),
                    str(union_all),
                )
            )

    # 2) Dynamic semantic self-eval jobs (GROUPED)
    self_rule = rules.get("semantic_self_eval", {})
    if self_rule.get("enabled", False):
        remote_ok = set(self_rule.get("remote_providers", []))
        allowed_llama = set(self_rule.get("allowed_llama_cpp_models", []))

        # Collect newest run per generator job id
        newest_by_gen: list[tuple[str, Path, Dict[str, Any]]] = []
        for gen_job_id in list_all_job_ids(experiments_root):
            runs = list_timestamp_runs_under_job(experiments_root, gen_job_id)
            if not runs:
                continue
            newest = runs[-1]
            gen_params = read_params_from_run(newest)
            newest_by_gen.append((gen_job_id, newest, gen_params))

        # Group them
        print(
            "DISCOVERED HOSTS:",
            sorted({p.get("LLM.model_host") for _, _, p in newest_by_gen}),
        )
        llama_mps = sorted(
            {
                str(p.get("LLM.LLamaCPPModel.model_path", ""))
                for _, _, p in newest_by_gen
                if p.get("LLM.model_host") == "llama_cpp"
            }
        )
        print("LLAMA MODEL PATHS (raw):", llama_mps[:50])
        print("ALLOWED LLAMA:", sorted(allowed_llama))
        groups: dict[tuple, list[tuple[str, Path, Dict[str, Any]]]] = {}
        for gen_job_id, newest, gen_params in newest_by_gen:
            host = gen_params.get("LLM.model_host")
            if not host:
                continue

            if host == "llama_cpp":
                mp = str(gen_params.get("LLM.LLamaCPPModel.model_path", ""))
                if allowed_llama and mp not in allowed_llama:
                    continue

                mode = gen_params.get("LLM.LLamaCPPModel.mode")
                if not mode:
                    mode = infer_llama_cpp_mode(mp, self_rule)

                key = ("llama_cpp", mp, mode)
            else:
                if host not in remote_ok:
                    continue
                # aggregate by provider (openai/mistralai/gemini)
                key = (host,)

            groups.setdefault(key, []).append((gen_job_id, newest, gen_params))

        # Build one eval job per group
        for key, items in groups.items():
            host = key[0]
            rep_params = items[0][
                2
            ]  # representative params (same model for llama_cpp; provider for remote)

            params = dict(defaults)
            params.update(
                {
                    "Evaluation.syntax_check": False,
                    "Evaluation.graph_comparison": False,
                    "Evaluation.graph_masking": False,
                    "Evaluation.semantic_evaluation": True,
                    "Evaluation.embedding_matrix": False,
                    "Evaluation.text_code_embedding_similarity": False,
                    "Evaluation.scope": "self",
                }
            )
            params.update(rep_params)

            # If llama_cpp group, enforce grouped model identity
            if host == "llama_cpp":
                _, mp, mode = key
                params["LLM.LLamaCPPModel.model_path"] = mp
                params["LLM.LLamaCPPModel.mode"] = mode
                params["LLM.LLamaCPPModel.model_path_self"] = mp  # for CSV clarity
            else:
                # remote: still include a "self" marker if you want in CSV
                params["LLM.model_host"] = host

            # subset dir = all newest runs in that group
            group_name = "__".join(str(x).replace("/", "_") for x in key)
            subset_dir = make_flat_group_subset_dir(
                tmp_base,
                group_name,
                [(gen_job_id, newest) for gen_job_id, newest, _ in items],
            )
            params["Evaluation.experiments_location"] = str(subset_dir)

            job_id = make_job_id(params)
            jobs.append(
                EvalJob(
                    Job(
                        job_id=job_id,
                        params=params,
                        grid_name=f"phase5_semantic_self_eval:{group_name}",
                    ),
                    str(subset_dir),
                )
            )

    # Dedupe by job_id
    uniq: Dict[str, EvalJob] = {}
    for ej in jobs:
        uniq[ej.job.job_id] = ej
    return list(uniq.values())


def phase_rank(grid_name: str) -> int:
    if grid_name.startswith("phase1_"):
        return 10
    if grid_name.startswith("phase2_"):
        return 20
    if grid_name.startswith("phase3_"):
        return 30
    if grid_name.startswith("phase4_"):
        return 40
    if grid_name.startswith("phase5_"):
        return 50
    return 999


def spec_columns(spec: Dict[str, Any]) -> List[str]:
    cols = set(spec.get("defaults", {}).keys())
    for g in spec.get("grids", []):
        cols.update((g.get("defaults", {}) or {}).keys())
        cols.update((g.get("grid", {}) or {}).keys())

    # Always include these even if they are dynamically injected (self-eval)
    cols.update(
        {
            "Evaluation.scope",
            "Evaluation.experiments_location",
            "LLM.model_host",
            "LLM.LLamaCPPModel.mode",
            "LLM.LLamaCPPModel.model_path",
            "LLM.LLamaCPPModel.model_path_all",
            "LLM.LLamaCPPModel.model_path_self",
        }
    )
    return sorted(cols)


# -----------------------------
# Execute one evaluation job
# -----------------------------


def make_execute_job(run_type_prefix: str):
    def execute(job: Job):
        apply_dynaconf_params(job.params)
        settings.set("RUN.job_id", job.job_id)
        settings.set("RUN.run_type", f"{run_type_prefix}/{job.job_id}")
        run_evaluation()

    return execute


# -----------------------------
# Main
# -----------------------------


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", type=str, default="resources/evaluation_spec.json")
    ap.add_argument("--only", choices=["all", "pending", "failed"], default=None)
    ap.add_argument("--limit", type=int, default=0, help="0 = no limit")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))

    out_cfg = spec.get("output", {})
    run_type_prefix = out_cfg.get("run_type_prefix", "evaluations/by_id")
    paths = RunnerPaths(
        registry_jsonl=Path(
            out_cfg.get("registry_jsonl", "evaluations/registry.jsonl")
        ),
        planned_csv=Path(out_cfg.get("planned_csv", "evaluations/planned_jobs.csv")),
        status_csv=Path(out_cfg.get("status_csv", "evaluations/jobs_status.csv")),
    )

    eval_jobs = build_evaluation_jobs(spec)
    jobs = [ej.job for ej in eval_jobs]

    # Enforce phase order
    jobs.sort(key=lambda j: (phase_rank(j.grid_name), j.grid_name, j.job_id))

    latest_by_id = load_latest_job_event(paths.registry_jsonl)

    plan_jobs_into_registry(jobs, paths.registry_jsonl, latest_by_id)
    write_status_snapshot_csv(paths.status_csv, latest_by_id)

    selected = select_jobs(jobs, latest_by_id, args.only)
    if args.limit and args.limit > 0:
        selected = selected[: args.limit]

    print(f"Eval jobs total: {len(jobs)} | selected: {len(selected)}")
    print(f"Registry: {paths.registry_jsonl}")
    print(f"Status snapshot: {paths.status_csv}")

    if args.dry_run:
        columns = spec_columns(spec)
        write_planned_jobs_csv(paths.planned_csv, selected, columns=columns)
        print(f"Planned eval jobs CSV written to: {paths.planned_csv}")
        return 0

    failures = run_jobs(
        selected,
        registry_path=paths.registry_jsonl,
        status_csv_path=paths.status_csv,
        latest_by_id=latest_by_id,
        execute_job=make_execute_job(run_type_prefix),
    )

    print(f"Done. failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
