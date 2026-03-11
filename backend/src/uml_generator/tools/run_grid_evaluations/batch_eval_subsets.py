from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List

from .batch_eval_eval import run_eval_once
from .batch_eval_fs import make_flat_subset_dir
from .batch_eval_progress import (
    artifact_progress_key,
    mark_done,
    semantic_progress_key,
)
from .batch_eval_types import LatestRun


def group_by_model(latest_runs: List[LatestRun]) -> Dict[str, List[LatestRun]]:
    groups: Dict[str, List[LatestRun]] = {}
    for lr in latest_runs:
        host = (lr.job.model_host or "").strip()
        if host == "llama_cpp":
            mp = lr.job.llama_model_path or lr.job.params.get("LLM.LLAMACPPMODEL.model_path", "") or lr.job.params.get("LLM.LLamaCPPModel.model_path", "")
            key = f"llama_cpp:{mp or 'unknown_model'}"
        else:
            key = f"remote:{host or 'unknown'}"
        groups.setdefault(key, []).append(lr)
    return groups


def safe_subset_name(key: str) -> str:
    return key.replace("/", "_").replace(":", "__").replace("|", "__")


def make_subset(
    *,
    tmp_base: Path,
    key: str,
    items: List[LatestRun],
    logger: logging.Logger,
    dry_run: bool,
) -> Path:
    return make_flat_subset_dir(
        tmp_base,
        f"self_{safe_subset_name(key)}",
        [(lr.job_id, lr.run_dir) for lr in items],
        logger=logger,
        dry_run=dry_run,
    )


def build_subset_params(
    *,
    base_params: Dict[str, Any],
    items: List[LatestRun],
) -> Dict[str, Any]:
    rep = dict(base_params)
    rep.update(items[0].job.params)
    return rep


def build_gemini_subset_params(
    *,
    base_params: Dict[str, Any],
) -> Dict[str, Any]:
    """
    For Gemini judge runs, keep the judge configuration from base_params.
    Do NOT overwrite it with the generator model params from the subset items.
    """
    return dict(base_params)


def gemini_progress_key(subset_key: str, semantic_eval_type: str) -> str:
    """
    Keep Gemini progress compatibility with the original __main__.py format:
        gemini|<subset_key>|<semantic_eval_type>
    """
    return f"gemini|{subset_key}|{semantic_eval_type}"


def resolved_semantic_progress_key(
    *,
    subset_key: str,
    semantic_eval_type: str,
    judge_key: str,
) -> str:
    """
    Read Gemini progress using the original key format from __main__.py.
    Keep non-Gemini/self-eval behavior untouched by delegating to semantic_progress_key().
    """
    if judge_key == "gemini":
        return gemini_progress_key(subset_key, semantic_eval_type)
    return semantic_progress_key(subset_key, semantic_eval_type, judge_key)


def count_remaining_semantic_runs(
    *,
    subset_keys: List[str],
    done_evals: Dict[str, float],
    judge_key: str,
) -> int:
    total = 0
    for subset_key in subset_keys:
        for semantic_eval_type in ("extrinsic", "intrinsic"):
            pkey = resolved_semantic_progress_key(
                subset_key=subset_key,
                semantic_eval_type=semantic_eval_type,
                judge_key=judge_key,
            )
            if pkey not in done_evals:
                total += 1
    return total


def run_gemini_semantic_all_subsets(
    *,
    logger: logging.Logger,
    dry_run: bool,
    latest_runs: List[LatestRun],
    base_params: Dict[str, Any],
    done_evals: Dict[str, float],
    tmp_base: Path,
    completed_now: int = 0,
) -> int:
    """
    Run Gemini semantic evaluation on all generated diagrams, grouped by generator model.
    Each subset is evaluated separately, once for extrinsic and once for intrinsic,
    while saving progress after every finished run.
    """
    groups = group_by_model(latest_runs)
    subset_keys = sorted(groups.keys())

    total_remaining_at_start = count_remaining_semantic_runs(
        subset_keys=subset_keys,
        done_evals=done_evals,
        judge_key="gemini",
    )

    if total_remaining_at_start == 0:
        logger.info("No pending Gemini semantic subset evaluations.")
        return completed_now

    logger.info("Starting Gemini semantic subset evaluations")
    logger.info("Subsets: %d | pending runs: %d", len(subset_keys), total_remaining_at_start)

    for subset_key in subset_keys:
        items = groups[subset_key]

        logger.info(" ")
        logger.info("=== Gemini semantic subset: %s ===", subset_key)
        logger.info("Items in subset: %d", len(items))
        logger.info(" ")

        subset_dir = make_subset(
            tmp_base=tmp_base,
            key=subset_key,
            items=items,
            logger=logger,
            dry_run=dry_run,
        )

        rep = build_gemini_subset_params(base_params=base_params)
        rep["LLM.model_host"] = "gemini"

        completed_now = run_semantic_subset(
            logger=logger,
            dry_run=dry_run,
            subset_key=subset_key,
            subset_dir=subset_dir,
            rep=rep,
            done_evals=done_evals,
            tmp_base=tmp_base,
            judge_key="gemini",
            completed_now=completed_now,
            total_remaining_at_start=total_remaining_at_start,
        )

    return completed_now


def run_semantic_subset(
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
        pkey = resolved_semantic_progress_key(
            subset_key=subset_key,
            semantic_eval_type=semantic_eval_type,
            judge_key=judge_key,
        )

        logger.info(" ")
        logger.info("Semantic eval type: %s | progress key: %s", semantic_eval_type, pkey)
        logger.info(" ")

        if judge_key == "gemini":
            folder_part = f"gemini_sem_eval_{semantic_eval_type}"
        elif semantic_eval_type == "extrinsic":
            folder_part = "self_sem_eval_extrinsic"
        else:
            folder_part = "self_sem_eval_intrinsic"

        logger.info(
            "Will save semantic evaluation results under folder: %s",
            f"batch/{folder_part}/{subset_key}",
        )

        if pkey in done_evals:
            logger.info("Skipping already completed evaluation: %s", pkey)
            continue

        run_eval_once(
            logger=logger,
            dry_run=dry_run,
            run_type=f"batch/{folder_part}/{subset_key}",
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

        mark_done(
            tmp_base=tmp_base,
            done_evals=done_evals,
            key=pkey,
            logger=logger,
            dry_run=dry_run,
        )
        completed_now += 1
        logger.info("Completed %d/%d runs in this launch", completed_now, total_remaining_at_start)

    return completed_now


def run_embedding_subset(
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
        pkey = artifact_progress_key(subset_key, run_cfg["kind"])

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

        mark_done(
            tmp_base=tmp_base,
            done_evals=done_evals,
            key=pkey,
            logger=logger,
            dry_run=dry_run,
        )
        completed_now += 1
        logger.info("Completed %d/%d runs in this launch", completed_now, total_remaining_at_start)

    return completed_now
