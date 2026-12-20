"""Sign-in use cases. Each public function is one use case and commits its own work."""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fastlang.core.config import Settings
from fastlang.core.db import now
from fastlang.integrations.mail.base import Mailer
from fastlang.modules.auth import domain, repository, security
from fastlang.modules.auth.domain import GoogleProfile, RefreshOutcome
from fastlang.modules.auth.exceptions import (
    EmailTaken,
    GoogleEmailUnverified,
    InvalidCredentials,
    InvalidResetToken,
    InvalidSession,
    RefreshInProgress,
    UsePassword,
)
from fastlang.modules.auth.models import (
    AuthSession,
    OAuthIdentity,
    PasswordResetToken,
    RefreshToken,
    User,
)

log = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class SignedIn:
    user: User
    session_id: uuid.UUID
    refresh_token: str


def _add_refresh_token(db: AsyncSession, settings: Settings, session: AuthSession) -> str:
    token, token_hash = security.new_token()
    expires_at = domain.refresh_token_expiry(now(), settings.refresh_token_ttl, session.expires_at)
    db.add(RefreshToken(session_id=session.id, token_hash=token_hash, expires_at=expires_at))
    return token


async def _open_session(db: AsyncSession, settings: Settings, user: User) -> SignedIn:
    session = AuthSession(id=uuid.uuid4(), user_id=user.id, expires_at=now() + settings.session_ttl)
    db.add(session)
    await db.flush()
    token = _add_refresh_token(db, settings, session)
    return SignedIn(user, session.id, token)


async def sign_up(db: AsyncSession, settings: Settings, email: str, password: str) -> SignedIn:
    user = User(email=email, password_hash=await security.hash_password(password))
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise EmailTaken from None
    signed_in = await _open_session(db, settings, user)
    await db.commit()
    return signed_in


async def sign_in(db: AsyncSession, settings: Settings, email: str, password: str) -> SignedIn:
    checked_hash = await repository.password_hash_for(db, email)
    await db.commit()  # do not hold a connection while hashing
    if not await security.verify_password(checked_hash, password):
        raise InvalidCredentials
    # If a reset changed the password while we were checking the old one, do not let it in.
    user = await repository.lock_user_by_email(db, email)
    if user is None or user.password_hash != checked_hash:
        raise InvalidCredentials
    signed_in = await _open_session(db, settings, user)
    await db.commit()
    return signed_in


async def refresh(db: AsyncSession, settings: Settings, raw_token: str) -> SignedIn:
    found = await repository.lock_refresh_token(db, security.hash_token(raw_token))
    if found is None:
        raise InvalidSession
    token, session, user = found
    current = now()
    outcome = domain.judge_refresh(
        current=current,
        session_revoked_at=session.revoked_at,
        session_expires_at=session.expires_at,
        token_used_at=token.used_at,
        token_expires_at=token.expires_at,
        reuse_grace=settings.refresh_reuse_grace,
    )
    if outcome is RefreshOutcome.IN_PROGRESS:
        # Give a second tab nothing: its next try sends the new cookie.
        raise RefreshInProgress
    if outcome is RefreshOutcome.REUSED:
        session.revoked_at = current
        session.revoked_reason = "refresh_token_reuse"
        await db.commit()  # must be saved before the error is raised
        raise InvalidSession
    if outcome is RefreshOutcome.INVALID:
        raise InvalidSession
    token.used_at = current
    new_token = _add_refresh_token(db, settings, session)
    await db.commit()
    return SignedIn(user, session.id, new_token)


async def sign_out(db: AsyncSession, raw_token: str) -> None:
    await repository.revoke_session_of_token(db, security.hash_token(raw_token), "sign_out")
    await db.commit()


async def user_for_access_token(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> User | None:
    """Checks the session too, so signing out or resetting a password takes effect at once."""
    return await repository.user_with_live_session(db, user_id, session_id)


async def create_reset_token(db: AsyncSession, settings: Settings, email: str) -> str | None:
    """Returns None if there is no such account, or it was sent a link moments ago."""
    user = await repository.lock_user_by_email(db, email)
    if user is None:
        return None
    existing = await repository.reset_token_of(db, user.id)
    if existing is not None:
        if not domain.can_send_reset_email(
            now(), existing.created_at, settings.reset_email_cooldown
        ):
            return None
        await db.delete(existing)
        await db.flush()
    token, token_hash = security.new_token()
    db.add(
        PasswordResetToken(
            user_id=user.id, token_hash=token_hash, expires_at=now() + settings.reset_token_ttl
        )
    )
    await db.commit()
    return token


async def send_reset_email(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, mailer: Mailer, email: str
) -> None:
    """Runs after the response, so it opens its own session and logs errors, never raises."""
    try:
        async with sessionmaker() as db:
            token = await create_reset_token(db, settings, email)
        if token is not None:
            # After "#" so the token never reaches server logs or Referer headers.
            link = f"{settings.frontend_url}/reset-password#token={token}"
            await mailer.send_password_reset(email, link)
    except Exception:
        log.exception("Could not send a password reset email")


async def reset_password(db: AsyncSession, raw_token: str, new_password: str) -> str:
    """Returns the account's email."""
    token_hash = security.hash_token(raw_token)
    user_id = await repository.user_id_for_reset_token(db, token_hash)
    await db.commit()
    if user_id is None:
        raise InvalidResetToken
    password_hash = await security.hash_password(new_password)
    # Lock the user first, as every other writer does, then claim the token.
    user = await repository.lock_user(db, user_id)
    claimed = await repository.claim_reset_token(db, token_hash)
    if user is None or not claimed:
        raise InvalidResetToken
    user.password_hash = password_hash
    user.email_verified_at = user.email_verified_at or now()  # the link reached their inbox
    await repository.revoke_all_sessions(db, user.id, "password_reset")
    email = user.email
    await db.commit()
    return email


async def sign_in_with_google(
    db: AsyncSession, settings: Settings, profile: GoogleProfile
) -> SignedIn:
    try:
        return await _sign_in_with_google(db, settings, profile)
    except IntegrityError:
        # Two first sign-ins at the same moment. The other one created the account.
        await db.rollback()
        return await _sign_in_with_google(db, settings, profile)


async def _sign_in_with_google(
    db: AsyncSession, settings: Settings, profile: GoogleProfile
) -> SignedIn:
    user = await repository.user_by_google_subject(db, profile.subject)
    if user is None:
        user = await _link_google(db, profile)
    signed_in = await _open_session(db, settings, user)
    await db.commit()
    return signed_in


async def _link_google(db: AsyncSession, profile: GoogleProfile) -> User:
    if not profile.email_verified:
        raise GoogleEmailUnverified
    user = await repository.lock_user_by_email(db, profile.email)
    if user is None:
        user = User(id=uuid.uuid4(), email=profile.email, email_verified_at=now())
        db.add(user)
        await db.flush()
    else:
        has_google = await repository.has_google_identity(db, user.id)
        if not domain.can_link_google(profile, has_google_identity=has_google):
            raise UsePassword
        if user.email_verified_at is None:
            # Nobody proved they own this address when the account was made, so whoever set
            # the password may not be this person. Remove every way in except Google.
            user.password_hash = None
            user.email_verified_at = now()
            await repository.revoke_all_sessions(db, user.id, "google_linked")
            await repository.delete_reset_token(db, user.id)
    db.add(OAuthIdentity(user_id=user.id, provider="google", subject=profile.subject))
    await db.flush()
    return user
