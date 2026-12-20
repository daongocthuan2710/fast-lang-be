import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi.concurrency import run_in_threadpool

from fastlang.core.db import now

_hasher = PasswordHasher()
# Checked when there is no real hash, so unknown emails take as long as wrong passwords.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


async def hash_password(password: str) -> str:
    return await run_in_threadpool(_hasher.hash, password)


def _verify(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


async def verify_password(password_hash: str | None, password: str) -> bool:
    return await run_in_threadpool(_verify, password_hash, password)


def new_token() -> tuple[str, bytes]:
    """Return a random token and the hash to store. Only the hash goes in the database."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> bytes:
    # A fast hash is enough here: the token is 256 random bits, so it cannot be guessed.
    return hashlib.sha256(token.encode()).digest()


def sign_jwt(secret: str, audience: str, ttl: timedelta, claims: dict[str, Any]) -> str:
    issued = now()
    payload = {**claims, "aud": audience, "iat": issued, "exp": issued + ttl}
    return jwt.encode(payload, secret, algorithm="HS256")


def read_jwt(secret: str, audience: str, token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience=audience,
            options={"require": ["exp", "aud"]},
        )
    except jwt.InvalidTokenError:
        return None


def sign_access_token(
    secret: str, ttl: timedelta, user_id: uuid.UUID, session_id: uuid.UUID
) -> str:
    return sign_jwt(secret, "access", ttl, {"sub": str(user_id), "sid": str(session_id)})
