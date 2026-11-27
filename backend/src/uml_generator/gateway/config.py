"""Gateway settings, read from the environment (the project ``.env`` is loaded by the caller).

| Variable | Default | Meaning |
|---|---|---|
| ``DATABASE_URL`` | ``sqlite:///./compogen-gateway.sqlite3`` | SQLAlchemy URL (``postgresql+psycopg://…`` in production; ``postgresql://`` and ``postgres://`` are mapped to psycopg 3) |
| ``GATEWAY_AUTO_MIGRATE`` | ``1`` | Run ``alembic upgrade head`` when the app first touches the database |
| ``REDIS_URL`` | unset | Rate-limit storage; in-memory (per process) when unset |
| ``RATE_LIMIT_ENABLED`` | ``1`` | Turn rate limiting off with ``0`` |
| ``RATE_LIMIT_ANONYMOUS`` | ``20/minute;200/day`` | Per-IP limit for anonymous and unauthorized users (per route group) |
| ``RATE_LIMIT_USER`` | ``60/minute;2000/day`` | Per-user limit for authorized users (per route group); admins are exempt |
| ``RATE_LIMIT_AUTH`` | ``10/minute`` | Per-IP limit on login and registration |
| ``ADMIN_USERNAME`` / ``ADMIN_PASSWORD`` | unset | Default admin, created on first database use if no admin exists (an existing user with that name is promoted and gets ``ADMIN_PASSWORD``; at least 8 characters) |
| ``ALLOW_REGISTRATION`` | ``1`` | Self-registration (new users wait for authorization) |
| ``SESSION_SECRET`` | unset | HMAC key for the stored session-token hashes (plain SHA-256 when unset) |
| ``SESSION_TTL_HOURS`` | ``168`` | Session lifetime (sliding: extended on use) |
| ``SESSION_COOKIE_NAME`` | ``compogen_session`` | Cookie the API also accepts the token from |
| ``GENERATION_SERVICE_URL`` | ``http://localhost:8001`` | Generation service base URL |
| ``EVALUATION_SERVICE_URL`` | ``http://localhost:8002`` | Evaluation service base URL |
| ``SEARCH_SERVICE_URL`` | ``http://localhost:8003`` | Search service base URL |
| ``GENERATION_TIMEOUT_SECONDS`` | ``600`` | Read timeout for generation (and SSE streams) |
| ``SERVICE_TIMEOUT_SECONDS`` | ``120`` | Read timeout for evaluation and search |
| ``MAX_REQUEST_BYTES`` | ``8388608`` | Largest accepted request body (8 MiB; 413 above) |
| ``DATASET_ROOT`` | ``resources/data`` | Dataset folder used by the seeding CLI |
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_DATABASE_URL = "sqlite:///./compogen-gateway.sqlite3"


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


def _str(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _float(name: str, default: float) -> float:
    value = _str(name)
    return float(value) if value is not None else default


def normalize_database_url(url: str) -> str:
    """Map ``postgres://`` / ``postgresql://`` to the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class GatewaySettings:
    database_url: str = field(default=DEFAULT_DATABASE_URL, repr=False)
    auto_migrate: bool = True
    redis_url: str | None = field(default=None, repr=False)
    rate_limit_enabled: bool = True
    rate_limit_anonymous: str = "20/minute;200/day"
    rate_limit_user: str = "60/minute;2000/day"
    rate_limit_auth: str = "10/minute"
    admin_username: str | None = None
    admin_password: str | None = field(default=None, repr=False)
    allow_registration: bool = True
    session_secret: str | None = field(default=None, repr=False)
    session_ttl_hours: float = 168.0
    session_cookie_name: str = "compogen_session"
    generation_url: str = "http://localhost:8001"
    evaluation_url: str = "http://localhost:8002"
    search_url: str = "http://localhost:8003"
    generation_timeout: float = 600.0
    service_timeout: float = 120.0
    max_request_bytes: int = 8 * 1024 * 1024

    @classmethod
    def from_env(cls) -> "GatewaySettings":
        return cls(
            database_url=normalize_database_url(_str("DATABASE_URL", DEFAULT_DATABASE_URL)),
            auto_migrate=_flag("GATEWAY_AUTO_MIGRATE", True),
            redis_url=_str("REDIS_URL"),
            rate_limit_enabled=_flag("RATE_LIMIT_ENABLED", True),
            rate_limit_anonymous=_str("RATE_LIMIT_ANONYMOUS", cls.rate_limit_anonymous),
            rate_limit_user=_str("RATE_LIMIT_USER", cls.rate_limit_user),
            rate_limit_auth=_str("RATE_LIMIT_AUTH", cls.rate_limit_auth),
            admin_username=_str("ADMIN_USERNAME"),
            admin_password=_str("ADMIN_PASSWORD"),
            allow_registration=_flag("ALLOW_REGISTRATION", True),
            session_secret=_str("SESSION_SECRET"),
            session_ttl_hours=_float("SESSION_TTL_HOURS", cls.session_ttl_hours),
            session_cookie_name=_str("SESSION_COOKIE_NAME", cls.session_cookie_name),
            generation_url=_str("GENERATION_SERVICE_URL", cls.generation_url),
            evaluation_url=_str("EVALUATION_SERVICE_URL", cls.evaluation_url),
            search_url=_str("SEARCH_SERVICE_URL", cls.search_url),
            generation_timeout=_float("GENERATION_TIMEOUT_SECONDS", cls.generation_timeout),
            service_timeout=_float("SERVICE_TIMEOUT_SECONDS", cls.service_timeout),
            max_request_bytes=int(_float("MAX_REQUEST_BYTES", cls.max_request_bytes)),
        )
