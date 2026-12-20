import asyncio

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from tests.integration.auth.helpers import me, sign_in, sign_up

GMAIL = "ann@gmail.com"


async def google_sign_in(client, google, *, change=None, **claims) -> str:
    """Go through the whole flow. Returns where the browser ends up."""
    start = await client.get("/google/login")
    assert start.status_code == 302
    params = google.approve(start.headers["location"], **claims)
    response = await client.get("/google/callback", params={**params, **(change or {})})
    assert response.status_code == 302
    return response.headers["location"]


DONE = "https://app.example.com/auth/callback"


def failed(code: str) -> str:
    return f"https://app.example.com/login?error={code}"


async def test_first_and_second_sign_in_use_one_account(browser, google, sql):
    for _ in range(2):
        client = browser()
        assert await google_sign_in(client, google) == DONE
        body = (await client.post("/refresh")).json()
        assert body["user"]["email"] == GMAIL
        assert (await me(client, body["access_token"])).status_code == 200
    assert await sql("SELECT count(*) FROM users") == [(1,)]


async def test_simultaneous_first_sign_ins_use_one_account(browser, google, sql):
    clients = [browser() for _ in range(3)]
    from fastlang.modules.auth import service
    from fastlang.modules.auth.domain import GoogleProfile

    profile = GoogleProfile("google-1", GMAIL, True, True)
    state = clients[0]._transport.app.state

    async def run():
        async with state.sessionmaker() as db:
            return await service.sign_in_with_google(db, state.settings, profile)

    results = await asyncio.gather(*(run() for _ in clients))
    assert len({r.user.id for r in results}) == 1
    assert await sql("SELECT count(*) FROM users") == [(1,)]


async def test_unverified_password_account_is_taken_back_by_its_owner(browser, google):
    # Someone signs up with Ann's address before she does.
    attacker, ann = browser(), browser()
    access = (await sign_up(attacker, GMAIL))["access_token"]
    assert await google_sign_in(ann, google) == DONE
    assert (await me(attacker, access)).status_code == 401
    assert (await attacker.post("/refresh")).status_code == 401
    assert (await sign_in(attacker, email=GMAIL)).status_code == 401
    assert (await ann.post("/refresh")).status_code == 200


async def test_verified_account_keeps_its_password_when_linked(client, google, sql):
    await sign_up(client, GMAIL)
    await sql("UPDATE users SET email_verified_at = now()")
    assert await google_sign_in(client, google) == DONE
    assert (await sign_in(client, email=GMAIL)).status_code == 200


async def test_existing_account_on_a_mailbox_google_does_not_host(client, google):
    await sign_up(client, "ann@example.com")
    assert await google_sign_in(client, google, email="ann@example.com") == failed("use_password")
    linked = await google_sign_in(client, google, email="ann@example.com", hd="example.com")
    assert linked == DONE


async def test_a_second_google_account_cannot_take_over(client, google):
    assert await google_sign_in(client, google) == DONE
    assert await google_sign_in(client, google, sub="google-2") == failed("use_password")


@pytest.mark.parametrize(
    ("claims", "code"),
    [
        ({"email_verified": False}, "google_email_unverified"),
        ({"aud": "another-app"}, "google_failed"),
        ({"iss": "https://evil.example.com"}, "google_failed"),
        ({"exp": 1_000_000_000}, "google_failed"),
        ({"nonce": "replayed"}, "google_failed"),
    ],
)
async def test_bad_claims_are_refused(client, google, claims, code):
    assert await google_sign_in(client, google, **claims) == failed(code)
    assert "refresh_token" not in client.cookies


async def test_forged_signature_is_refused(client, google):
    google.signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert await google_sign_in(client, google) == failed("google_failed")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"state": "wrong"}, "google_expired"),
        ({"state": "é"}, "google_expired"),
        ({"code": "bad"}, "google_failed"),
        ({"error": "access_denied"}, "google_cancelled"),
    ],
)
async def test_bad_callbacks_are_refused(client, google, change, code):
    assert await google_sign_in(client, google, change=change) == failed(code)


async def test_callback_in_another_browser_is_refused(browser, google):
    start = await browser().get("/google/login")
    params = google.approve(start.headers["location"])
    response = await browser().get("/google/callback", params=params)
    assert response.headers["location"] == failed("google_expired")


async def test_google_only_account_can_add_a_password(app, client, google):
    await google_sign_in(client, google)
    assert (await sign_in(client, email=GMAIL)).status_code == 401
    await client.post("/password/forgot", json={"email": GMAIL})
    body = {"token": app.state.mailer.last_token(), "password": "a brand new password"}
    assert (await client.post("/password/reset", json=body)).status_code == 204
    assert (await sign_in(client, "a brand new password", GMAIL)).status_code == 200
    assert await google_sign_in(client, google) == DONE
