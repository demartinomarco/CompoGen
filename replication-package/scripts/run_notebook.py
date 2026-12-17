#!/usr/bin/env python3
"""Execute the code cells of a Jupyter notebook (.ipynb) or a percent-format script (.py)
without Jupyter.

Runs the cells in order in one namespace, from the notebook's own directory (the analysis
notebooks use paths relative to it, e.g. ../results). IPython magics and shell escapes are
skipped. Figures are rendered with the non-interactive Agg backend.

--stop-at HEADING stops before the first markdown cell whose text starts with HEADING (e.g. to
run only the CPU part of a notebook).

Usage: run_notebook.py NOTEBOOK [--cwd DIR] [--stop-at HEADING]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def code_cells(path: Path, stop_at: str | None = None) -> list[str]:
    if path.suffix == ".ipynb":
        notebook = json.loads(path.read_text(encoding="utf-8"))
        cells = []
        for cell in notebook["cells"]:
            source = "".join(cell["source"])
            if stop_at and cell["cell_type"] == "markdown" and source.lstrip("# ").startswith(stop_at):
                break
            if cell["cell_type"] == "code":
                cells.append(source)
        return cells
    # percent-format script: the whole file is valid Python
    return [path.read_text(encoding="utf-8")]


def strip_magics(source: str) -> str:
    return "\n".join(
        "" if line.lstrip().startswith(("%", "!")) else line for line in source.splitlines()
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("notebook", type=Path)
    parser.add_argument("--cwd", type=Path, default=None,
                        help="Working directory (default: the notebook's directory).")
    parser.add_argument("--stop-at", metavar="HEADING",
                        help="Stop before the first markdown cell starting with HEADING (.ipynb only).")
    args = parser.parse_args()

    notebook = args.notebook.resolve()
    os.environ.setdefault("MPLBACKEND", "Agg")
    os.chdir(args.cwd.resolve() if args.cwd else notebook.parent)
    sys.path.insert(0, os.getcwd())

    namespace: dict = {"__name__": "__main__", "display": print}
    cells = code_cells(notebook, args.stop_at)
    start = time.time()
    for index, source in enumerate(cells):
        try:
            exec(compile(strip_magics(source), f"{notebook.name}[cell {index}]", "exec"), namespace)
        except Exception:
            print(f"\n{notebook.name}: cell {index} failed", file=sys.stderr)
            raise
    print(f"{notebook.name}: {len(cells)} cell(s) executed in {time.time() - start:.1f} s")


if __name__ == "__main__":
    main()
