import asyncio

from tests.integration.auth.helpers import EMAIL, PASSWORD, me, sign_in, sign_up


async def test_sign_up_then_me(client):
    body = await sign_up(client, "Ann@Example.com")
    assert body["user"]["email"] == EMAIL
    assert (await me(client, body["access_token"])).json()["email"] == EMAIL


async def test_refresh_cookie_flags_and_no_store(client):
    response = await client.post("/signup", json={"email": EMAIL, "password": PASSWORD})
    cookie = response.headers["set-cookie"]
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/api/auth"):
        assert flag in cookie
    assert response.headers["cache-control"] == "no-store"
    assert client.cookies["refresh_token"] not in response.text


async def test_sign_up_twice_is_refused(client):
    await sign_up(client)
    response = await client.post("/signup", json={"email": EMAIL.upper(), "password": PASSWORD})
    assert (response.status_code, response.json()["code"]) == (409, "email_taken")


async def test_simultaneous_sign_up_makes_one_account(browser):
    body = {"email": EMAIL, "password": PASSWORD}
    answers = await asyncio.gather(*(browser().post("/signup", json=body) for _ in range(3)))
    assert sorted(a.status_code for a in answers) == [201, 409, 409]


async def test_invalid_input_does_not_echo_the_password(client):
    response = await client.post("/signup", json={"email": EMAIL, "password": "short7!"})
    assert response.status_code == 422
    assert "short7!" not in response.text
    assert response.json()["fields"][0]["field"] == "password"


async def test_wrong_password_and_unknown_email_look_the_same(client):
    await sign_up(client)
    wrong = await sign_in(client, "not the password")
    unknown = await sign_in(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_secrets_are_not_stored_in_plain_text(client, sql):
    await sign_up(client)
    [(password_hash,)] = await sql("SELECT password_hash FROM users")
    assert password_hash.startswith("$argon2id$")
    [(token_hash,)] = await sql("SELECT token_hash FROM refresh_tokens")
    assert client.cookies["refresh_token"].encode() not in bytes(token_hash)


async def test_other_origins_are_refused(client):
    body = {"email": EMAIL, "password": PASSWORD}
    evil = {"Origin": "https://evil.example.com"}
    assert (await client.post("/signup", json=body, headers=evil)).status_code == 403
    ours = {"Origin": "https://app.example.com"}
    assert (await client.post("/signup", json=body, headers=ours)).status_code == 201


async def test_bad_access_tokens_are_refused(client):
    assert (await client.get("/me")).status_code == 401
    assert (await me(client, "not.a.token")).status_code == 401
