from __future__ import annotations

import argparse
import json
from pathlib import Path

from uml_generator.core.uml_generator import run_experiment
from uml_generator.tools._grid_common import (
    RunnerPaths,
    build_jobs,
    load_latest_job_event,
    plan_jobs_into_registry,
    run_jobs,
    select_jobs,
    write_planned_jobs_csv,
    write_status_snapshot_csv,
)
from uml_generator.utils.config import settings


def apply_dynaconf_params(params: dict) -> None:
    for path, value in params.items():
        settings.set(path, value)


def make_execute_job(run_type_prefix: str):
    """
    Returns a function that can execute a Job (used by run_jobs()).
    """

    def execute(job):
        apply_dynaconf_params(job.params)
        settings.set("RUN.job_id", job.job_id)
        settings.set("RUN.run_type", f"{run_type_prefix}/{job.job_id}")
        run_experiment()

    return execute


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", type=str, default="resources/experiment_spec.json")
    ap.add_argument("--only", choices=["all", "pending", "failed"], default=None)
    ap.add_argument("--limit", type=int, default=0, help="0 = no limit")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))

    out_cfg = spec.get("output", {})
    run_type_prefix = out_cfg.get("run_type_prefix", "experiments/by_id")
    paths = RunnerPaths(
        registry_jsonl=Path(out_cfg.get("registry_jsonl", "experiments/registry.jsonl")),
        planned_csv=Path(out_cfg.get("planned_csv", "experiments/planned_jobs.csv")),
        status_csv=Path(out_cfg.get("status_csv", "experiments/jobs_status.csv")),
    )

    jobs = build_jobs(spec)
    latest_by_id = load_latest_job_event(paths.registry_jsonl)

    # Ensure all jobs are planned and write initial status snapshot
    plan_jobs_into_registry(jobs, paths.registry_jsonl, latest_by_id)
    write_status_snapshot_csv(paths.status_csv, latest_by_id)

    selected = select_jobs(jobs, latest_by_id, args.only)
    if args.limit and args.limit > 0:
        selected = selected[: args.limit]

    print(f"Jobs total: {len(jobs)} | selected: {len(selected)}")
    print(f"Registry: {paths.registry_jsonl}")
    print(f"Status snapshot: {paths.status_csv}")

    if args.dry_run:
        # collect all parameter keys used across jobs
        columns = sorted({k for j in jobs for k in j.params.keys()})

        write_planned_jobs_csv(paths.planned_csv, selected, columns=columns)
        print(f"Planned jobs CSV written to: {paths.planned_csv}")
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
