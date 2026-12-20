import logging
import secrets
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Response
from fastapi.responses import RedirectResponse
from redis.exceptions import RedisError

from fastlang.core.config import Settings
from fastlang.core.deps import SessionDep, SessionmakerDep, SettingsDep
from fastlang.core.errors import AppError
from fastlang.modules.auth import security, service
from fastlang.modules.auth.dependencies import (
    ClientIp,
    CurrentUser,
    GoogleDep,
    LimiterDep,
    MailerDep,
    check_origin,
    no_store,
)
from fastlang.modules.auth.exceptions import (
    GoogleDisabled,
    GoogleError,
    InvalidSession,
    SignInUnavailable,
    TooManyAttempts,
)
from fastlang.modules.auth.schemas import ForgotIn, ResetIn, SignInIn, SignUpIn, TokenOut, UserOut

log = logging.getLogger("uvicorn.error")

AUTH_PATH = "/api/auth"  # where main.py mounts this router; cookies are limited to it
REFRESH_COOKIE = "refresh_token"
OAUTH_COOKIE = "google_oauth"
OAUTH_TTL = timedelta(minutes=10)

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]

router = APIRouter(
    prefix="/auth", tags=["auth"], dependencies=[Depends(check_origin), Depends(no_store)]
)


def set_refresh_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=int(settings.refresh_token_ttl.total_seconds()),
        path=AUTH_PATH,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=AUTH_PATH)


def token_response(response: Response, settings: Settings, signed_in: service.SignedIn) -> TokenOut:
    set_refresh_cookie(response, settings, signed_in.refresh_token)
    return TokenOut(
        access_token=security.sign_access_token(
            settings.jwt_secret,
            settings.access_token_ttl,
            signed_in.user.id,
            signed_in.session_id,
        ),
        expires_in=int(settings.access_token_ttl.total_seconds()),
        user=UserOut.model_validate(signed_in.user),
    )


@router.post("/signup", status_code=201)
async def sign_up(
    body: SignUpIn, response: Response, db: SessionDep, settings: SettingsDep
) -> TokenOut:
    signed_in = await service.sign_up(db, settings, body.email, body.password)
    return token_response(response, settings, signed_in)


@router.post("/login")
async def sign_in(
    body: SignInIn,
    response: Response,
    db: SessionDep,
    settings: SettingsDep,
    limiter: LimiterDep,
    ip: ClientIp,
) -> TokenOut:
    try:
        wait = await limiter.reserve(body.email, ip)
    except RedisError:
        # Without the counter, password guessing would be unlimited.
        log.exception("Redis is unavailable, refusing password sign-in")
        raise SignInUnavailable from None
    if wait:
        raise TooManyAttempts(wait)
    signed_in = await service.sign_in(db, settings, body.email, body.password)
    try:
        await limiter.succeed(body.email, ip)
    except RedisError:
        log.exception("Could not reset the failed sign-in counter")
    return token_response(response, settings, signed_in)


@router.post("/refresh")
async def refresh(
    response: Response, db: SessionDep, settings: SettingsDep, refresh_token: RefreshCookie = None
) -> TokenOut:
    if refresh_token is None:
        raise InvalidSession
    try:
        signed_in = await service.refresh(db, settings, refresh_token)
    except InvalidSession as exc:
        # An error replaces `response`, so the cookie has to be cleared by the error itself.
        cleared = Response()
        clear_refresh_cookie(cleared)
        exc.headers["Set-Cookie"] = cleared.headers["set-cookie"]
        raise
    return token_response(response, settings, signed_in)


@router.post("/logout", status_code=204)
async def sign_out(response: Response, db: SessionDep, refresh_token: RefreshCookie = None) -> None:
    if refresh_token is not None:
        await service.sign_out(db, refresh_token)
    clear_refresh_cookie(response)


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/password/forgot", status_code=202)
async def forgot_password(
    body: ForgotIn,
    background: BackgroundTasks,
    sessionmaker: SessionmakerDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> dict[str, str]:
    # All the work happens after the response, so neither the answer nor its timing
    # shows whether the account exists.
    background.add_task(service.send_reset_email, sessionmaker, settings, mailer, body.email)
    return {"message": "If that account exists, a reset link is on its way."}


@router.post("/password/reset", status_code=204)
async def reset_password(
    body: ResetIn, response: Response, db: SessionDep, limiter: LimiterDep, ip: ClientIp
) -> None:
    email = await service.reset_password(db, body.token, body.password)
    try:
        await limiter.clear(email, ip)
    except RedisError:
        log.exception("Could not clear the failed sign-in counter")
    clear_refresh_cookie(response)


@router.get("/google/login")
async def google_login(settings: SettingsDep, google: GoogleDep) -> RedirectResponse:
    if not settings.google_enabled:
        raise GoogleDisabled
    url, checks = google.start()
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        OAUTH_COOKIE,
        security.sign_jwt(settings.jwt_secret, "google-oauth", OAUTH_TTL, checks),
        max_age=int(OAUTH_TTL.total_seconds()),
        path=f"{AUTH_PATH}/google",
        httponly=True,
        secure=settings.is_production,
        samesite="lax",  # "strict" would drop it on the way back from Google
    )
    return response


@router.get("/google/callback")
async def google_callback(
    db: SessionDep,
    settings: SettingsDep,
    google: GoogleDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    google_oauth: Annotated[str | None, Cookie(alias=OAUTH_COOKIE)] = None,
) -> RedirectResponse:
    """Ends at {FRONTEND_URL}/auth/callback, which calls /refresh to get an access token."""

    def finish(path: str) -> RedirectResponse:
        response = RedirectResponse(f"{settings.frontend_url}{path}", status_code=302)
        response.delete_cookie(OAUTH_COOKIE, path=f"{AUTH_PATH}/google")
        return response

    def fail(reason: str) -> RedirectResponse:
        return finish(f"/login?{urlencode({'error': reason})}")

    if error is not None:
        return fail("google_cancelled" if error == "access_denied" else "google_failed")
    checks = (
        security.read_jwt(settings.jwt_secret, "google-oauth", google_oauth)
        if google_oauth
        else None
    )
    if checks is None or not code or not state:
        return fail("google_expired")
    if not secrets.compare_digest(state.encode(), checks["state"].encode()):
        return fail("google_expired")
    try:
        profile = await google.finish(code, checks["verifier"], checks["nonce"])
        signed_in = await service.sign_in_with_google(db, settings, profile)
    except GoogleError as exc:
        log.warning("Google sign-in failed: %s", exc)
        return fail("google_failed")
    except AppError as exc:
        return fail(exc.code)
    response = finish("/auth/callback")
    set_refresh_cookie(response, settings, signed_in.refresh_token)
    return response
