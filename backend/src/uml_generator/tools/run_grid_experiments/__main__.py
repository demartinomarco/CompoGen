from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from uml_generator.core.uml_generator import run_experiment
from uml_generator.utils.config import settings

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
# Job state derivation
# -----------------------------


def derive_job_state(latest_event: Optional[Dict[str, Any]]) -> str:
    """
    Convert the latest JSONL event for a job into a single derived state.

    States:
      - PENDING: not yet run / planned
      - RUNNING: started but not finished (could be resumable if previous run crashed)
      - SUCCEEDED: finished successfully
      - FAILED: finished with failure

    Unknown/legacy events are treated as PENDING so jobs don't get stuck.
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
    Decide whether to run a job based on derived state and --only mode.

    mode:
      - "all": run everything
      - "pending": run PENDING and RUNNING (RUNNING might be from a crashed previous run)
      - "failed": run FAILED
    """
    if mode == "all":
        return True
    if mode == "failed":
        return state == "FAILED"
    if mode == "pending":
        return state in {"PENDING", "RUNNING"}
    raise ValueError(f"Unknown mode: {mode}")


def should_run_default_pending_failed(state: str) -> bool:
    """
    Default behavior when --only is omitted:
      run PENDING + RUNNING (resumable) + FAILED
      skip SUCCEEDED
    """
    return state in {"PENDING", "RUNNING", "FAILED"}


# -----------------------------
# Snapshot status file (latest per job_id)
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


# -----------------------------
# Dry-run planned jobs CSV
# -----------------------------


def write_planned_jobs_csv(planned_csv_path: Path, jobs: List["Job"]) -> None:
    planned_csv_path.parent.mkdir(parents=True, exist_ok=True)

    all_param_keys = set()
    for j in jobs:
        all_param_keys.update(j.params.keys())

    param_cols = sorted(all_param_keys)
    fieldnames = ["job_id"] + param_cols + ["params_json"]

    with planned_csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for j in jobs:
            row: Dict[str, Any] = {
                "job_id": j.job_id,
                "params_json": json.dumps(j.params, ensure_ascii=False, sort_keys=True),
            }
            for k in param_cols:
                v = j.params.get(k, "")
                if isinstance(v, (dict, list, tuple)):
                    row[k] = json.dumps(v, ensure_ascii=False, sort_keys=True)
                else:
                    row[k] = v
            w.writerow(row)


# -----------------------------
# Spec parsing + expansion
# -----------------------------


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def make_job_id(params: Dict[str, Any]) -> str:
    h = hashlib.sha1(canonical_json(params).encode("utf-8")).hexdigest()
    return h


def product_grid(grid: Dict[str, List[Any]]) -> Iterable[Dict[str, Any]]:
    keys = list(grid.keys())
    values_lists = [grid[k] for k in keys]
    for combo in itertools.product(*values_lists):
        yield dict(zip(keys, combo))


def apply_exclusions(params: Dict[str, Any], exclusions: List[Dict[str, Any]]) -> Dict[str, Any]:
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


def build_jobs(spec: Dict[str, Any]) -> List[Job]:
    global_defaults = spec.get("defaults", {})
    exclusions = spec.get("exclusions", [])

    def build_from_one_grid(defaults: Dict[str, Any], grid: Dict[str, List[Any]]) -> List[Job]:
        out: List[Job] = []
        for combo in product_grid(grid):
            params = dict(defaults)
            params.update(combo)
            params = apply_exclusions(params, exclusions)
            job_id = make_job_id(params)
            out.append(Job(job_id=job_id, params=params))
        return out

    jobs: List[Job] = []

    for block in spec["grids"]:
        block_defaults = dict(global_defaults)
        block_defaults.update(block.get("defaults", {}))
        block_grid = block.get("grid", {})
        jobs.extend(build_from_one_grid(block_defaults, block_grid))

    # Optional: dedupe (shouldn’t be needed with grids, but safe)
    uniq: Dict[str, Job] = {}
    for j in jobs:
        uniq[j.job_id] = j
    return list(uniq.values())


# -----------------------------
# Dynaconf application
# -----------------------------


def apply_dynaconf_params(params: Dict[str, Any]) -> None:
    for path, value in params.items():
        settings.set(path, value)


# -----------------------------
# Execution
# -----------------------------


def run_job(
    job: Job,
    run_type_prefix: str,
    registry_path: Path,
    latest_by_id: Dict[str, Dict[str, Any]],
    status_csv_path: Path,
) -> None:
    apply_dynaconf_params(job.params)
    settings.set("RUN.job_id", job.job_id)
    settings.set("RUN.run_type", f"{run_type_prefix}/{job.job_id}")

    started = {
        "ts": time.time(),
        "event": "job_started",
        "job_id": job.job_id,
        "params": job.params,
    }
    append_jsonl(registry_path, started)
    latest_by_id[job.job_id] = started
    write_status_snapshot_csv(status_csv_path, latest_by_id)

    try:
        run_experiment()
    except SystemExit as e:
        ok = int(getattr(e, "code", 1) or 1) == 0
        if ok:
            succeeded = {"ts": time.time(), "event": "job_succeeded", "job_id": job.job_id}
            append_jsonl(registry_path, succeeded)
            latest_by_id[job.job_id] = succeeded
            write_status_snapshot_csv(status_csv_path, latest_by_id)
            return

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
        raise

    except Exception as e:
        failed = {
            "ts": time.time(),
            "event": "job_failed",
            "job_id": job.job_id,
            "error": repr(e),
            "params": job.params,
        }
        append_jsonl(registry_path, failed)
        latest_by_id[job.job_id] = failed
        write_status_snapshot_csv(status_csv_path, latest_by_id)
        raise

    else:
        succeeded = {"ts": time.time(), "event": "job_succeeded", "job_id": job.job_id}
        append_jsonl(registry_path, succeeded)
        latest_by_id[job.job_id] = succeeded
        write_status_snapshot_csv(status_csv_path, latest_by_id)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", type=str, default="resources/experiment_spec.json")
    ap.add_argument(
        "--only",
        choices=["all", "pending", "failed"],
        default=None,
        help="Filter which jobs to run. If omitted, runs pending+failed (and resumable running) jobs.",
    )
    ap.add_argument("--limit", type=int, default=0, help="0 = no limit")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    spec_path = Path(args.spec)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    out_cfg = spec.get("output", {})
    run_type_prefix = out_cfg.get("run_type_prefix", "experiments/by_id")
    registry_path = Path(out_cfg.get("registry_jsonl", "experiments/registry.jsonl"))
    planned_csv_path = Path(out_cfg.get("planned_csv", "experiments/planned_jobs.csv"))
    status_csv_path = Path(out_cfg.get("status_csv", "experiments/jobs_status.csv"))

    jobs = build_jobs(spec)

    # latest event per job_id from existing registry (if any)
    latest_by_id = load_latest_job_event(registry_path)

    # Emit planned events only for jobs that are not in registry yet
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

    # Always write status snapshot (one row per job_id)
    write_status_snapshot_csv(status_csv_path, latest_by_id)

    # Print a small dashboard
    counts = {"PENDING": 0, "RUNNING": 0, "SUCCEEDED": 0, "FAILED": 0}
    for job in jobs:
        counts[derive_job_state(latest_by_id.get(job.job_id))] += 1
    print("States:", counts)

    # Selection
    selected: List[Job] = []
    if args.only is None:
        # default: run pending + failed + running (resumable), skip succeeded
        for job in jobs:
            state = derive_job_state(latest_by_id.get(job.job_id))
            if should_run_default_pending_failed(state):
                selected.append(job)
    else:
        for job in jobs:
            state = derive_job_state(latest_by_id.get(job.job_id))
            if should_run_job(state, args.only):
                selected.append(job)

    if args.limit and args.limit > 0:
        selected = selected[: args.limit]

    print(f"Jobs total: {len(jobs)} | selected: {len(selected)}")
    print(f"Registry: {registry_path}")
    print(f"Status snapshot: {status_csv_path}")

    if args.dry_run:
        write_planned_jobs_csv(planned_csv_path, selected)
        print(f"Planned jobs CSV written to: {planned_csv_path}")
        for j in selected[:10]:
            print(j.job_id, j.params)
        if len(selected) > 10:
            print(f"... ({len(selected) - 10} more)")
        return 0

    failures = 0
    for idx, job in enumerate(selected, start=1):
        print(f"[{idx}/{len(selected)}] job_id={job.job_id}")
        try:
            run_job(
                job,
                run_type_prefix=run_type_prefix,
                registry_path=registry_path,
                latest_by_id=latest_by_id,
                status_csv_path=status_csv_path,
            )
        except Exception:
            failures += 1
            continue

    print(f"Done. failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
