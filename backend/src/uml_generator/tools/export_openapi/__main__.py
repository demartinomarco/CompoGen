"""Export the OpenAPI schema of every service to ``<out>/<service>.openapi.json``.

Usage: ``python -m uml_generator.tools.export_openapi --out <dir> [--services api generation ...]``
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path

SERVICES: tuple[str, ...] = ("api", "generation", "evaluation", "search", "mcp")


def export_openapi(out_dir: Path, services: tuple[str, ...] | list[str] = SERVICES) -> list[Path]:
    """Write one JSON file per service and return the written paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in services:
        app = importlib.import_module(f"uml_generator.services.{name}.app").app
        path = out_dir / f"{name}.openapi.json"
        path.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Export the services' OpenAPI schemas.")
    parser.add_argument("--out", type=Path, required=True, help="Output directory.")
    parser.add_argument("--services", nargs="+", choices=SERVICES, default=list(SERVICES))
    args = parser.parse_args()
    for path in export_openapi(args.out, args.services):
        print(path)


if __name__ == "__main__":
    main()
