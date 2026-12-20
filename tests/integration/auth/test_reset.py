import asyncio

from tests.integration.auth.helpers import EMAIL, PASSWORD, me, sign_in, sign_up

NEW = "a brand new password"


async def forgot(client, email=EMAIL):
    return await client.post("/password/forgot", json={"email": email})


async def reset(client, token, password=NEW):
    return await client.post("/password/reset", json={"token": token, "password": password})


async def test_reset_changes_the_password_and_ends_every_session(app, browser):
    laptop, phone = browser(), browser()
    access = (await sign_up(laptop))["access_token"]
    await sign_in(phone)
    assert (await forgot(laptop)).status_code == 202
    to, link = app.state.mailer.sent[0]
    assert to == EMAIL
    assert link.startswith("https://app.example.com/reset-password#token=")

    assert (await reset(browser(), app.state.mailer.last_token())).status_code == 204
    assert (await me(laptop, access)).status_code == 401
    assert (await phone.post("/refresh")).status_code == 401
    assert (await sign_in(laptop, PASSWORD)).status_code == 401
    assert (await sign_in(laptop, NEW)).status_code == 200


async def test_link_works_once_even_in_parallel(app, client):
    await sign_up(client)
    await forgot(client)
    token = app.state.mailer.last_token()
    answers = await asyncio.gather(*(reset(client, token) for _ in range(4)))
    assert sorted(a.status_code for a in answers) == [204, 400, 400, 400]


async def test_expired_link_is_refused(app, client, sql):
    await sign_up(client)
    await forgot(client)
    await sql("UPDATE password_reset_tokens SET expires_at = now() - interval '1 second'")
    assert (await reset(client, app.state.mailer.last_token())).status_code == 400
    assert (await sign_in(client)).status_code == 200


async def test_unknown_email_gets_the_same_answer_and_no_email(app, client):
    await sign_up(client)
    known, unknown = await forgot(client), await forgot(client, "nobody@example.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(app.state.mailer.sent) == 1


async def test_repeat_requests_wait_then_replace_the_old_link(app, client, sql):
    await sign_up(client)
    await forgot(client)
    await forgot(client)
    assert len(app.state.mailer.sent) == 1
    old = app.state.mailer.last_token()
    await sql("UPDATE password_reset_tokens SET created_at = created_at - interval '2 minutes'")
    await forgot(client)
    assert len(app.state.mailer.sent) == 2
    assert (await reset(client, old)).status_code == 400
    assert (await reset(client, app.state.mailer.last_token())).status_code == 204


async def test_reset_unblocks_a_locked_out_user(app, client):
    await sign_up(client)
    for _ in range(6):
        await sign_in(client, "wrong")
    assert (await sign_in(client)).status_code == 429
    await forgot(client)
    await reset(client, app.state.mailer.last_token())
    assert (await sign_in(client, NEW)).status_code == 200


async def test_old_password_cannot_slip_in_during_a_reset(app, client, sql, monkeypatch):
    await sign_up(client)
    await forgot(client)
    token = app.state.mailer.last_token()
    from fastlang.modules.auth import security

    real = security.verify_password

    async def slow_verify(*args):
        ok = await real(*args)
        await reset(client, token)  # the reset finishes while the old password is checked
        return ok

    monkeypatch.setattr(security, "verify_password", slow_verify)
    assert (await sign_in(client, PASSWORD)).status_code == 401
