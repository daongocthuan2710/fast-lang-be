"""Chat use cases. A reply has two: start_turn before the response begins, then stream_reply."""

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal, cast

import anyio
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fastlang.core.config import Settings
from fastlang.core.db import now
from fastlang.integrations.llm.base import (
    Finished,
    LlmClient,
    LlmError,
    LlmMessage,
    Started,
    TextDelta,
)
from fastlang.integrations.llm.tokens import cost_usd, estimate_tokens
from fastlang.modules.chat import domain, repository
from fastlang.modules.chat.domain import HistoryMessage, MessageStatus
from fastlang.modules.chat.exceptions import ConversationNotFound
from fastlang.modules.chat.models import Conversation, Message
from fastlang.modules.chat.prompts import PROMPT_VERSION, SYSTEM_PROMPT
from fastlang.modules.usage.public import give_back_chat_message, take_chat_message

log = logging.getLogger("uvicorn.error")

LISTED_CONVERSATIONS = 100
SHOWN_MESSAGES = 500


@dataclass(frozen=True)
class Turn:
    """A saved user message that is waiting for its answer."""

    message: Message
    title: str
    history: list[LlmMessage]
    receipt: str  # from the daily limit


@dataclass(frozen=True)
class ReplyDone:
    message: Message


@dataclass(frozen=True)
class ReplyFailed:
    code: Literal["chat_timeout", "chat_refused", "chat_failed"]
    message: Message | None


async def list_conversations(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Conversation]:
    return await repository.conversations_of(db, user_id, LISTED_CONVERSATIONS)


async def create_conversation(db: AsyncSession, user_id: uuid.UUID) -> Conversation:
    conversation = Conversation(user_id=user_id)
    db.add(conversation)
    await db.commit()
    return conversation


async def open_conversation(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> tuple[Conversation, list[Message]]:
    conversation = await repository.conversation_of(db, user_id, conversation_id)
    if conversation is None:
        raise ConversationNotFound
    return conversation, await repository.latest_messages(db, conversation_id, SHOWN_MESSAGES)


async def delete_conversation(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    if not await repository.delete_conversation(db, user_id, conversation_id):
        raise ConversationNotFound
    await db.commit()


async def start_turn(
    db: AsyncSession,
    redis: Redis,
    settings: Settings,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    content: str,
) -> Turn:
    conversation = await repository.conversation_of(db, user_id, conversation_id)
    if conversation is None:
        raise ConversationNotFound
    receipt = await take_chat_message(redis, settings, user_id)
    message = Message(
        conversation_id=conversation_id,
        role="user",
        content=content,
        status=MessageStatus.COMPLETE,
    )
    db.add(message)
    conversation.title = title = conversation.title or domain.title_from(content)
    conversation.updated_at = now()
    await db.flush()
    recent = await repository.latest_messages(db, conversation_id, settings.chat_history_messages)
    # Also returns the connection to the pool, so a slow answer does not hold one.
    await db.commit()
    history = domain.select_history(
        [HistoryMessage(cast(Literal["user", "assistant"], m.role), m.content) for m in recent],
        settings.chat_history_tokens,
        estimate_tokens,
    )
    return Turn(message, title, [LlmMessage(m.role, m.content) for m in history], receipt)


async def stream_reply(
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    settings: Settings,
    llm: LlmClient,
    turn: Turn,
) -> AsyncGenerator[str | ReplyDone | ReplyFailed]:
    """Yields pieces of text, then ReplyDone or ReplyFailed.

    Closing this, or cancelling the task that reads it, stops the provider and saves what arrived.
    """
    text = ""
    input_tokens = output_tokens = None
    status = MessageStatus.STOPPED  # unless we get to the end below
    error: Literal["chat_timeout", "chat_refused", "chat_failed"] | None = None
    saved: Message | None = None
    deadline = asyncio.get_running_loop().time() + settings.llm_timeout.total_seconds()
    try:
        events = llm.stream(
            system=SYSTEM_PROMPT,
            messages=turn.history,
            max_tokens=settings.llm_max_output_tokens,
        )
        async with aclosing(events):
            while True:
                async with asyncio.timeout_at(deadline):
                    event = await anext(events, None)
                match event:
                    case Started():
                        input_tokens = event.input_tokens
                    case TextDelta():
                        text += event.text
                        yield event.text
                    case Finished():
                        input_tokens, output_tokens = event.input_tokens, event.output_tokens
                        if event.stop == "refusal":
                            status, error = MessageStatus.FAILED, "chat_refused"
                        elif event.stop == "length":
                            status = MessageStatus.TRUNCATED
                        else:
                            status = MessageStatus.COMPLETE
                    case None:
                        break
    except TimeoutError:
        status, error = MessageStatus.FAILED, "chat_timeout"
    except LlmError as exc:
        log.warning("The chat answer failed: %s", exc)
        status, error = MessageStatus.FAILED, "chat_failed"
    except Exception:
        log.exception("The chat answer failed")
        status, error = MessageStatus.FAILED, "chat_failed"
    finally:
        # Shielded, because the usual reason to stop early is that this task was cancelled.
        with anyio.CancelScope(shield=True):
            if input_tokens is not None and output_tokens is None:
                output_tokens = estimate_tokens(text) if text else 0
            saved = await _save_reply(
                sessionmaker, llm.model, turn, text, status, input_tokens, output_tokens
            )
            if status is MessageStatus.FAILED and not text:
                await give_back_chat_message(redis, turn.receipt)
    if error is None and saved is not None:
        yield ReplyDone(saved)
    else:
        yield ReplyFailed(error or "chat_failed", saved)


async def _save_reply(
    sessionmaker: async_sessionmaker[AsyncSession],
    model: str,
    turn: Turn,
    text: str,
    status: MessageStatus,
    input_tokens: int | None,
    output_tokens: int | None,
) -> Message | None:
    """Returns None if the conversation was deleted while the answer was being written."""
    cost = None
    if input_tokens is not None and output_tokens is not None:
        cost = cost_usd(model, input_tokens, output_tokens)
        if cost is None:
            log.warning("No price for model %s, so the cost was not saved", model)
    message = Message(
        conversation_id=turn.message.conversation_id,
        role="assistant",
        content=text,
        status=status,
        prompt_version=PROMPT_VERSION,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
    )
    async with sessionmaker() as db:
        db.add(message)
        try:
            await db.commit()
        except IntegrityError:
            return None
    return message
