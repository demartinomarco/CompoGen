"""
Batch evaluation runner (with logging + dry-run)

Behavior:
- Picks the latest experiment run for each job in the CSV.
- Groups runs into smaller subsets (by original generator model/provider).
- Runs subset-based evaluations with progress tracking so the script can resume:
    * self semantic evaluation for selected judges
    * embedding_matrix
    * text_code_embedding_similarity

Usage:
  python -m uml_generator.tools.run_grid_evaluations --csv planned_jobs.csv
  python -m uml_generator.tools.run_grid_evaluations --csv planned_jobs.csv --dry-run
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict

from .batch_eval_eval import run_eval_once
from .batch_eval_fs import load_jobs_csv, pick_latest_runs
from .batch_eval_logging import setup_logging
from .batch_eval_progress import (
    artifact_progress_key,
    load_progress,
    mark_done,
    progress_file,
    semantic_progress_key,
)
from .batch_eval_subsets import (
    build_subset_params,
    group_by_model,
    make_subset,
    run_embedding_subset,
    run_gemini_semantic_all_subsets,
    run_semantic_subset,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="CSV file path with job rows")
    ap.add_argument(
        "--experiments-root",
        default="./experiments/by_id",
        help="experiments/by_id/<job_id>/<timestamp>",
    )
    ap.add_argument(
        "--tmp-base",
        default="./evaluations/tmp_batch",
        help="Temp folder for subset dirs and progress",
    )
    ap.add_argument(
        "--base-params-json",
        default="",
        help="Optional JSON file with baseline dynaconf overrides for ALL runs",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Print plan only; do not call run_evaluation() or modify dirs",
    )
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
        logger.info("Loaded %d completed subset runs from %s", len(done_evals), progress_file(tmp_base))

    if not dry_run:
        tmp_base.mkdir(parents=True, exist_ok=True)

    logger.info("Planned subset-based evaluations on %d latest experiments.", len(latest))

    groups = group_by_model(latest)
    logger.info("Subset grouping: %d groups", len(groups))
    for k, v in sorted(groups.items(), key=lambda kv: kv[0]):
        logger.info("  Subset %s: %d experiments", k, len(v))

    total_groups = len(groups)

    # Add llama_cpp here. It evaluates only its own subset.
    self_semantic_judges = {
        "openai": "chatgpt",
        "mistralai": "mistralai",
        "llama_cpp": "llama_cpp",
    }

    embedding_total_runs = total_groups * 2
    self_semantic_total_runs = sum(
        2 for _, items in groups.items() if items and items[0].job.params.get("LLM.model_host") in self_semantic_judges
    )

    gemini_semantic_total_runs = total_groups * 2
    total_runs = embedding_total_runs + self_semantic_total_runs + gemini_semantic_total_runs

    already_done = 0
    for subset_key, items in groups.items():
        already_done += sum(
            1
            for artifact_kind in ("embedding_matrix", "text_code_embedding_similarity")
            if artifact_progress_key(subset_key, artifact_kind) in done_evals
        )

        model_host = items[0].job.params.get("LLM.model_host") if items else None
        self_judge_key = self_semantic_judges.get(model_host)
        if self_judge_key is not None:
            already_done += sum(
                1
                for semantic_eval_type in ("extrinsic", "intrinsic")
                if semantic_progress_key(subset_key, semantic_eval_type, self_judge_key) in done_evals
            )

    logger.info(
        "Total subset runs planned: %d | already completed: %d | remaining: %d",
        total_runs,
        already_done,
        total_runs - already_done,
    )

    completed_now = 0
    total_remaining_at_start = total_runs - already_done

    # ------------------------------------------------------------------
    # 0) graph comparison on all latest experiments together
    # ------------------------------------------------------------------
    all_union_key = "all_union"
    all_union_subset = make_subset(
        tmp_base=tmp_base,
        key=all_union_key,
        items=latest,
        logger=logger,
        dry_run=dry_run,
    )

    graph_rep = dict(base_params)
    syntax_progress_key = artifact_progress_key(all_union_key, "syntax")
    if syntax_progress_key in done_evals:
        logger.info("Skipping already completed evaluation: %s", syntax_progress_key)
    else:
        logger.info(
            "Starting syntax check on all latest experiments together: %s experiments",
            len(latest),
        )
        run_eval_once(
            logger=logger,
            dry_run=dry_run,
            run_type=f"batch/syntax/{all_union_key}",
            experiments_location=all_union_subset,
            base_params=graph_rep,
            syntax_check=True,
            graph_comparison=False,
            graph_masking=False,
            semantic_evaluation=False,
            embedding_matrix=False,
            text_code_embedding_similarity=False,
        )

        mark_done(
            tmp_base=tmp_base,
            done_evals=done_evals,
            key=syntax_progress_key,
            logger=logger,
            dry_run=dry_run,
        )
        completed_now += 1
        logger.info("Completed %d/%d runs in this launch", completed_now, total_remaining_at_start)


    graph_comparison_progress_key = artifact_progress_key(all_union_key, "graph_comparison_masked")
    logger.info("Graph comparison progress key: %s", graph_comparison_progress_key)
    logger.info(
        "Will save graph comparison results under folder: %s",
        f"batch/graph_comparison_masked/{all_union_key}",
    )

    if graph_comparison_progress_key in done_evals:
        logger.info("Skipping already completed evaluation: %s", graph_comparison_progress_key)
    else:
        logger.info(
            "Starting graph comparison on all latest experiments together: %s experiments",
            len(latest),
        )
        run_eval_once(
            logger=logger,
            dry_run=dry_run,
            run_type=f"batch/graph_comparison_masked/{all_union_key}",
            experiments_location=all_union_subset,
            base_params=graph_rep,
            syntax_check=False,
            graph_comparison=True,
            graph_masking=True,
            semantic_evaluation=False,
            embedding_matrix=False,
            text_code_embedding_similarity=False,
        )

        mark_done(
            tmp_base=tmp_base,
            done_evals=done_evals,
            key=graph_comparison_progress_key,
            logger=logger,
            dry_run=dry_run,
        )
        completed_now += 1
        logger.info("Completed %d/%d runs in this launch", completed_now, total_remaining_at_start)

    # ------------------------------------------------------------------
    # 1) self semantic evaluation loops, subset by subset
    # ------------------------------------------------------------------
    for model_host, judge_key in self_semantic_judges.items():
        host_groups = {
            key: items
            for key, items in groups.items()
            if items and items[0].job.params.get("LLM.model_host") == model_host
        }

        if not host_groups:
            logger.info("No subsets found for self semantic judge: %s", judge_key)
            continue

        logger.info(
            "Starting self semantic evaluation for %s on %d subsets",
            judge_key,
            len(host_groups),
        )

        for idx, (key, items) in enumerate(sorted(host_groups.items(), key=lambda kv: kv[0]), start=1):
            logger.info(
                "Starting self semantic subset %d/%d for %s: %s (experiments in subset=%d)",
                idx,
                len(host_groups),
                judge_key,
                key,
                len(items),
            )

            subset = make_subset(
                tmp_base=tmp_base,
                key=key,
                items=items,
                logger=logger,
                dry_run=dry_run,
            )

            rep = build_subset_params(base_params=base_params, items=items)

            # keep original host; each model/provider evaluates only its own subset
            rep["LLM.model_host"] = model_host

            logger.info(
                "Subset %s will use %s as semantic judge (self-eval)",
                key,
                judge_key,
            )

            completed_now = run_semantic_subset(
                logger=logger,
                dry_run=dry_run,
                subset_key=key,
                subset_dir=subset,
                rep=rep,
                done_evals=done_evals,
                tmp_base=tmp_base,
                judge_key=judge_key,
                completed_now=completed_now,
                total_remaining_at_start=total_remaining_at_start,
            )

            remaining_runs = total_runs - len(done_evals)
            logger.info(
                "Finished self semantic subset %d/%d for %s: %s | remaining runs=%d",
                idx,
                len(host_groups),
                judge_key,
                key,
                remaining_runs,
            )

    # ------------------------------------------------------------------
    # 1.5) Gemini semantic evaluation on all subsets
    # ------------------------------------------------------------------
    completed_now = run_gemini_semantic_all_subsets(
        logger=logger,
        dry_run=dry_run,
        latest_runs=latest,
        base_params=base_params,
        done_evals=done_evals,
        tmp_base=tmp_base,
        completed_now=completed_now,
    )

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

        subset = make_subset(
            tmp_base=tmp_base,
            key=key,
            items=items,
            logger=logger,
            dry_run=dry_run,
        )

        rep = build_subset_params(base_params=base_params, items=items)

        completed_now = run_embedding_subset(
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
