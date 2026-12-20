import asyncio

from tests.integration.auth.helpers import me, sign_in, sign_up, use_refresh_token

AGE_USED_TOKENS = "UPDATE refresh_tokens SET used_at = used_at - interval '1 minute'"


async def test_refresh_rotates_the_token(client):
    await sign_up(client)
    first = client.cookies["refresh_token"]
    response = await client.post("/refresh")
    assert response.status_code == 200
    assert client.cookies["refresh_token"] != first
    assert (await me(client, response.json()["access_token"])).status_code == 200
    assert (await client.post("/refresh")).status_code == 200


async def test_reusing_an_old_token_ends_the_session(browser, sql):
    victim, thief = browser(), browser()
    await sign_up(victim)
    use_refresh_token(thief, victim.cookies["refresh_token"])
    access = (await victim.post("/refresh")).json()["access_token"]
    await sql(AGE_USED_TOKENS)

    stolen = await thief.post("/refresh")
    assert (stolen.status_code, stolen.json()["code"]) == (401, "invalid_session")
    # The newest token and the access token stop working too.
    assert (await victim.post("/refresh")).status_code == 401
    assert (await me(victim, access)).status_code == 401
    assert await sql("SELECT revoked_reason FROM auth_sessions") == [("refresh_token_reuse",)]


async def test_theft_is_caught_when_the_thief_refreshes_first(browser, sql):
    victim, thief = browser(), browser()
    await sign_up(victim)
    use_refresh_token(thief, victim.cookies["refresh_token"])
    assert (await thief.post("/refresh")).status_code == 200
    assert (await victim.post("/refresh")).status_code == 409  # inside the grace period
    await sql(AGE_USED_TOKENS)
    assert (await victim.post("/refresh")).status_code == 401
    assert (await thief.post("/refresh")).status_code == 401


async def test_reuse_only_ends_that_session(browser, sql):
    laptop, phone = browser(), browser()
    await sign_up(laptop)
    await sign_in(phone)
    old = laptop.cookies["refresh_token"]
    await laptop.post("/refresh")
    await sql(AGE_USED_TOKENS)
    use_refresh_token(laptop, old)
    assert (await laptop.post("/refresh")).status_code == 401
    assert (await phone.post("/refresh")).status_code == 200


async def test_two_tabs_refreshing_together_stay_signed_in(browser, sql):
    tabs = [browser() for _ in range(4)]
    await sign_up(tabs[0])
    token = tabs[0].cookies["refresh_token"]
    for tab in tabs:
        use_refresh_token(tab, token)
    answers = await asyncio.gather(*(tab.post("/refresh") for tab in tabs))
    assert sorted(a.status_code for a in answers) == [200, 409, 409, 409]
    # A 409 must leave the cookie alone, or it would wipe the winner's new one.
    assert all("set-cookie" not in a.headers for a in answers if a.status_code == 409)
    winner = tabs[[a.status_code for a in answers].index(200)]
    assert (await winner.post("/refresh")).status_code == 200


async def test_expired_token_and_session_are_refused(client, sql):
    await sign_up(client)
    await sql("UPDATE refresh_tokens SET expires_at = now() - interval '1 second'")
    assert (await client.post("/refresh")).status_code == 401
    access = (await sign_in(client)).json()["access_token"]
    await sql("UPDATE auth_sessions SET expires_at = now() - interval '1 second'")
    assert (await client.post("/refresh")).status_code == 401
    assert (await me(client, access)).status_code == 401


async def test_missing_or_made_up_token_is_refused(client):
    assert (await client.post("/refresh")).status_code == 401
    use_refresh_token(client, "made-up")
    assert (await client.post("/refresh")).status_code == 401


async def test_sign_out_ends_the_session_at_once(client):
    access = (await sign_up(client))["access_token"]
    token = client.cookies["refresh_token"]
    assert (await client.post("/logout")).status_code == 204
    assert "refresh_token" not in client.cookies
    assert (await me(client, access)).status_code == 401
    use_refresh_token(client, token)
    assert (await client.post("/refresh")).status_code == 401
