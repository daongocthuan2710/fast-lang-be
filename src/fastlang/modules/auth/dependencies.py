import uuid
from typing import Annotated

from fastapi import Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from fastlang.core.deps import SessionDep, SettingsDep
from fastlang.integrations.mail.base import Mailer
from fastlang.modules.auth import security, service
from fastlang.modules.auth.exceptions import BadOrigin, NotSignedIn
from fastlang.modules.auth.google import GoogleClient
from fastlang.modules.auth.login_limiter import LoginLimiter
from fastlang.modules.auth.models import User


def check_origin(request: Request, settings: SettingsDep) -> None:
    """Cookies are sent automatically, so refuse writes started by another website."""
    origin = request.headers.get("origin")
    if request.method == "POST" and origin is not None and origin != settings.frontend_url:
        raise BadOrigin


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_limiter(request: Request) -> LoginLimiter:
    return request.app.state.limiter


def get_mailer(request: Request) -> Mailer:
    return request.app.state.mailer


def get_google(request: Request) -> GoogleClient:
    return request.app.state.google


async def current_user(
    db: SessionDep,
    settings: SettingsDep,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
) -> User:
    """Use this on any route that needs a signed-in user, the chatbot included."""
    claims = (
        security.read_jwt(settings.jwt_secret, "access", bearer.credentials) if bearer else None
    )
    if claims is not None:
        user = await service.user_for_access_token(
            db, uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"])
        )
        if user is not None:
            return user
    raise NotSignedIn


ClientIp = Annotated[str, Depends(get_client_ip)]
LimiterDep = Annotated[LoginLimiter, Depends(get_limiter)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]
GoogleDep = Annotated[GoogleClient, Depends(get_google)]
CurrentUser = Annotated[User, Depends(current_user)]
