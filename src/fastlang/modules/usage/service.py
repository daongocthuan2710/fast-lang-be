"""Daily limits, counted in Redis. The day changes at midnight in Vietnam."""

import logging
import uuid

from redis.asyncio import Redis
from redis.exceptions import RedisError

from fastlang.core.config import Settings
from fastlang.core.db import now
from fastlang.modules.usage import domain
from fastlang.modules.usage.exceptions import DailyLimitReached, UsageUnavailable

log = logging.getLogger("uvicorn.error")

# Check and count as one step, so parallel requests cannot slip past the limit.
_TAKE = """
if tonumber(redis.call('GET', KEYS[1]) or '0') >= tonumber(ARGV[1]) then return 0 end
if redis.call('INCR', KEYS[1]) == 1 then redis.call('EXPIRE', KEYS[1], ARGV[2]) end
return 1
"""

# Never creates the key: it may have expired since the message was counted.
_GIVE_BACK = """
if tonumber(redis.call('GET', KEYS[1]) or '0') > 0 then redis.call('DECR', KEYS[1]) end
"""


async def take_chat_message(redis: Redis, settings: Settings, user_id: uuid.UUID) -> str:
    """Counts one message. Returns a receipt for give_back_chat_message."""
    current = now()
    key = f"{settings.redis_prefix}:quota:chat:{user_id}:{domain.local_day(current)}"
    reset = domain.seconds_until_reset(current)
    try:
        # Kept an hour past midnight, for answers that fail just after it.
        taken = await redis.eval(_TAKE, 1, key, settings.chat_daily_messages, reset + 3600)
    except RedisError:
        # Every message costs money, so without the counter there is no chat.
        log.exception("Redis is unavailable, refusing chat messages")
        raise UsageUnavailable from None
    if not taken:
        raise DailyLimitReached(reset)
    return key


async def give_back_chat_message(redis: Redis, receipt: str) -> None:
    try:
        await redis.eval(_GIVE_BACK, 1, receipt)
    except RedisError:
        log.exception("Could not give back a chat message")
