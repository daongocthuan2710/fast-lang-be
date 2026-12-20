"""Queries for the chat tables. Nothing here commits; the service decides when to."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from fastlang.modules.chat.models import Conversation, Message


async def conversations_of(
    db: AsyncSession, user_id: uuid.UUID, limit: int
) -> Sequence[Conversation]:
    """Leaves out those whose first message was never sent."""
    rows = await db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user_id, Conversation.title.is_not(None))
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    return rows.all()


async def conversation_of(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation | None:
    return await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )


async def delete_conversation(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> bool:
    deleted = await db.scalar(
        delete(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .returning(Conversation.id)
    )
    return deleted is not None


async def latest_messages(
    db: AsyncSession, conversation_id: uuid.UUID, limit: int
) -> list[Message]:
    """Oldest first."""
    rows = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    return list(rows)[::-1]
