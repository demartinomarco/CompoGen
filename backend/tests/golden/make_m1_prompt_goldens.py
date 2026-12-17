"""Regenerates the M1 prompt-matrix goldens in tests/golden/prompts_m1/ (PLAN §3.4).

Run from `backend/`:

    PYTHONPATH=src python tests/golden/make_m1_prompt_goldens.py

Review the diff by hand before committing: these files are the reference for the M1 prompt layouts.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from m1_prompt_support import GOLDEN_DIR, M1_CASES, render  # noqa: E402


def main() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for case in M1_CASES:
        case.golden_path.write_text(render(case), encoding="utf-8")
    print(f"Wrote {len(M1_CASES)} golden prompts to {GOLDEN_DIR}")


if __name__ == "__main__":
    main()
