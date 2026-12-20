from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from fastlang.core.config import Settings, get_settings
from fastlang.core.db import create_engine, create_sessionmaker
from fastlang.core.errors import AppError
from fastlang.integrations.llm.anthropic import AnthropicLlm
from fastlang.integrations.llm.fake import FakeLlm
from fastlang.integrations.mail.console import ConsoleMailer
from fastlang.integrations.mail.smtp import SmtpMailer
from fastlang.modules.auth.google import GoogleClient
from fastlang.modules.auth.login_limiter import LoginLimiter
from fastlang.modules.auth.router import router as auth_router
from fastlang.modules.chat.router import router as chat_router
from fastlang.modules.coach.router import router as coach_router
from fastlang.modules.knowledge.router import router as knowledge_router
from fastlang.modules.mistakes.router import router as mistakes_router
from fastlang.modules.usage.router import router as usage_router
from fastlang.modules.writing.router import router as writing_router

# Each router carries its own prefix, so a module ends up under /api/<module>.
MODULE_ROUTERS: list[APIRouter] = [
    auth_router,
    usage_router,
    chat_router,
    writing_router,
    mistakes_router,
    knowledge_router,
    coach_router,
]


async def handle_app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return JSONResponse(
        {"code": exc.code, "message": exc.message},
        status_code=exc.status,
        headers={"Cache-Control": "no-store", **exc.headers},
    )


async def handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # FastAPI's default answer repeats the input, which here can be a password.
    fields = [
        {"field": ".".join(map(str, e["loc"][1:])), "message": e["msg"]} for e in exc.errors()
    ]
    return JSONResponse(
        {"code": "invalid_input", "message": "Check the form and try again.", "fields": fields},
        status_code=422,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings.database_url)
    redis = Redis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
    http = httpx.AsyncClient(timeout=10)
    app.state.sessionmaker = create_sessionmaker(engine)
    app.state.redis = redis
    app.state.mailer = SmtpMailer(settings) if settings.smtp_host else ConsoleMailer()
    app.state.limiter = LoginLimiter(redis, settings)
    app.state.google = GoogleClient(settings, http)
    llm = AnthropicLlm(settings) if settings.anthropic_api_key else FakeLlm()
    app.state.llm = llm
    try:
        yield
    finally:
        await llm.aclose()
        await http.aclose()
        await redis.aclose()
        await engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Fast Lang API", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    for router in MODULE_ROUTERS:
        app.include_router(router, prefix="/api")
    return app
