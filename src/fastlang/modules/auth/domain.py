"""Sign-in rules with no I/O. Callers pass in the current time and whatever was loaded."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto


@dataclass(frozen=True)
class GoogleProfile:
    subject: str
    email: str
    email_verified: bool
    # Google runs this mailbox itself (Gmail or Workspace), so it knows who owns it today.
    # For any other address, Google only knows who owned it when it was first verified.
    google_hosts_email: bool


class RefreshOutcome(Enum):
    ROTATE = auto()
    INVALID = auto()
    IN_PROGRESS = auto()  # probably a second tab
    REUSED = auto()  # probably stolen


def judge_refresh(
    *,
    current: datetime,
    session_revoked_at: datetime | None,
    session_expires_at: datetime,
    token_used_at: datetime | None,
    token_expires_at: datetime,
    reuse_grace: timedelta,
) -> RefreshOutcome:
    if session_revoked_at is not None or session_expires_at <= current:
        return RefreshOutcome.INVALID
    if token_used_at is not None:
        if current - token_used_at < reuse_grace:
            return RefreshOutcome.IN_PROGRESS
        return RefreshOutcome.REUSED
    if token_expires_at <= current:
        return RefreshOutcome.INVALID
    return RefreshOutcome.ROTATE


def refresh_token_expiry(
    current: datetime, ttl: timedelta, session_expires_at: datetime
) -> datetime:
    """A refresh token never outlives its session."""
    return min(current + ttl, session_expires_at)


def can_send_reset_email(current: datetime, last_sent_at: datetime, cooldown: timedelta) -> bool:
    return current - last_sent_at >= cooldown


def can_link_google(profile: GoogleProfile, *, has_google_identity: bool) -> bool:
    """Whether this Google account may be added to an existing account with the same email."""
    return profile.google_hosts_email and not has_google_identity
