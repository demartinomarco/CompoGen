"""FastAPI dependencies of the gateway: runtime, principal (who is calling), permissions, rate limits.

Authorization matrix:

| Principal | generate / evaluate / search | save generations, evaluations, feedback | admin | rate limit |
|---|---|---|---|---|
| anonymous (no / invalid / expired token) | yes | 401 | 401 | per IP, ``RATE_LIMIT_ANONYMOUS`` |
| pending or revoked user (``is_authorized=false``) | yes | 403 | 403 | per IP, ``RATE_LIMIT_ANONYMOUS`` |
| authorized user | yes | yes (own data only) | 403 | per user, ``RATE_LIMIT_USER`` |
| admin (``is_admin`` and ``is_authorized``) | yes | yes (own data only) | yes | exempt |
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Annotated, Any, Callable

from fastapi import Depends, HTTPException, Request

from uml_generator.env import load_project_env
from uml_generator.gateway import users
from uml_generator.gateway.config import GatewaySettings
from uml_generator.gateway.models import User
from uml_generator.gateway.ratelimit import RateLimitExceeded
from uml_generator.gateway.runtime import Gateway


def ensure_gateway(app: Any) -> Gateway:
    """The app's ``Gateway``, created from the environment (project ``.env``) on first use."""
    gateway = getattr(app.state, "gateway", None)
    if gateway is None:
        load_project_env()
        gateway = Gateway(GatewaySettings.from_env())
        app.state.gateway = gateway
    return gateway


def get_gateway(request: Request) -> Gateway:
    return ensure_gateway(request.app)


GatewayDep = Annotated[Gateway, Depends(get_gateway)]


class PrincipalKind(str, Enum):
    ANONYMOUS = "anonymous"
    PENDING = "pending"
    USER = "user"
    ADMIN = "admin"


@dataclass
class Principal:
    user: User | None
    session_id: str | None
    client_ip: str

    @property
    def kind(self) -> PrincipalKind:
        if self.user is None:
            return PrincipalKind.ANONYMOUS
        if not self.user.is_authorized:
            return PrincipalKind.PENDING
        return PrincipalKind.ADMIN if self.user.is_admin else PrincipalKind.USER

    @property
    def can_save(self) -> bool:
        return self.kind in (PrincipalKind.USER, PrincipalKind.ADMIN)


def bearer_token(request: Request, cookie_name: str) -> str | None:
    """The session token from ``Authorization: Bearer <token>`` (preferred) or the session cookie."""
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    cookie = request.cookies.get(cookie_name)
    return cookie or None


def client_ip(request: Request) -> str:
    """The client address. Behind the BFF/proxy, run uvicorn with ``--proxy-headers`` and
    ``FORWARDED_ALLOW_IPS`` so that this is the end user's address from ``X-Forwarded-For``."""
    return request.client.host if request.client else "unknown"


def get_principal(request: Request, gateway: GatewayDep) -> Principal:
    cached = getattr(request.state, "principal", None)
    if cached is not None:
        return cached
    token = bearer_token(request, gateway.settings.session_cookie_name)
    user = session_id = None
    if token:
        with gateway.session() as db:
            session = users.resolve_session(db, token, ttl=gateway.session_ttl, secret=gateway.settings.session_secret)
            if session is not None:
                user, session_id = session.user, session.id
                request.state.session_expires_at = session.expires_at
    principal = Principal(user=user, session_id=session_id, client_ip=client_ip(request))
    request.state.principal = principal
    return principal


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def require_login(principal: PrincipalDep) -> Principal:
    """Any logged-in user, authorized or not (own password, logout)."""
    if principal.user is None:
        raise HTTPException(401, "Login required.", headers={"WWW-Authenticate": "Bearer"})
    return principal


def require_saver(principal: PrincipalDep) -> Principal:
    """Authorized users and admins: saving generations, evaluations and feedback."""
    require_login(principal)
    if not principal.can_save:
        raise HTTPException(403, "Your account is awaiting authorization by an admin.")
    return principal


def require_admin(principal: PrincipalDep) -> Principal:
    require_login(principal)
    if principal.kind != PrincipalKind.ADMIN:
        raise HTTPException(403, "Admin rights required.")
    return principal


LoggedIn = Annotated[Principal, Depends(require_login)]
Saver = Annotated[Principal, Depends(require_saver)]
Admin = Annotated[Principal, Depends(require_admin)]


def _raise_429(exc: RateLimitExceeded) -> None:
    raise HTTPException(429, f"Rate limit exceeded ({exc.limit}). Retry in {exc.retry_after} s.",
                        headers={"Retry-After": str(exc.retry_after)})


def rate_limited(group: str) -> Callable[..., None]:
    """Dependency: count the request against the caller's limit for ``group``; admins are exempt."""

    def dependency(principal: PrincipalDep, gateway: GatewayDep) -> None:
        settings = gateway.settings
        if principal.kind == PrincipalKind.ADMIN:
            return
        if principal.kind == PrincipalKind.USER:
            assert principal.user is not None
            limits, identifiers = settings.rate_limit_user, ("user", principal.user.id, group)
        else:
            limits, identifiers = settings.rate_limit_anonymous, ("ip", principal.client_ip, group)
        try:
            gateway.limiter.hit(limits, *identifiers)
        except RateLimitExceeded as exc:
            _raise_429(exc)

    dependency.__name__ = f"rate_limit_{group.replace('-', '_')}"
    return dependency


def auth_rate_limited(request: Request, gateway: GatewayDep) -> None:
    """Per-IP limit on login and registration (brute-force protection), applied to everyone."""
    try:
        gateway.limiter.hit(gateway.settings.rate_limit_auth, "ip", client_ip(request), "auth")
    except RateLimitExceeded as exc:
        _raise_429(exc)
