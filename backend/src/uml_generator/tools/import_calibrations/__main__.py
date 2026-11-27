"""Checks the calibration registry shipped as package data (idempotent; safe to run on every start-up).

The calibration sets (ICSA ``st-hf`` and the M3 ``llamacpp-gguf`` recalibrations) and the expert heuristic
medians ship inside the package (``uml_generator/data/calibration_*.json``,
``heuristics_expert_medians.json``), so the evaluation service needs no import step: this tool only loads
and lists them, and fails if none is found. To rebuild the ICSA sets from ``results/`` use
``python -m uml_generator.tools.import_icsa_calibrations``; to recalibrate a remote model use
``python -m uml_generator.tools.run_remote_calibration``.
"""
from __future__ import annotations

import sys

from uml_generator.domains.contracts.evaluation import load_calibration_sets


def main() -> None:
    """Runs the tool."""
    sets = load_calibration_sets()
    if not sets:
        print("No calibration sets found in the package data.", file=sys.stderr)
        raise SystemExit(1)
    for calibration in sets:
        backend = calibration.backend.value if calibration.backend else "-"
        print(f"{calibration.id} (backend {backend}, version {calibration.version}): "
              f"{len(calibration.entries)} entries, metrics {[m.value for m in calibration.metrics]}")


if __name__ == "__main__":
    main()
