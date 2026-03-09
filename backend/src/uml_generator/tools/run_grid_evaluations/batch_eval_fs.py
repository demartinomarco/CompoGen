from __future__ import annotations

import csv
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .batch_eval_types import JobRow, LatestRun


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
            llama_mode = (r.get("LLM.LLAMACPPMODEL.mode") or r.get("LLM.LLamaCPPModel.mode") or params.get("LLM.LLAMACPPMODEL.mode") or params.get("LLM.LLamaCPPModel.mode") or "").strip()
            llama_model_path = (r.get("LLM.LLAMACPPMODEL.model_path") or r.get("LLM.LLamaCPPModel.model_path") or params.get("LLM.LLAMACPPMODEL.model_path") or params.get("LLM.LLamaCPPModel.model_path") or "").strip()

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


def pick_latest_runs(
    jobs: List[JobRow],
    experiments_root: Path,
    *,
    logger: logging.Logger,
) -> List[LatestRun]:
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
