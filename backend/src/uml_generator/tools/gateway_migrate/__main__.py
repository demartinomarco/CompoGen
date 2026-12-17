"""Run the gateway database migrations (Alembic) and optionally create the default admin.

Usage: ``python -m uml_generator.tools.gateway_migrate [--revision head] [--database-url URL] [--downgrade REV]``

The URL defaults to ``DATABASE_URL`` (project ``.env``). With ``ADMIN_USERNAME`` / ``ADMIN_PASSWORD`` set
and no admin in the database, the default admin is created after upgrading.
"""
from __future__ import annotations

import argparse
import logging

from uml_generator.env import load_project_env
from uml_generator.gateway import database, users
from uml_generator.gateway.config import GatewaySettings, normalize_database_url


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Migrate the gateway database.")
    parser.add_argument("--database-url", help="SQLAlchemy URL (default: DATABASE_URL).")
    parser.add_argument("--revision", default="head", help="Target revision for upgrade (default: head).")
    parser.add_argument("--downgrade", metavar="REV", help="Downgrade to REV instead of upgrading.")
    parser.add_argument("--no-admin", action="store_true", help="Don't create the default admin.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    load_project_env()
    settings = GatewaySettings.from_env()
    engine = database.make_engine(normalize_database_url(args.database_url or settings.database_url))
    try:
        if args.downgrade:
            database.downgrade(engine, args.downgrade)
        else:
            database.upgrade(engine, args.revision)
            if not args.no_admin:
                with database.make_session_factory(engine).begin() as db:
                    users.ensure_default_admin(db, settings.admin_username, settings.admin_password)
        print(f"Database at revision {database.current_revision(engine)}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
