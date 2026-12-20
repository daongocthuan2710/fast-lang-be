import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from fastlang.modules.chat.domain import MessageStatus


class SendIn(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ConversationOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    title: str | None
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    status: MessageStatus
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


# The events of an answer. Each is sent as `event: <type>` with the model as JSON in `data:`.


class StartEvent(BaseModel):
    """Always first: the user's message, as saved."""

    message: MessageOut
    title: str


class DeltaEvent(BaseModel):
    """The next piece of the answer."""

    text: str


class DoneEvent(BaseModel):
    """Last when all went well: the whole answer, as saved."""

    message: MessageOut


class ErrorEvent(BaseModel):
    """Last when the answer failed. `message` holds whatever arrived before that."""

    code: Literal["chat_timeout", "chat_refused", "chat_failed"]
    message: MessageOut | None
