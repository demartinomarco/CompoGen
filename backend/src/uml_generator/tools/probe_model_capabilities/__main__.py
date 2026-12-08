"""Probe the capabilities and limits of the models the llama.cpp endpoint serves, and write the
verified results back into the ``models.json`` overlay.

Command-line face of :mod:`uml_generator.domains.capability_probe` (the API runs the same probe in a
background thread at startup when ``COMPOGEN_MODEL_PROBE=on``). Use it to update the overlay on
purpose -- and commit the result.

Run from ``backend/`` (the project ``.env`` is loaded automatically):

    uml-probe-models --dry-run                  # probe the models with missing information, report only
    uml-probe-models --models qwen4-35b-a3b     # force specific ids (ignores verified/cooldown)
    uml-probe-models --all                      # re-probe every local model, verified ones included

Warning: probing loads models into VRAM one at a time (llama-swap evicts the loaded one), so run it
while the endpoint is idle. Models that cannot load (VRAM busy) are recorded as ``load_failed`` and
retried at most once a day by the automatic runs.
"""

from __future__ import annotations

import argparse
import sys

from uml_generator.domains import capability_probe
from uml_generator.env import load_project_env


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="uml-probe-models",
        description="Probe model capabilities and limits against the live endpoint and update models.json.",
        epilog="Probing loads models into VRAM one at a time; run it while the endpoint is idle.",
    )
    parser.add_argument("--models", metavar="IDS",
                        help="comma-separated model ids to probe (forced: ignores the verified flag "
                             "and the failed-probe cooldown)")
    parser.add_argument("--all", action="store_true",
                        help="probe every local model, verified ones included (the failed-probe "
                             "cooldown still applies; use --models to force those)")
    parser.add_argument("--dry-run", action="store_true",
                        help="probe and report, but do not write models.json")
    parser.add_argument("--path", metavar="FILE",
                        help="overlay file to update (default: the configured models.json)")
    parser.add_argument("--timeout", type=float, default=capability_probe.PROBE_TIMEOUT_SECONDS,
                        metavar="SECONDS",
                        help="per-request timeout (default: %(default)s; the first request of a model "
                             "includes its load)")
    args = parser.parse_args(argv)

    load_project_env()
    only = [model.strip() for model in args.models.split(",") if model.strip()] if args.models else None
    report = capability_probe.probe_and_update(
        mode=capability_probe.PROBE_MODE_ALL if args.all else None,
        only=only,
        dry_run=args.dry_run,
        path=args.path,
        timeout=args.timeout,
    )

    if report.error:
        print(f"error: {report.error}", file=sys.stderr)
    for model, reason in report.skipped:
        print(f"skip         {model}: {reason}")
    for result in report.results:
        print(f"{result.status.value:<12} {result.model}")
        if result.served_by:
            print(f"             served by {result.served_by}")
        if result.error:
            print(f"             error: {result.error}")
        observed = {key: value for key, value in result.observed.items() if value is not None}
        if observed:
            print(f"             {observed}")
    if report.excluded:
        print("excluded (added to discovery.exclude_patterns): " + ", ".join(report.excluded))
    outcome = (
        f"{report.path} updated" if report.written
        else "dry run, nothing written" if args.dry_run
        else "nothing written"
    )
    print(f"{len(report.results)} probed, {len(report.skipped)} skipped; {outcome}")
    return 1 if report.error else 0


if __name__ == "__main__":
    sys.exit(main())
