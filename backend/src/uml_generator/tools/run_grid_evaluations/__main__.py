"""
Batch evaluation runner (with logging + dry-run)

Adds:
- Forces LLM.LLAMACPPMODEL.mode based on model_path:
    * Qwen* and *gemma-*-pt*  -> "completion"
    * *gemma-*-it*            -> "chat"   (user wrote "gemini-it", but the common files are gemma-*-it)
  Fallback: keep CSV/params value if it doesn't match the patterns.
- Always sets LLM.LLAMACPPMODEL.model_path to the selected model path for llama_cpp self-eval groups.
- More logs: counts, grouping, what evaluation is running, where experiments are loaded from.
- --dry-run: prints plan, does not call run_evaluation()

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

    # Console handler
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    # File handler
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(log_file)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    return logger


# -----------------------------
# Filesystem helpers
# -----------------------------


def is_timestamp_folder(name: str) -> bool:
    # e.g. 2026-02-26_09-48-04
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
            logger.info("[dry-run] Would delete existing union dir: %s", out)
        else:
            shutil.rmtree(out)

    if dry_run:
        logger.info("[dry-run] Would create union dir: %s", out)
        logger.info("[dry-run] Would link %d run dirs into %s", len(runs), out)
        return out

    out.mkdir(parents=True, exist_ok=True)
    for job_id, run_dir in runs:
        link_name = out / f"{job_id}__{run_dir.name}"
        symlink_or_copy_dir(run_dir, link_name, logger=logger)

    logger.info("Created union dir %s with %d runs", out, len(runs))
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


def infer_llama_mode_from_model_path(model_path: str) -> Optional[str]:
    """
    Rule requested:
      - completion for qwen and gemma-pt
      - chat for gemma-it (user wrote "gemini-it")
    """
    p = (model_path or "").lower()
    if not p:
        return None

    # completion targets
    if "qwen" in p or "gemma" in p and "-pt" in p:
        return "completion"

    # chat targets
    if "gemma" in p and "-it" in p:
        return "chat"

    return None


def force_llama_settings_for_model(
    *,
    model_path: str,
    logger: logging.Logger,
) -> None:
    """
    Always force:
      - LLM.LLAMACPPMODEL.model_path
      - LLM.LLAMACPPMODEL.mode based on model_path rule (if applicable)
    """
    if model_path:
        settings.set("LLM.LLAMACPPMODEL.model_path", model_path)
        logger.info("Set LLM.LLAMACPPMODEL.model_path=%s", model_path)

    forced_mode = infer_llama_mode_from_model_path(model_path)
    if forced_mode:
        settings.set("LLM.LLAMACPPMODEL.mode", forced_mode)
        logger.info("Forced LLM.LLAMACPPMODEL.mode=%s (from model_path)", forced_mode)
    else:
        # keep existing value, but log it
        logger.info(
            "Kept LLM.LLAMACPPMODEL.mode=%s (no rule match for model_path)",
            settings.get("LLM.LLAMACPPMODEL.mode"),
        )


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

    # Apply baseline config
    apply_params(base_params)

    # Point evaluator at union dir
    settings.set("Evaluation.experiments_location", str(experiments_location))

    # Ensure date filters do not exclude anything
    settings.set("Evaluation.from_date", None)
    settings.set("Evaluation.to_date", None)

    # Flags
    settings.set("Evaluation.syntax_check", bool(syntax_check))
    settings.set("Evaluation.graph_comparison", bool(graph_comparison))
    settings.set("Evaluation.graph_masking", bool(graph_masking))
    settings.set("Evaluation.semantic_evaluation", bool(semantic_evaluation))

    if semantic_eval_type is not None:
        settings.set("Evaluation.semantic_evaluation_type", semantic_eval_type)

    # Tagging (optional)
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
# Grouping logic for self-eval
# -----------------------------


def group_by_model(latest_runs: List[LatestRun]) -> Dict[str, List[LatestRun]]:
    """
    key:
      - llama_cpp:<model_path>    (one group per local model)
      - remote:<provider>         (one group per remote provider)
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


def progress_key(model_key: str, semantic_eval_type: str) -> str:
    return f"{model_key}|{semantic_eval_type}"


# -----------------------------
# Main
# -----------------------------


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="CSV file path with job rows")
    ap.add_argument("--experiments-root", default="./experiments/by_id", help="experiments/by_id/<job_id>/<timestamp>")
    ap.add_argument("--tmp-base", default="./evaluations/tmp_batch", help="Temp folder for union dirs")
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
        logger.info("Loaded %d completed self-evals from %s", len(done_evals), _progress_file(tmp_base))

    # Union dir with ALL latest runs
    if not dry_run:
        tmp_base.mkdir(parents=True, exist_ok=True)
    # all_union = make_flat_subset_dir(
    #     tmp_base,
    #     "all_latest",
    #     [(lr.job_id, lr.run_dir) for lr in latest],
    #     logger=logger,
    #     dry_run=dry_run,
    # )

    logger.info("Planned evaluations on %d latest experiments (1 per hash/job_id).", len(latest))

    # 2) Semantic similarity (graph comparison) WITHOUT masking
    # run_eval_once(
    #     logger=logger,
    #     dry_run=dry_run,
    #     run_type="batch/semantic_similarity_no_mask",
    #     experiments_location=all_union,
    #     base_params=base_params,
    #     syntax_check=True,
    #     graph_comparison=True,
    #     graph_masking=True,
    #     semantic_evaluation=False,
    # )

    # 3) Self semantic evaluation grouped by model/provider (extrinsic + intrinsic)
    groups = group_by_model(latest)
    logger.info("Self-eval grouping: %d groups", len(groups))
    for k, v in sorted(groups.items(), key=lambda kv: kv[0]):
        logger.info("  Group %s: %d experiments", k, len(v))

    total_groups = len(groups)

    for idx, (key, items) in enumerate(sorted(groups.items(), key=lambda kv: kv[0]), start=1):
        logger.info(
            "Starting self-eval group %d/%d: %s (runs in group=%d)",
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
        # Use first job's params as baseline for that group (plus forced llama fields below)
        rep.update(items[0].job.params)

        if key.startswith("llama_cpp:"):
            model_path = key.split("llama_cpp:", 1)[1]
            rep["LLM.model_host"] = "llama_cpp"
            # Ensure these are forced for the self-eval runner LLM
            rep["LLM.LLAMACPPMODEL.model_path"] = model_path

            # Also force mode based on the model_path rule:
            forced_mode = infer_llama_mode_from_model_path(model_path)
            if forced_mode:
                rep["LLM.LLAMACPPMODEL.mode"] = forced_mode

            logger.info("Self-eval group %s will use llama_cpp model_path=%s", key, model_path)
        else:
            provider = key.split("remote:", 1)[1]
            if provider == "gemini":
                logger.info("Skipping gemini provider")
                continue
            if provider == "mistralai":
                logger.info("Skipping mistralai provider")
                continue
            rep["LLM.model_host"] = provider
            logger.info("Self-eval group %s will use remote provider=%s", key, provider)

        # Log the llama settings that will be used
        if rep.get("LLM.model_host") == "llama_cpp":
            logger.info(
                "Self-eval llama settings: model_path=%s mode=%s",
                rep.get("LLM.LLAMACPPMODEL.model_path"),
                rep.get("LLM.LLAMACPPMODEL.mode"),
            )

        extrinsic_key = progress_key(key, "extrinsic")
        intrinsic_key = progress_key(key, "intrinsic")

        # Extrinsic
        if extrinsic_key in done_evals:
            logger.info("Skipping already completed evaluation: %s", extrinsic_key)
        else:
            run_eval_once(
                logger=logger,
                dry_run=dry_run,
                run_type=f"batch/self_sem_eval_extrinsic/{key}",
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

        # Intrinsic
        if intrinsic_key in done_evals:
            logger.info("Skipping already completed evaluation: %s", intrinsic_key)
        else:
            run_eval_once(
                logger=logger,
                dry_run=dry_run,
                run_type=f"batch/self_sem_eval_intrinsic/{key}",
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

        logger.info(
            "Finished self-eval group %d/%d: %s | remaining=%d",
            idx,
            total_groups,
            key,
            total_groups - idx,
        )

    logger.info("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
