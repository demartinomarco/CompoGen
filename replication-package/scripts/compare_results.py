#!/usr/bin/env python3
"""Compare two directories of result files (CSV, JSON) with a numeric tolerance.

Used by the Level 1 reproduction to check the recomputed paper outputs against the ones
shipped in results.tar.gz. Numbers are compared with a relative/absolute tolerance, because
re-running the analysis on another machine or library version changes the last digits of
floating-point results (e.g. 0.16105144855144857 vs 0.1610514485514485). Other files (PDF
figures) are only checked for existence.

Usage: compare_results.py EXPECTED_DIR ACTUAL_DIR [--rtol 1e-6] [--atol 1e-9]
Exit status 0 if every file matches, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd


def compare_values(a, b, rtol: float, atol: float) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if math.isnan(a) and math.isnan(b):
            return True
        return math.isclose(a, b, rel_tol=rtol, abs_tol=atol)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(compare_values(a[k], b[k], rtol, atol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(compare_values(x, y, rtol, atol) for x, y in zip(a, b))
    return a == b


def compare_csv(expected: Path, actual: Path, rtol: float, atol: float) -> str | None:
    e = pd.read_csv(expected, low_memory=False)
    a = pd.read_csv(actual, low_memory=False)
    if list(e.columns) != list(a.columns):
        return f"columns differ: {list(e.columns)} vs {list(a.columns)}"
    if e.shape != a.shape:
        return f"shape differs: {e.shape} vs {a.shape}"
    problems = []
    for column in e.columns:
        x, y = e[column], a[column]
        # mixed columns (e.g. a numeric value column with a few text rows) are compared
        # numerically where both sides parse as numbers, textually elsewhere
        xn = pd.to_numeric(x, errors="coerce").astype("float64")
        yn = pd.to_numeric(y, errors="coerce").astype("float64")
        numeric = xn.notna() & yn.notna()
        close = (xn - yn).abs() <= atol + rtol * yn.abs()
        same_text = (x.astype(str) == y.astype(str)) | (x.isna() & y.isna())
        bad = (numeric & ~close) | (~numeric & ~same_text)
        if bad.any():
            row = int(bad.argmax())
            problems.append(f"column '{column}': {int(bad.sum())} value(s) differ "
                            f"(first at row {row}: {x.iloc[row]!r} vs {y.iloc[row]!r})")
    return "; ".join(problems) or None


def compare_json(expected: Path, actual: Path, rtol: float, atol: float) -> str | None:
    e = json.loads(expected.read_text(encoding="utf-8"))
    a = json.loads(actual.read_text(encoding="utf-8"))
    return None if compare_values(e, a, rtol, atol) else "JSON content differs"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("expected", type=Path)
    parser.add_argument("actual", type=Path)
    parser.add_argument("--rtol", type=float, default=1e-6)
    parser.add_argument("--atol", type=float, default=1e-9)
    args = parser.parse_args()

    failures = 0
    files = sorted(p for p in args.expected.iterdir() if p.is_file())
    for expected in files:
        actual = args.actual / expected.name
        if not actual.exists():
            print(f"MISSING  {expected.name}")
            failures += 1
            continue
        if expected.suffix == ".csv":
            problem = compare_csv(expected, actual, args.rtol, args.atol)
        elif expected.suffix == ".json":
            problem = compare_json(expected, actual, args.rtol, args.atol)
        else:
            print(f"EXISTS   {expected.name}")
            continue
        if problem:
            print(f"DIFFERS  {expected.name}: {problem}")
            failures += 1
        else:
            print(f"OK       {expected.name}")

    print(f"\n{len(files) - failures}/{len(files)} files match "
          f"(rtol={args.rtol:g}, atol={args.atol:g}).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
