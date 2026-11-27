"""The gateway runtime: settings, database, rate limiter and service clients, created lazily.

Nothing touches the database at import time: the first request that needs it runs the migrations
(``GATEWAY_AUTO_MIGRATE``) and creates the default admin.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from uml_generator.gateway import database, users
from uml_generator.gateway.clients import ServiceClients
from uml_generator.gateway.config import GatewaySettings
from uml_generator.gateway.ratelimit import RateLimiter

logger = logging.getLogger(__name__)


class Gateway:
    def __init__(self, settings: GatewaySettings, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.limiter = RateLimiter(settings.redis_url, enabled=settings.rate_limit_enabled)
        self.clients = ServiceClients(settings, transport=transport)
        self._engine: Engine | None = None
        self._sessions: sessionmaker[Session] | None = None
        self._lock = threading.Lock()

    @property
    def session_ttl(self) -> timedelta:
        return timedelta(hours=self.settings.session_ttl_hours)

    @property
    def engine(self) -> Engine:
        self._ensure_db()
        assert self._engine is not None
        return self._engine

    def _ensure_db(self) -> None:
        if self._sessions is not None:
            return
        with self._lock:
            if self._sessions is not None:
                return
            secret = self.settings.session_secret
            if not secret or secret.lower() in users.PLACEHOLDER_SECRETS:
                logger.warning("SESSION_SECRET is unset or a placeholder: set a random value in production "
                               "(changing it later logs everyone out).")
            engine = database.make_engine(self.settings.database_url)
            if self.settings.auto_migrate:
                database.upgrade(engine)
            factory = database.make_session_factory(engine)
            with factory.begin() as db:
                users.ensure_default_admin(db, self.settings.admin_username, self.settings.admin_password)
            self._engine, self._sessions = engine, factory

    @contextmanager
    def session(self) -> Iterator[Session]:
        """A transaction: committed on success, rolled back on error."""
        self._ensure_db()
        assert self._sessions is not None
        with self._sessions.begin() as db:
            yield db

    async def aclose(self) -> None:
        await self.clients.aclose()
        if self._engine is not None:
            self._engine.dispose()
