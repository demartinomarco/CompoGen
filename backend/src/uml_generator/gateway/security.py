"""Password hashing (argon2id) and opaque session tokens.

Session tokens are 256-bit random strings handed to the client once. The database stores only
``HMAC-SHA256(SESSION_SECRET, token)`` (plain SHA-256 without a secret), so a database dump does not
contain usable tokens. Nothing in this module logs passwords, hashes or tokens.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_HASHER = PasswordHasher()
# Verified when the username does not exist, so a login takes the same time either way.
_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(16))

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,63}$")


def normalize_username(username: str) -> str:
    """Usernames are case-insensitive: stored lower-case and stripped."""
    return username.strip().lower()


def valid_username(username: str) -> bool:
    return bool(USERNAME_RE.fullmatch(username))


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work verification; ``password_hash=None`` verifies against a dummy hash and fails."""
    try:
        return _HASHER.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _HASHER.check_needs_rehash(password_hash)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str, secret: str | None) -> str:
    if secret:
        return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()
    return hashlib.sha256(token.encode()).hexdigest()
