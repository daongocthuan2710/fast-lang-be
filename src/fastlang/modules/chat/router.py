import uuid
from collections.abc import AsyncGenerator
from contextlib import aclosing

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from fastlang.core.deps import RedisDep, SessionDep, SessionmakerDep, SettingsDep
from fastlang.modules.auth.public import CurrentUser
from fastlang.modules.chat import service
from fastlang.modules.chat.dependencies import LlmDep
from fastlang.modules.chat.schemas import (
    ConversationDetailOut,
    ConversationOut,
    DeltaEvent,
    DoneEvent,
    ErrorEvent,
    MessageOut,
    SendIn,
    StartEvent,
)
from fastlang.modules.chat.service import ReplyDone, ReplyFailed

router = APIRouter(prefix="/chat", tags=["chat"])


class EventStream(StreamingResponse):
    """Server-sent events. Closes its generator when the browser leaves, wherever that was."""

    media_type = "text/event-stream"

    def __init__(self, events: AsyncGenerator[str]) -> None:
        # X-Accel-Buffering stops nginx from holding the answer back.
        super().__init__(events, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        self._events = events

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async with aclosing(self._events):
            await super().__call__(scope, receive, send)


def sse(name: str, data: BaseModel) -> str:
    return f"event: {name}\ndata: {data.model_dump_json()}\n\n"


@router.get("/conversations")
async def list_conversations(user: CurrentUser, db: SessionDep) -> list[ConversationOut]:
    rows = await service.list_conversations(db, user.id)
    return [ConversationOut.model_validate(row) for row in rows]


@router.post("/conversations", status_code=201)
async def create_conversation(user: CurrentUser, db: SessionDep) -> ConversationOut:
    return ConversationOut.model_validate(await service.create_conversation(db, user.id))


@router.get("/conversations/{conversation_id}")
async def open_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: SessionDep
) -> ConversationDetailOut:
    conversation, messages = await service.open_conversation(db, user.id, conversation_id)
    return ConversationDetailOut(
        id=conversation.id,
        title=conversation.title,
        updated_at=conversation.updated_at,
        messages=[MessageOut.model_validate(message) for message in messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: SessionDep
) -> None:
    await service.delete_conversation(db, user.id, conversation_id)


@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=200,  # FastAPI cannot work it out from EventStream
    response_class=EventStream,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def send_message(
    conversation_id: uuid.UUID,
    body: SendIn,
    user: CurrentUser,
    db: SessionDep,
    sessionmaker: SessionmakerDep,
    redis: RedisDep,
    settings: SettingsDep,
    llm: LlmDep,
) -> EventStream:
    """Answers as server-sent events: start, delta..., then done or error. Disconnect to stop."""
    turn = await service.start_turn(db, redis, settings, user.id, conversation_id, body.content)

    async def events() -> AsyncGenerator[str]:
        reply = service.stream_reply(sessionmaker, redis, settings, llm, turn)
        async with aclosing(reply):
            message = MessageOut.model_validate(turn.message)
            yield sse("start", StartEvent(message=message, title=turn.title))
            async for item in reply:
                match item:
                    case str():
                        yield sse("delta", DeltaEvent(text=item))
                    case ReplyDone():
                        done = MessageOut.model_validate(item.message)
                        yield sse("done", DoneEvent(message=done))
                    case ReplyFailed():
                        partial = item.message and MessageOut.model_validate(item.message)
                        yield sse("error", ErrorEvent(code=item.code, message=partial))

    return EventStream(events())
