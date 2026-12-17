#!/usr/bin/env python3
"""Execute the code cells of a Jupyter notebook (.ipynb) or a percent-format script (.py)
without Jupyter.

Runs the cells in order in one namespace, from the notebook's own directory (the analysis
notebooks use paths relative to it, e.g. ../results). IPython magics and shell escapes are
skipped. Figures are rendered with the non-interactive Agg backend.

Usage: run_notebook.py NOTEBOOK [--cwd DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def code_cells(path: Path) -> list[str]:
    if path.suffix == ".ipynb":
        notebook = json.loads(path.read_text(encoding="utf-8"))
        return ["".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"]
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
    args = parser.parse_args()

    notebook = args.notebook.resolve()
    os.environ.setdefault("MPLBACKEND", "Agg")
    os.chdir(args.cwd.resolve() if args.cwd else notebook.parent)
    sys.path.insert(0, os.getcwd())

    namespace: dict = {"__name__": "__main__", "display": print}
    cells = code_cells(notebook)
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
