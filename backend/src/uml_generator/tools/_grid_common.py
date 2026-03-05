from __future__ import annotations

import csv
import hashlib
import itertools
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

# -----------------------------
# JSON utilities
# -----------------------------


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def make_job_id(params: Dict[str, Any]) -> str:
    # Full hash (stable). If you prefer short IDs, slice like [:16].
    return hashlib.sha1(canonical_json(params).encode("utf-8")).hexdigest()


# -----------------------------
# JSONL registry helpers
# -----------------------------


def append_jsonl(path: Path, obj: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def load_latest_job_event(registry_path: Path) -> Dict[str, Dict[str, Any]]:
    """
    Reads a JSONL registry and returns the latest record per job_id.
    """
    latest: Dict[str, Dict[str, Any]] = {}
    if not registry_path.exists():
        return latest

    with registry_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            job_id = rec.get("job_id")
            if job_id:
                latest[job_id] = rec
    return latest


# -----------------------------
# Job state derivation (single source of truth)
# -----------------------------


def derive_job_state(latest_event: Optional[Dict[str, Any]]) -> str:
    """
    Convert the latest JSONL event for a job into a single derived state.

    States:
      - PENDING
      - RUNNING
      - SUCCEEDED
      - FAILED
    """
    if not latest_event:
        return "PENDING"

    ev = latest_event.get("event")
    if ev == "job_planned":
        return "PENDING"
    if ev == "job_started":
        return "RUNNING"
    if ev == "job_succeeded":
        return "SUCCEEDED"
    if ev == "job_failed":
        return "FAILED"

    return "PENDING"


def should_run_job(state: str, mode: str) -> bool:
    """
    mode:
      - "all": run everything
      - "pending": run PENDING and RUNNING (RUNNING is considered resumable)
      - "failed": run FAILED
      - "default": run PENDING + RUNNING + FAILED (skip SUCCEEDED)
    """
    if mode == "all":
        return True
    if mode == "failed":
        return state == "FAILED"
    if mode == "pending":
        return state in {"PENDING", "RUNNING"}
    if mode == "default":
        return state in {"PENDING", "RUNNING", "FAILED"}
    raise ValueError(f"Unknown mode: {mode}")


# -----------------------------
# CSV snapshots
# -----------------------------


def _ts_to_iso(ts: Optional[float]) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def write_status_snapshot_csv(
    status_csv_path: Path,
    latest_by_id: Dict[str, Dict[str, Any]],
) -> None:
    """
    Writes one row per job_id with the latest known event and derived state.
    """
    status_csv_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "job_id",
        "state",
        "last_event",
        "last_ts_iso",
        "error",
        "params_json",
    ]

    rows = []
    for job_id, rec in latest_by_id.items():
        rows.append(
            {
                "job_id": job_id,
                "state": derive_job_state(rec),
                "last_event": rec.get("event", ""),
                "last_ts_iso": _ts_to_iso(rec.get("ts")),
                "error": rec.get("error", ""),
                "params_json": json.dumps(rec.get("params", {}), ensure_ascii=False, sort_keys=True),
            }
        )

    rows.sort(key=lambda r: r["job_id"])

    with status_csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def write_planned_jobs_csv(planned_csv_path: Path, jobs: List["Job"], *, columns: List[str]) -> None:
    planned_csv_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = ["job_id"] + columns + ["params_json"]

    with planned_csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for j in jobs:
            row: Dict[str, Any] = {
                "job_id": j.job_id,
                "params_json": json.dumps(j.params, ensure_ascii=False, sort_keys=True),
            }
            for k in columns:
                v = j.params.get(k, "")
                if isinstance(v, (dict, list, tuple)):
                    row[k] = json.dumps(v, ensure_ascii=False, sort_keys=True)
                else:
                    row[k] = v
            w.writerow(row)


# -----------------------------
# Spec parsing + expansion
# -----------------------------


def product_grid(grid: Dict[str, List[Any]]) -> Iterable[Dict[str, Any]]:
    keys = list(grid.keys())
    values_lists = [grid[k] for k in keys]
    for combo in itertools.product(*values_lists):
        yield dict(zip(keys, combo))


def apply_exclusions(params: Dict[str, Any], exclusions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Exclusions are key-based, not value-based:
      - if params matches "when", remove keys listed in "forbid"
    """
    out = dict(params)
    for rule in exclusions or []:
        when = rule.get("when", {})
        forbid = rule.get("forbid", [])

        match = True
        for k, allowed_vals in when.items():
            if k not in out:
                match = False
                break
            if isinstance(allowed_vals, list):
                if out[k] not in allowed_vals:
                    match = False
                    break
            else:
                if out[k] != allowed_vals:
                    match = False
                    break

        if match:
            for k in forbid:
                out.pop(k, None)

    return out


@dataclass(frozen=True)
class Job:
    job_id: str
    params: Dict[str, Any]
    # Optional: which grid block created it (useful for debugging)
    grid_name: str = ""


def build_jobs(spec: Dict[str, Any]) -> List[Job]:
    """
    Supports:
      - spec["grids"] = [ {name, defaults, grid}, ... ]   (recommended)
      - spec["grid"]  = {...}                             (legacy single grid)
    """
    global_defaults = spec.get("defaults", {})
    exclusions = spec.get("exclusions", [])

    def build_from_one_grid(grid_name: str, defaults: Dict[str, Any], grid: Dict[str, List[Any]]) -> List[Job]:
        out: List[Job] = []
        for combo in product_grid(grid):
            params = dict(defaults)
            params.update(combo)
            params = apply_exclusions(params, exclusions)
            job_id = make_job_id(params)
            out.append(Job(job_id=job_id, params=params, grid_name=grid_name))
        return out

    jobs: List[Job] = []

    if "grids" in spec:
        for block in spec["grids"]:
            grid_name = block.get("name", "")
            block_defaults = dict(global_defaults)
            block_defaults.update(block.get("defaults", {}))
            block_grid = block.get("grid", {})
            jobs.extend(build_from_one_grid(grid_name, block_defaults, block_grid))
    else:
        # Backwards-compatible single grid
        jobs.extend(build_from_one_grid("", dict(global_defaults), spec.get("grid", {})))

    # Dedupe by job_id (last wins)
    uniq: Dict[str, Job] = {}
    for j in jobs:
        uniq[j.job_id] = j
    return list(uniq.values())


# -----------------------------
# Orchestrator
# -----------------------------


@dataclass(frozen=True)
class RunnerPaths:
    registry_jsonl: Path
    planned_csv: Path
    status_csv: Path


def plan_jobs_into_registry(
    jobs: List[Job],
    registry_path: Path,
    latest_by_id: Dict[str, Dict[str, Any]],
) -> None:
    """
    Adds job_planned events for jobs not yet present in the registry.
    Updates latest_by_id in-memory.
    """
    for job in jobs:
        if job.job_id not in latest_by_id:
            planned = {
                "ts": time.time(),
                "event": "job_planned",
                "job_id": job.job_id,
                "params": job.params,
            }
            append_jsonl(registry_path, planned)
            latest_by_id[job.job_id] = planned


def select_jobs(
    jobs: List[Job],
    latest_by_id: Dict[str, Dict[str, Any]],
    only: Optional[str],
) -> List[Job]:
    """
    only:
      - None => "default" (PENDING+RUNNING+FAILED)
      - "all" | "pending" | "failed"
    """
    mode = "default" if only is None else only

    selected: List[Job] = []
    for job in jobs:
        state = derive_job_state(latest_by_id.get(job.job_id))
        if should_run_job(state, mode):
            selected.append(job)
    return selected


def run_jobs(
    jobs: List[Job],
    *,
    registry_path: Path,
    status_csv_path: Path,
    latest_by_id: Dict[str, Dict[str, Any]],
    execute_job: Callable[[Job], None],
) -> int:
    """
    Runs jobs sequentially. Records events + updates status snapshot after each transition.
    Returns number of failures.
    """
    failures = 0

    for idx, job in enumerate(jobs, start=1):
        print(f"[{idx}/{len(jobs)}] job_id={job.job_id} grid={job.grid_name}")

        started = {"ts": time.time(), "event": "job_started", "job_id": job.job_id, "params": job.params}
        append_jsonl(registry_path, started)
        latest_by_id[job.job_id] = started
        write_status_snapshot_csv(status_csv_path, latest_by_id)

        try:
            execute_job(job)
        except SystemExit as e:
            ok = int(getattr(e, "code", 1) or 1) == 0
            if ok:
                succeeded = {"ts": time.time(), "event": "job_succeeded", "job_id": job.job_id}
                append_jsonl(registry_path, succeeded)
                latest_by_id[job.job_id] = succeeded
                write_status_snapshot_csv(status_csv_path, latest_by_id)
            else:
                failures += 1
                failed = {
                    "ts": time.time(),
                    "event": "job_failed",
                    "job_id": job.job_id,
                    "error": f"SystemExit({getattr(e, 'code', None)})",
                    "params": job.params,
                }
                append_jsonl(registry_path, failed)
                latest_by_id[job.job_id] = failed
                write_status_snapshot_csv(status_csv_path, latest_by_id)
            continue
        except Exception as e:
            failures += 1
            failed = {
                "ts": time.time(),
                "event": "job_failed",
                "job_id": job.job_id,
                "error": repr(e),
                "params": job.params,
            }
            print(f"Job failed with error: {e}")
            append_jsonl(registry_path, failed)
            latest_by_id[job.job_id] = failed
            write_status_snapshot_csv(status_csv_path, latest_by_id)
            continue
        else:
            succeeded = {"ts": time.time(), "event": "job_succeeded", "job_id": job.job_id}
            append_jsonl(registry_path, succeeded)
            latest_by_id[job.job_id] = succeeded
            write_status_snapshot_csv(status_csv_path, latest_by_id)

    return failures
