"""
Batch evaluation runner (with logging + dry-run)

Behavior:
- Picks the latest experiment run for each job in the CSV.
- Groups runs into smaller subsets (by original generator model/provider).
- Runs ONLY semantic evaluation on each subset:
    * extrinsic
    * intrinsic
- Forces the semantic judge to be Gemini for ALL subsets.
- Saves progress after each completed subset/eval type so the script can resume.

Usage:
  python tools/run_batch_eval_from_csv.py --csv planned_jobs.csv
  python tools/run_batch_eval_from_csv.py --csv planned_jobs.csv --dry-run
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from uml_generator.core.uml_evaluator import run_evaluation
from uml_generator.utils.config import settings

# -----------------------------
# Logging
# -----------------------------


def setup_logging(level: str, log_file: str = "batch_eval.log") -> logging.Logger:
    logger = logging.getLogger("batch_eval")
    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s")

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(log_file)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    return logger


# -----------------------------
# Filesystem helpers
# -----------------------------


def is_timestamp_folder(name: str) -> bool:
    return len(name) == 19 and name[4] == "-" and name[7] == "-" and name[10] == "_" and name[13] == "-" and name[16] == "-"


def list_timestamp_runs_under_job(experiments_root: Path, job_id: str) -> List[Path]:
    job_dir = experiments_root / job_id
    if not job_dir.is_dir():
        return []
    runs = [p for p in job_dir.iterdir() if p.is_dir() and is_timestamp_folder(p.name)]
    runs.sort()
    return runs


def symlink_or_copy_dir(src: Path, dst: Path, *, logger: logging.Logger) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(src.resolve(), dst)
        logger.debug("Symlinked %s -> %s", dst, src)
    except Exception as e:
        logger.debug("Symlink failed (%s). Falling back to copytree for %s", e, src)
        shutil.copytree(src, dst)
        logger.debug("Copied %s -> %s", dst, src)


def make_flat_subset_dir(
    tmp_base: Path,
    name: str,
    runs: List[Tuple[str, Path]],
    *,
    logger: logging.Logger,
    dry_run: bool,
) -> Path:
    """
    runs: list of (job_id, run_dir)
    creates: tmp_base/<name>/ with entries "<job_id>__<timestamp>" -> run_dir
    """
    out = tmp_base / name

    if out.exists():
        if dry_run:
            logger.info("[dry-run] Would delete existing subset dir: %s", out)
        else:
            shutil.rmtree(out)

    if dry_run:
        logger.info("[dry-run] Would create subset dir: %s", out)
        logger.info("[dry-run] Would link %d run dirs into %s", len(runs), out)
        return out

    out.mkdir(parents=True, exist_ok=True)
    for job_id, run_dir in runs:
        link_name = out / f"{job_id}__{run_dir.name}"
        symlink_or_copy_dir(run_dir, link_name, logger=logger)

    logger.info("Created subset dir %s with %d runs", out, len(runs))
    return out


# -----------------------------
# CSV loading
# -----------------------------


@dataclass(frozen=True)
class JobRow:
    job_id: str
    model_host: str
    llama_mode: str
    llama_model_path: str
    params: Dict[str, Any]


def _safe_json_load(s: str) -> Dict[str, Any]:
    s = (s or "").strip()
    if not s:
        return {}
    return json.loads(s)


def load_jobs_csv(csv_path: Path, *, logger: logging.Logger) -> List[JobRow]:
    rows: List[JobRow] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            job_id = (r.get("job_id") or "").strip()
            if not job_id:
                continue

            params = _safe_json_load(r.get("params_json") or "")

            model_host = (r.get("LLM.model_host") or params.get("LLM.model_host") or "").strip()
            llama_mode = (r.get("LLM.LLAMACPPMODEL.mode") or "").strip()
            llama_model_path = (r.get("LLM.LLAMACPPMODEL.model_path") or "").strip()

            rows.append(
                JobRow(
                    job_id=job_id,
                    model_host=model_host,
                    llama_mode=llama_mode,
                    llama_model_path=llama_model_path,
                    params=params,
                )
            )

    logger.info("Loaded %d job rows from %s", len(rows), csv_path)
    return rows


# -----------------------------
# Latest run selection
# -----------------------------


@dataclass(frozen=True)
class LatestRun:
    job_id: str
    run_dir: Path
    job: JobRow


def pick_latest_runs(jobs: List[JobRow], experiments_root: Path, *, logger: logging.Logger) -> List[LatestRun]:
    latest: List[LatestRun] = []
    missing = 0
    for j in jobs:
        runs = list_timestamp_runs_under_job(experiments_root, j.job_id)
        if not runs:
            missing += 1
            logger.warning("No runs found for job_id=%s under %s", j.job_id, experiments_root)
            continue
        latest.append(LatestRun(job_id=j.job_id, run_dir=runs[-1], job=j))
        logger.debug("Picked latest for %s: %s", j.job_id, runs[-1])

    logger.info(
        "Picked latest runs for %d/%d jobs (%d missing)",
        len(latest),
        len(jobs),
        missing,
    )
    return latest


# -----------------------------
# Dynaconf application helpers
# -----------------------------


def apply_params(params: Dict[str, Any]) -> None:
    for k, v in params.items():
        if isinstance(k, str):
            settings.set(k, v)


def run_eval_once(
    *,
    logger: logging.Logger,
    dry_run: bool,
    run_type: str,
    experiments_location: Path,
    base_params: Dict[str, Any],
    syntax_check: bool,
    graph_comparison: bool,
    graph_masking: bool,
    semantic_evaluation: bool,
    embedding_matrix: bool,
    text_code_embedding_similarity: bool,
    semantic_eval_type: Optional[str] = None,  # "extrinsic" | "intrinsic"
) -> None:
    logger.info("=== Evaluation: %s ===", run_type)
    logger.info("Experiments location: %s", experiments_location)

    apply_params(base_params)

    settings.set("Evaluation.experiments_location", str(experiments_location))
    settings.set("Evaluation.from_date", None)
    settings.set("Evaluation.to_date", None)

    settings.set("Evaluation.syntax_check", bool(syntax_check))
    settings.set("Evaluation.graph_comparison", bool(graph_comparison))
    settings.set("Evaluation.graph_masking", bool(graph_masking))
    settings.set("Evaluation.semantic_evaluation", bool(semantic_evaluation))
    settings.set("Evaluation.embedding_matrix", bool(embedding_matrix))
    settings.set("Evaluation.text_code_embedding_similarity", bool(text_code_embedding_similarity))

    if semantic_eval_type is not None:
        settings.set("Evaluation.semantic_evaluation_type", semantic_eval_type)

    settings.set("RUN.run_type", run_type)

    logger.info(
        "Flags: syntax_check=%s graph_comparison=%s graph_masking=%s semantic_evaluation=%s semantic_eval_type=%s",
        syntax_check,
        graph_comparison,
        graph_masking,
        semantic_evaluation,
        semantic_eval_type,
    )

    if dry_run:
        logger.info("[dry-run] Would call run_evaluation() now.")
        return

    run_evaluation()
    logger.info("Finished evaluation: %s", run_type)


# -----------------------------
# Grouping logic for subsets
# -----------------------------


def group_by_model(latest_runs: List[LatestRun]) -> Dict[str, List[LatestRun]]:
    """
    Keep smaller subsets grouped by original generator family/model.
    We still use these groups only to partition the workload into smaller runs.
    The semantic judge itself will always be Gemini.
    """
    groups: Dict[str, List[LatestRun]] = {}
    for lr in latest_runs:
        host = (lr.job.model_host or "").strip()
        if host == "llama_cpp":
            mp = lr.job.llama_model_path or lr.job.params.get("LLM.LLAMACPPMODEL.model_path", "")
            key = f"llama_cpp:{mp or 'unknown_model'}"
        else:
            key = f"remote:{host or 'unknown'}"
        groups.setdefault(key, []).append(lr)
    return groups


# -----------------------------
# Resume / progress tracking
# -----------------------------


def _progress_file(tmp_base: Path) -> Path:
    return tmp_base / "batch_eval_progress.json"


def load_progress(tmp_base: Path, *, logger: logging.Logger) -> Dict[str, float]:
    path = _progress_file(tmp_base)
    if not path.exists():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Could not read progress file %s: %s", path, e)
        return {}

    if not isinstance(data, dict):
        logger.warning("Ignoring invalid progress file %s (expected JSON object)", path)
        return {}

    out: Dict[str, float] = {}
    for k, v in data.items():
        if isinstance(k, str):
            try:
                out[k] = float(v)
            except Exception:
                pass
    return out


def save_progress(tmp_base: Path, done: Dict[str, float], *, logger: logging.Logger, dry_run: bool) -> None:
    if dry_run:
        return

    path = _progress_file(tmp_base)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(done, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(path)
    logger.info("Updated progress file: %s", path)


def progress_key(model_key: str, semantic_eval_type: str, judge_key: str) -> str:
    return f"{judge_key}|{model_key}|{semantic_eval_type}"


# -----------------------------
# Main
# -----------------------------


def _safe_subset_name(key: str) -> str:
    return key.replace("/", "_").replace(":", "__").replace("|", "__")


def _make_subset(
    *,
    tmp_base: Path,
    key: str,
    items: list[Any],
    logger: logging.Logger,
    dry_run: bool,
) -> Path:
    return make_flat_subset_dir(
        tmp_base,
        f"self_{_safe_subset_name(key)}",
        [(lr.job_id, lr.run_dir) for lr in items],
        logger=logger,
        dry_run=dry_run,
    )


def _build_subset_params(
    *,
    base_params: Dict[str, Any],
    items: list[Any],
) -> Dict[str, Any]:
    rep = dict(base_params)
    rep.update(items[0].job.params)
    return rep


def _semantic_progress_key(subset_key: str, semantic_eval_type: str, judge_key: str) -> str:
    return progress_key(subset_key, semantic_eval_type, judge_key)


def _artifact_progress_key(subset_key: str, artifact_kind: str) -> str:
    return f"{subset_key}|{artifact_kind}"


def _save_completed_progress(
    *,
    tmp_base: Path,
    done_evals: Dict[str, float],
    key: str,
    logger: logging.Logger,
    dry_run: bool,
) -> None:
    done_evals[key] = time.time()
    save_progress(tmp_base, done_evals, logger=logger, dry_run=dry_run)


def _run_semantic_subset(
    *,
    logger: logging.Logger,
    dry_run: bool,
    subset_key: str,
    subset_dir: Path,
    rep: Dict[str, Any],
    done_evals: Dict[str, float],
    tmp_base: Path,
    judge_key: str,
    completed_now: int,
    total_remaining_at_start: int,
) -> int:
    for semantic_eval_type in ("extrinsic", "intrinsic"):
        pkey = _semantic_progress_key(subset_key, semantic_eval_type, judge_key)

        if pkey in done_evals:
            logger.info("Skipping already completed evaluation: %s", pkey)
            continue

        run_eval_once(
            logger=logger,
            dry_run=dry_run,
            run_type=f"batch/gemini_sem_eval_{semantic_eval_type}/{subset_key}",
            experiments_location=subset_dir,
            base_params=rep,
            syntax_check=False,
            graph_comparison=False,
            graph_masking=False,
            semantic_evaluation=True,
            embedding_matrix=False,
            text_code_embedding_similarity=False,
            semantic_eval_type=semantic_eval_type,
        )

        _save_completed_progress(
            tmp_base=tmp_base,
            done_evals=done_evals,
            key=pkey,
            logger=logger,
            dry_run=dry_run,
        )
        completed_now += 1
        logger.info(
            "Completed %d/%d runs in this launch",
            completed_now,
            total_remaining_at_start,
        )

    return completed_now


def _run_embedding_subset(
    *,
    logger: logging.Logger,
    dry_run: bool,
    subset_key: str,
    subset_dir: Path,
    rep: Dict[str, Any],
    done_evals: Dict[str, float],
    tmp_base: Path,
    completed_now: int,
    total_remaining_at_start: int,
) -> int:
    embedding_runs = [
        {
            "kind": "embedding_matrix",
            "run_type": f"batch/embedding_matrix/{subset_key}",
            "embedding_matrix": True,
            "text_code_embedding_similarity": False,
        },
        {
            "kind": "text_code_embedding_similarity",
            "run_type": f"batch/text_code_embedding_similarity/{subset_key}",
            "embedding_matrix": False,
            "text_code_embedding_similarity": True,
        },
    ]

    for run_cfg in embedding_runs:
        pkey = _artifact_progress_key(subset_key, run_cfg["kind"])

        if pkey in done_evals:
            logger.info("Skipping already completed evaluation: %s", pkey)
            continue

        run_eval_once(
            logger=logger,
            dry_run=dry_run,
            run_type=run_cfg["run_type"],
            experiments_location=subset_dir,
            base_params=rep,
            syntax_check=False,
            graph_comparison=False,
            graph_masking=False,
            semantic_evaluation=False,
            embedding_matrix=run_cfg["embedding_matrix"],
            text_code_embedding_similarity=run_cfg["text_code_embedding_similarity"],
            semantic_eval_type="extrinsic",
        )

        _save_completed_progress(
            tmp_base=tmp_base,
            done_evals=done_evals,
            key=pkey,
            logger=logger,
            dry_run=dry_run,
        )
        completed_now += 1
        logger.info(
            "Completed %d/%d runs in this launch",
            completed_now,
            total_remaining_at_start,
        )

    return completed_now


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="CSV file path with job rows")
    ap.add_argument("--experiments-root", default="./experiments/by_id", help="experiments/by_id/<job_id>/<timestamp>")
    ap.add_argument("--tmp-base", default="./evaluations/tmp_batch", help="Temp folder for subset dirs and progress")
    ap.add_argument("--base-params-json", default="", help="Optional JSON file with baseline dynaconf overrides for ALL runs")
    ap.add_argument("--dry-run", action="store_true", help="Print plan only; do not call run_evaluation() or modify dirs")
    ap.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    args = ap.parse_args()

    logger = setup_logging(args.log_level)
    dry_run: bool = bool(args.dry_run)

    csv_path = Path(args.csv)
    experiments_root = Path(args.experiments_root)
    tmp_base = Path(args.tmp_base)

    logger.info("Starting batch eval")
    logger.info("CSV: %s", csv_path)
    logger.info("Experiments root: %s", experiments_root)
    logger.info("Tmp base: %s", tmp_base)
    logger.info("Dry-run: %s", dry_run)

    base_params: Dict[str, Any] = {}
    if args.base_params_json:
        base_params = json.loads(Path(args.base_params_json).read_text(encoding="utf-8"))
        logger.info("Loaded base params JSON with %d keys: %s", len(base_params), args.base_params_json)

    jobs = load_jobs_csv(csv_path, logger=logger)
    latest = pick_latest_runs(jobs, experiments_root, logger=logger)
    if not latest:
        logger.error("No latest runs found; nothing to do.")
        return 1

    done_evals = load_progress(tmp_base, logger=logger)
    if done_evals:
        logger.info("Loaded %d completed subset runs from %s", len(done_evals), _progress_file(tmp_base))

    if not dry_run:
        tmp_base.mkdir(parents=True, exist_ok=True)

    logger.info("Planned subset-based evaluations on %d latest experiments.", len(latest))

    groups = group_by_model(latest)
    logger.info("Subset grouping: %d groups", len(groups))
    for k, v in sorted(groups.items(), key=lambda kv: kv[0]):
        logger.info("  Subset %s: %d experiments", k, len(v))

    total_groups = len(groups)
    judge_key = "gemini"

    semantic_total_runs = total_groups * 2
    embedding_total_runs = total_groups * 2
    total_runs = semantic_total_runs + embedding_total_runs

    already_done = 0
    for subset_key in groups:
        already_done += sum(
            1
            for semantic_eval_type in ("extrinsic", "intrinsic")
            if _semantic_progress_key(subset_key, semantic_eval_type, judge_key) in done_evals
        )
        already_done += sum(
            1
            for artifact_kind in ("embedding_matrix", "text_code_embedding_similarity")
            if _artifact_progress_key(subset_key, artifact_kind) in done_evals
        )

    logger.info(
        "Total subset runs planned: %d | already completed: %d | remaining: %d",
        total_runs,
        already_done,
        total_runs - already_done,
    )

    completed_now = 0
    total_remaining_at_start = total_runs - already_done

    # # ------------------------------------------------------------------
    # # 1) semantic evaluation loop (Gemini judge), subset by subset
    # # ------------------------------------------------------------------
    # for idx, (key, items) in enumerate(sorted(groups.items(), key=lambda kv: kv[0]), start=1):
    #     logger.info(
    #         "Starting semantic subset %d/%d: %s (experiments in subset=%d)",
    #         idx,
    #         total_groups,
    #         key,
    #         len(items),
    #     )

    #     subset = _make_subset(
    #         tmp_base=tmp_base,
    #         key=key,
    #         items=items,
    #         logger=logger,
    #         dry_run=dry_run,
    #     )

    #     rep = _build_subset_params(base_params=base_params, items=items)

    #     # Force Gemini as evaluator for all semantic subset runs
    #     rep["LLM.model_host"] = "gemini"

    #     logger.info(
    #         "Subset %s will use Gemini as semantic judge (original subset source=%s)",
    #         key,
    #         key,
    #     )

    #     completed_now = _run_semantic_subset(
    #         logger=logger,
    #         dry_run=dry_run,
    #         subset_key=key,
    #         subset_dir=subset,
    #         rep=rep,
    #         done_evals=done_evals,
    #         tmp_base=tmp_base,
    #         judge_key=judge_key,
    #         completed_now=completed_now,
    #         total_remaining_at_start=total_remaining_at_start,
    #     )

    #     remaining_runs = total_runs - len(done_evals)
    #     logger.info(
    #         "Finished semantic subset %d/%d: %s | remaining runs=%d",
    #         idx,
    #         total_groups,
    #         key,
    #         remaining_runs,
    #     )

    # ------------------------------------------------------------------
    # 2) embedding artifact loop, subset by subset
    # ------------------------------------------------------------------
    for idx, (key, items) in enumerate(sorted(groups.items(), key=lambda kv: kv[0]), start=1):
        logger.info(
            "Starting embedding subset %d/%d: %s (experiments in subset=%d)",
            idx,
            total_groups,
            key,
            len(items),
        )

        subset = _make_subset(
            tmp_base=tmp_base,
            key=key,
            items=items,
            logger=logger,
            dry_run=dry_run,
        )

        rep = _build_subset_params(base_params=base_params, items=items)

        completed_now = _run_embedding_subset(
            logger=logger,
            dry_run=dry_run,
            subset_key=key,
            subset_dir=subset,
            rep=rep,
            done_evals=done_evals,
            tmp_base=tmp_base,
            completed_now=completed_now,
            total_remaining_at_start=total_remaining_at_start,
        )

        remaining_runs = total_runs - len(done_evals)
        logger.info(
            "Finished embedding subset %d/%d: %s | remaining runs=%d",
            idx,
            total_groups,
            key,
            remaining_runs,
        )

    logger.info("Done.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
