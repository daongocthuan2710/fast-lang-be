"""Queries for the auth tables. Nothing here commits; the service decides when to."""

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fastlang.core.db import now
from fastlang.modules.auth.models import (
    AuthSession,
    OAuthIdentity,
    PasswordResetToken,
    RefreshToken,
    User,
)


async def password_hash_for(db: AsyncSession, email: str) -> str | None:
    return await db.scalar(select(User.password_hash).where(User.email == email))


async def lock_user_by_email(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(select(User).where(User.email == email).with_for_update())


async def lock_user(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.scalar(select(User).where(User.id == user_id).with_for_update())


async def user_with_live_session(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> User | None:
    return await db.scalar(
        select(User)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(
            User.id == user_id,
            AuthSession.id == session_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now(),
        )
    )


async def user_by_google_subject(db: AsyncSession, subject: str) -> User | None:
    return await db.scalar(
        select(User)
        .join(OAuthIdentity, OAuthIdentity.user_id == User.id)
        .where(OAuthIdentity.provider == "google", OAuthIdentity.subject == subject)
    )


async def has_google_identity(db: AsyncSession, user_id: uuid.UUID) -> bool:
    identity_id = await db.scalar(
        select(OAuthIdentity.id).where(
            OAuthIdentity.user_id == user_id, OAuthIdentity.provider == "google"
        )
    )
    return identity_id is not None


async def lock_refresh_token(
    db: AsyncSession, token_hash: bytes
) -> tuple[RefreshToken, AuthSession, User] | None:
    # The row lock makes two requests with the same token run one after the other.
    row = (
        await db.execute(
            select(RefreshToken, AuthSession, User)
            .join(AuthSession, AuthSession.id == RefreshToken.session_id)
            .join(User, User.id == AuthSession.user_id)
            .where(RefreshToken.token_hash == token_hash)
            .with_for_update(of=[RefreshToken, AuthSession])
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1], row[2])


async def revoke_session_of_token(db: AsyncSession, token_hash: bytes, reason: str) -> None:
    session_id = (
        select(RefreshToken.session_id)
        .where(RefreshToken.token_hash == token_hash)
        .scalar_subquery()
    )
    await db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now(), revoked_reason=reason)
    )


async def revoke_all_sessions(db: AsyncSession, user_id: uuid.UUID, reason: str) -> None:
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now(), revoked_reason=reason)
    )


async def reset_token_of(db: AsyncSession, user_id: uuid.UUID) -> PasswordResetToken | None:
    return await db.get(PasswordResetToken, user_id)


async def user_id_for_reset_token(db: AsyncSession, token_hash: bytes) -> uuid.UUID | None:
    return await db.scalar(
        select(PasswordResetToken.user_id).where(
            PasswordResetToken.token_hash == token_hash, PasswordResetToken.expires_at > now()
        )
    )


async def claim_reset_token(db: AsyncSession, token_hash: bytes) -> bool:
    """DELETE ... RETURNING means only one request can ever use a token."""
    claimed = await db.scalar(
        delete(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash, PasswordResetToken.expires_at > now())
        .returning(PasswordResetToken.user_id)
    )
    return claimed is not None


async def delete_reset_token(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user_id))
