"""Seed the gateway's dataset tables from ``resources/data`` (idempotent; migrates first).

Usage: ``python -m uml_generator.tools.gateway_seed [--root resources/data] [--database-url URL]``
(run from ``backend/``; ``DATASET_ROOT`` overrides the default root).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from uml_generator.env import load_project_env
from uml_generator.gateway import database
from uml_generator.gateway.config import GatewaySettings, normalize_database_url
from uml_generator.gateway.seed import seed_datasets


def main(argv: list[str] | None = None) -> None:
    load_project_env()
    parser = argparse.ArgumentParser(description="Seed datasets, items and diagrams into the gateway database.")
    parser.add_argument("--root", type=Path, default=Path(os.environ.get("DATASET_ROOT") or "resources/data"))
    parser.add_argument("--database-url", help="SQLAlchemy URL (default: DATABASE_URL).")
    parser.add_argument("--no-migrate", action="store_true", help="Don't run the migrations first.")
    args = parser.parse_args(argv)

    settings = GatewaySettings.from_env()
    engine = database.make_engine(normalize_database_url(args.database_url or settings.database_url))
    try:
        if not args.no_migrate:
            database.upgrade(engine)
        with database.make_session_factory(engine).begin() as db:
            result = seed_datasets(db, args.root)
        print(f"Seeded {result.datasets} datasets, {result.items} items, {result.diagrams} diagrams.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
