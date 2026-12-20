import asyncio

from redis.exceptions import ConnectionError as RedisConnectionError

from tests.integration.auth.helpers import sign_in, sign_up


async def test_sixth_failure_is_blocked_even_with_the_right_password(client):
    await sign_up(client)
    for _ in range(5):
        assert (await sign_in(client, "wrong")).status_code == 401
    blocked = await sign_in(client)
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 900


async def test_parallel_guesses_cannot_pass_the_limit(client):
    await sign_up(client)
    answers = await asyncio.gather(*(sign_in(client, f"guess-{i}") for i in range(12)))
    codes = [a.status_code for a in answers]
    assert (codes.count(401), codes.count(429)) == (5, 7)


async def test_success_resets_the_counter(client):
    await sign_up(client)
    for _ in range(3):
        for _ in range(4):
            assert (await sign_in(client, "wrong")).status_code == 401
        assert (await sign_in(client)).status_code == 200


async def test_one_address_cannot_lock_someone_out_elsewhere(browser):
    owner, attacker = browser("10.0.0.1"), browser("10.0.0.2")
    await sign_up(owner)
    for _ in range(40):
        await sign_in(attacker, "wrong")
    assert (await sign_in(owner)).status_code == 200


async def test_many_addresses_hit_the_per_email_limit(browser):
    await sign_up(browser())
    for i in range(4):
        for _ in range(5):
            assert (await sign_in(browser(f"10.0.1.{i}"), "wrong")).status_code == 401
    assert (await sign_in(browser("10.0.1.99"), "wrong")).status_code == 429


async def test_one_address_trying_many_emails_is_blocked(client):
    codes = [
        (await sign_in(client, "wrong", f"user{i}@example.com")).status_code for i in range(51)
    ]
    assert codes == [401] * 50 + [429]


async def test_counters_expire(app, client, settings):
    await sign_in(client, "wrong")
    redis = app.state.limiter._redis
    keys = [key async for key in redis.scan_iter(f"{settings.redis_prefix}:*")]
    assert len(keys) == 3
    for key in keys:
        assert 0 < await redis.ttl(key) <= 900


async def test_password_sign_in_is_refused_without_redis(app, client, monkeypatch):
    await sign_up(client)

    async def down(*_args):
        raise RedisConnectionError

    monkeypatch.setattr(app.state.limiter, "reserve", down)
    assert (await sign_in(client)).status_code == 503
