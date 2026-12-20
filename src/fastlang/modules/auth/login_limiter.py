import hashlib

from redis.asyncio import Redis

from fastlang.core.config import Settings

# Check every counter, then add one to each, as a single step. Counting before the password
# is checked means a burst of parallel guesses cannot slip past the limit. A blocked attempt
# adds nothing, so one address cannot use up another person's per-email limit on its own.
_RESERVE = """
local wait = 0
for i, key in ipairs(KEYS) do
  if tonumber(redis.call('GET', key) or '0') >= tonumber(ARGV[i + 1]) then
    wait = math.max(wait, redis.call('TTL', key), 1)
  end
end
if wait > 0 then return wait end
for _, key in ipairs(KEYS) do
  if redis.call('INCR', key) == 1 then redis.call('EXPIRE', key, ARGV[1]) end
end
return 0
"""

# The attempt succeeded: forget this person's typos here and give the shared counters back one.
_SUCCEED = """
redis.call('DEL', KEYS[1])
for i = 2, #KEYS do
  if tonumber(redis.call('GET', KEYS[i]) or '0') > 0 then redis.call('DECR', KEYS[i]) end
end
"""


class LoginLimiter:
    """Counts failed sign-ins in Redis per email+IP, per email, and per IP."""

    def __init__(self, redis: Redis, settings: Settings) -> None:
        self._redis = redis
        self._prefix = settings.redis_prefix
        self._window = int(settings.login_window.total_seconds())
        self._limits = [
            settings.login_max_per_email_and_ip,
            settings.login_max_per_email,
            settings.login_max_per_ip,
        ]

    def _keys(self, email: str, ip: str) -> list[str]:
        email_id = hashlib.sha256(email.encode()).hexdigest()
        base = f"{self._prefix}:login-fail"
        return [f"{base}:pair:{email_id}:{ip}", f"{base}:email:{email_id}", f"{base}:ip:{ip}"]

    async def reserve(self, email: str, ip: str) -> int:
        """Count an attempt as failed. Returns 0, or the seconds to wait if it is blocked."""
        keys = self._keys(email, ip)
        args = [self._window, *self._limits]
        return int(await self._redis.eval(_RESERVE, len(keys), *keys, *args))

    async def succeed(self, email: str, ip: str) -> None:
        keys = self._keys(email, ip)
        await self._redis.eval(_SUCCEED, len(keys), *keys)

    async def clear(self, email: str, ip: str) -> None:
        pair, by_email, _ = self._keys(email, ip)
        await self._redis.delete(pair, by_email)
