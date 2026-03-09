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
        logger.info("Loaded %d completed subset semantic evals from %s", len(done_evals), _progress_file(tmp_base))

    if not dry_run:
        tmp_base.mkdir(parents=True, exist_ok=True)

    logger.info("Planned subset-based semantic evaluations on %d latest experiments.", len(latest))

    groups = group_by_model(latest)
    logger.info("Subset grouping: %d groups", len(groups))
    for k, v in sorted(groups.items(), key=lambda kv: kv[0]):
        logger.info("  Subset %s: %d experiments", k, len(v))

    total_groups = len(groups)
    total_runs = total_groups * 2  # extrinsic + intrinsic
    judge_key = "gemini"
    already_done = sum(1 for g in groups for t in ("extrinsic", "intrinsic") if progress_key(g, t, judge_key) in done_evals)

    logger.info(
        "Total semantic runs planned with Gemini: %d | already completed: %d | remaining: %d",
        total_runs,
        already_done,
        total_runs - already_done,
    )

    completed_now = 0

    for idx, (key, items) in enumerate(sorted(groups.items(), key=lambda kv: kv[0]), start=1):
        logger.info(
            "Starting subset %d/%d: %s (runs in subset=%d)",
            idx,
            total_groups,
            key,
            len(items),
        )

        safe_name = key.replace("/", "_").replace(":", "__").replace("|", "__")
        subset = make_flat_subset_dir(
            tmp_base,
            f"self_{safe_name}",
            [(lr.job_id, lr.run_dir) for lr in items],
            logger=logger,
            dry_run=dry_run,
        )

        rep = dict(base_params)
        rep.update(items[0].job.params)

        # Force Gemini as evaluator for ALL subsets
        rep["LLM.model_host"] = "gemini"

        logger.info(
            "Subset %s will use Gemini as semantic judge (original subset source=%s)",
            key,
            key,
        )

        extrinsic_key = progress_key(key, "extrinsic", judge_key)
        intrinsic_key = progress_key(key, "intrinsic", judge_key)

        if extrinsic_key in done_evals:
            logger.info("Skipping already completed evaluation: %s", extrinsic_key)
        else:
            run_eval_once(
                logger=logger,
                dry_run=dry_run,
                run_type=f"batch/gemini_sem_eval_extrinsic/{key}",
                experiments_location=subset,
                base_params=rep,
                syntax_check=False,
                graph_comparison=False,
                graph_masking=False,
                semantic_evaluation=True,
                semantic_eval_type="extrinsic",
            )
            done_evals[extrinsic_key] = time.time()
            save_progress(tmp_base, done_evals, logger=logger, dry_run=dry_run)
            completed_now += 1
            logger.info(
                "Completed %d/%d semantic runs in this launch",
                completed_now,
                total_runs - already_done,
            )

        if intrinsic_key in done_evals:
            logger.info("Skipping already completed evaluation: %s", intrinsic_key)
        else:
            run_eval_once(
                logger=logger,
                dry_run=dry_run,
                run_type=f"batch/gemini_sem_eval_intrinsic/{key}",
                experiments_location=subset,
                base_params=rep,
                syntax_check=False,
                graph_comparison=False,
                graph_masking=False,
                semantic_evaluation=True,
                semantic_eval_type="intrinsic",
            )
            done_evals[intrinsic_key] = time.time()
            save_progress(tmp_base, done_evals, logger=logger, dry_run=dry_run)
            completed_now += 1
            logger.info(
                "Completed %d/%d semantic runs in this launch",
                completed_now,
                total_runs - already_done,
            )

        remaining_subset_runs = sum(1 for g2 in groups for t2 in ("extrinsic", "intrinsic") if progress_key(g2, t2, judge_key) not in done_evals)

        logger.info(
            "Finished subset %d/%d: %s | remaining semantic runs=%d",
            idx,
            total_groups,
            key,
            remaining_subset_runs,
        )

    logger.info("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
