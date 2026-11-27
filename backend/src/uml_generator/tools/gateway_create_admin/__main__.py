"""Create an admin, or promote / reset an existing user to admin.

Usage: ``python -m uml_generator.tools.gateway_create_admin --username NAME [--password-stdin]``

Without ``--password-stdin`` the password is prompted (not echoed). It is never printed or logged.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from uml_generator.env import load_project_env
from uml_generator.gateway import database, users
from uml_generator.gateway.config import GatewaySettings, normalize_database_url


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create or promote an admin user.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password-stdin", action="store_true", help="Read the password from stdin.")
    parser.add_argument("--reset-password", action="store_true",
                        help="Also set the password when the user exists.")
    parser.add_argument("--database-url", help="SQLAlchemy URL (default: DATABASE_URL).")
    args = parser.parse_args(argv)

    load_project_env()
    password = sys.stdin.readline().rstrip("\n") if args.password_stdin else getpass.getpass("Password: ")
    if len(password) < 8:
        parser.error("The password needs at least 8 characters.")

    settings = GatewaySettings.from_env()
    engine = database.make_engine(normalize_database_url(args.database_url or settings.database_url))
    try:
        database.upgrade(engine)
        with database.make_session_factory(engine).begin() as db:
            user = users.get_by_username(db, args.username)
            if user is None:
                user = users.create_user(db, args.username, password, is_admin=True, is_authorized=True)
                print(f"Created admin {user.username!r}.")
            else:
                user.is_admin = user.is_authorized = True
                if args.reset_password:
                    users.set_password(db, user, password)
                print(f"Promoted {user.username!r} to admin.")
    except users.AccountError as exc:
        parser.error(exc.detail)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
