"""ICSA artifact check: prompt regression goldens + the paper analysis reproduced from results.tar.gz.

1. Runs the golden tests (prompts with CoT, RAG and agentic mode off are byte-identical to the ICSA ones;
   the judge prompts match the ICSA evaluation).
2. Extracts results.tar.gz into a temporary directory (the working tree's results/ is never touched), runs
   notebooks/icsa2027_analysis.py and icsa2027_human_evaluation.py there as scripts and compares every
   regenerated results/icsa2027/*.csv / *.json with the shipped one (numbers within --tolerance).

Run from backend/ with the project venv (needs the `analysis` group: pip install -r requirements/analysis.txt):

    python script/icsa_check.py [--keep] [--tolerance 1e-9] [--skip-tests]

Exit code 0 when everything matches.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
GOLDEN_TESTS = [
    "tests/prompt_golden_test.py",
    "tests/prompt_builder_test.py",
    "tests/m1_prompt_matrix_test.py",
    "tests/m3_equivalence_test.py",
]
NOTEBOOKS = ["icsa2027_analysis.py", "icsa2027_human_evaluation.py"]


def _same(a: str, b: str, tolerance: float) -> bool:
    if a == b:
        return True
    try:
        x, y = float(a), float(b)
    except ValueError:
        return False
    if math.isnan(x) and math.isnan(y):
        return True
    return abs(x - y) <= tolerance * max(1.0, abs(x), abs(y))


def _flatten(value, prefix=""):
    if isinstance(value, dict):
        items = value.items()
    elif isinstance(value, list):
        items = enumerate(value)
    else:
        return {prefix: value}
    flat = {}
    for key, child in items:
        flat.update(_flatten(child, f"{prefix}/{key}"))
    return flat


def compare_file(new: Path, old: Path, tolerance: float) -> list[str]:
    if new.suffix == ".json":
        a, b = _flatten(json.loads(new.read_text())), _flatten(json.loads(old.read_text()))
        return [k for k in sorted(set(a) | set(b))
                if k not in a or k not in b or not _same(str(a[k]), str(b[k]), tolerance)]
    with new.open(newline="") as fa, old.open(newline="") as fb:
        rows_a, rows_b = list(csv.reader(fa)), list(csv.reader(fb))
    diffs = [f"{len(rows_a)} rows vs {len(rows_b)}"] if len(rows_a) != len(rows_b) else []
    for i, (ra, rb) in enumerate(zip(rows_a, rows_b)):
        if len(ra) != len(rb):
            diffs.append(f"row {i}: {len(ra)} columns vs {len(rb)}")
            continue
        diffs += [f"row {i} col {j}: {u!r} vs {v!r}" for j, (u, v) in enumerate(zip(ra, rb))
                  if not _same(u, v, tolerance)]
    return diffs


def run_goldens() -> bool:
    print("== 1/2 prompt regression goldens", flush=True)
    return subprocess.run([sys.executable, "-m", "pytest", "-q", *GOLDEN_TESTS], cwd=BACKEND).returncode == 0


def run_analysis(tolerance: float, keep: bool) -> bool:
    print("== 2/2 paper analysis on results.tar.gz", flush=True)
    scratch = Path(tempfile.mkdtemp(prefix="compogen-icsa-check-"))
    try:
        with tarfile.open(BACKEND / "results.tar.gz") as archive:
            archive.extractall(scratch, filter="data")
        shipped = scratch / "shipped_icsa2027"
        (scratch / "results" / "icsa2027").rename(shipped)
        (scratch / "notebooks").mkdir()
        for name in NOTEBOOKS:
            shutil.copy2(BACKEND / "notebooks" / name, scratch / "notebooks" / name)
        (scratch / "resources").symlink_to(BACKEND / "resources", target_is_directory=True)
        env = {**os.environ, "MPLBACKEND": "Agg"}
        for name in NOTEBOOKS:
            log = scratch / f"{name}.log"
            with log.open("w") as out:
                code = subprocess.run([sys.executable, name], cwd=scratch / "notebooks", env=env,
                                      stdout=out, stderr=subprocess.STDOUT).returncode
            print(f"   {name}: exit {code}")
            if code:
                print(log.read_text()[-2000:])
                return False
        regenerated = scratch / "results" / "icsa2027"
        names = sorted({p.name for d in (regenerated, shipped) for p in d.iterdir() if p.suffix in (".csv", ".json")})
        failures = 0
        for name in names:
            new, old = regenerated / name, shipped / name
            if not new.exists() or not old.exists():
                print(f"   MISSING {name} (regenerated: {new.exists()}, shipped: {old.exists()})")
                failures += 1
                continue
            diffs = compare_file(new, old, tolerance)
            if diffs:
                failures += 1
                print(f"   DIFF {name}: {len(diffs)} difference(s), e.g. {'; '.join(diffs[:3])}")
        print(f"   {len(names) - failures}/{len(names)} outputs match the shipped results/icsa2027 "
              f"(numbers within {tolerance:g})")
        return failures == 0
    finally:
        if keep:
            print(f"   kept: {scratch}")
        else:
            shutil.rmtree(scratch, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tolerance", type=float, default=1e-9, help="relative tolerance for numbers")
    parser.add_argument("--keep", action="store_true", help="keep the scratch directory")
    parser.add_argument("--skip-tests", action="store_true", help="only the analysis reproduction")
    args = parser.parse_args()
    ok = True
    if not args.skip_tests:
        ok = run_goldens() and ok
    ok = run_analysis(args.tolerance, args.keep) and ok
    print("ICSA artifact check:", "PASSED" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
