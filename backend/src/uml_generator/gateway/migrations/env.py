"""Alembic environment of the gateway database.

Used programmatically (``gateway.database.upgrade``, ``python -m uml_generator.tools.gateway_migrate``):
the caller passes an open connection in ``config.attributes["connection"]`` or the URL in
``sqlalchemy.url``; ``DATABASE_URL`` is the fallback.
"""
from __future__ import annotations

from alembic import context

from uml_generator.gateway.models import Base

target_metadata = Base.metadata
config = context.config


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    from uml_generator.env import load_project_env
    from uml_generator.gateway.config import GatewaySettings

    load_project_env()
    return GatewaySettings.from_env().database_url


def _configure(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()
        return

    from uml_generator.gateway.database import make_engine

    engine = make_engine(_url())
    try:
        with engine.begin() as connection:
            _configure(connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
