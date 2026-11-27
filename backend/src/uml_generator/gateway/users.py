"""User accounts, sessions and the admin safety rules."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from uml_generator.domains.contracts.feedback import UserPublic
from uml_generator.gateway import security
from uml_generator.gateway.models import AuthSession, User, utcnow

logger = logging.getLogger(__name__)


class AccountError(Exception):
    """A user/admin action that is not allowed; ``status_code`` is the HTTP status to return."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def to_public(user: User) -> UserPublic:
    return UserPublic(
        id=user.id, username=user.username, is_admin=user.is_admin, is_authorized=user.is_authorized,
        created_at=user.created_at, last_login=user.last_login,
    )


def get_by_username(db: Session, username: str) -> User | None:
    return db.scalar(select(User).where(User.username == security.normalize_username(username)))


def count_effective_admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.is_admin, User.is_authorized)) or 0


def create_user(db: Session, username: str, password: str, *, is_admin: bool = False,
                is_authorized: bool = False) -> User:
    name = security.normalize_username(username)
    if not security.valid_username(name):
        raise AccountError(422, "Usernames have 3-64 characters: lower-case letters, digits, '.', '_' or '-', "
                                "starting with a letter or digit.")
    if get_by_username(db, name) is not None:
        raise AccountError(409, "This username is already taken.")
    user = User(username=name, password_hash=security.hash_password(password), is_admin=is_admin,
                is_authorized=is_authorized or is_admin)
    db.add(user)
    db.flush()
    return user


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = get_by_username(db, username)
    if not security.verify_password(user.password_hash if user else None, password):
        return None
    assert user is not None
    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)
    return user


def set_password(db: Session, user: User, new_password: str, *, keep_session_id: str | None = None) -> None:
    """Change the password and end the user's other sessions."""
    user.password_hash = security.hash_password(new_password)
    query = delete(AuthSession).where(AuthSession.user_id == user.id)
    if keep_session_id is not None:
        query = query.where(AuthSession.id != keep_session_id)
    db.execute(query)


def ensure_default_admin(db: Session, username: str | None, password: str | None) -> User | None:
    """Create the default admin from ``ADMIN_USERNAME`` / ``ADMIN_PASSWORD`` if no admin exists.

    If a user with that name exists it is promoted (password unchanged). Returns the created/promoted user.
    """
    if not username or not password:
        return None
    if count_effective_admins(db) > 0:
        return None
    existing = get_by_username(db, username)
    if existing is not None:
        existing.is_admin = True
        existing.is_authorized = True
        logger.info("Promoted the existing user %r to default admin.", existing.username)
        return existing
    user = create_user(db, username, password, is_admin=True, is_authorized=True)
    logger.info("Created the default admin %r.", user.username)
    return user


# --- sessions ---------------------------------------------------------------------------------------


def create_session(db: Session, user: User, *, ttl: timedelta, secret: str | None,
                   user_agent: str | None = None) -> tuple[str, AuthSession]:
    token = security.new_session_token()
    now = utcnow()
    session = AuthSession(token_hash=security.hash_session_token(token, secret), user_id=user.id,
                          created_at=now, last_seen_at=now, expires_at=now + ttl,
                          user_agent=(user_agent or "")[:255] or None)
    db.add(session)
    user.last_login = now
    db.flush()
    return token, session


def resolve_session(db: Session, token: str, *, ttl: timedelta, secret: str | None) -> AuthSession | None:
    """The live session for ``token`` (expired ones are deleted); extends the expiry (sliding)."""
    session = db.scalar(select(AuthSession).where(
        AuthSession.token_hash == security.hash_session_token(token, secret)))
    if session is None:
        return None
    now = utcnow()
    if session.expires_at <= now:
        db.delete(session)
        return None
    # Extend at most once a minute to avoid a write per request.
    if now - session.last_seen_at > timedelta(minutes=1):
        session.last_seen_at = now
        session.expires_at = now + ttl
    return session


def purge_expired_sessions(db: Session, now: datetime | None = None) -> int:
    result = db.execute(delete(AuthSession).where(AuthSession.expires_at <= (now or utcnow())))
    return result.rowcount or 0


# --- admin actions ----------------------------------------------------------------------------------


def _would_remove_last_admin(db: Session, target: User) -> bool:
    return target.effective_admin and count_effective_admins(db) <= 1


def update_user(db: Session, actor: User, target: User, *, is_authorized: bool | None,
                is_admin: bool | None) -> User:
    """Authorize/revoke and make/unmake admin, refusing self-lockout and removing the last admin."""
    if is_admin and is_authorized is False:
        raise AccountError(422, "An admin must be authorized.")
    removes_rights = is_admin is False or is_authorized is False
    if removes_rights and target.effective_admin:
        if target.id == actor.id:
            raise AccountError(409, "Admins cannot revoke their own admin rights or authorization.")
        if _would_remove_last_admin(db, target):
            raise AccountError(409, "This is the last admin: make another user admin first.")
    if is_admin is not None:
        target.is_admin = is_admin
    if is_authorized is not None:
        target.is_authorized = is_authorized
    if is_admin:
        target.is_authorized = True
    db.flush()
    return target


def delete_user(db: Session, actor: User, target: User) -> None:
    if target.id == actor.id:
        raise AccountError(409, "Admins cannot delete their own account.")
    if _would_remove_last_admin(db, target):
        raise AccountError(409, "This is the last admin: make another user admin first.")
    db.delete(target)
    db.flush()
