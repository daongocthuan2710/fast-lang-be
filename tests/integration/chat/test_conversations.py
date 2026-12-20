import uuid

import httpx

from fastlang.modules.chat.prompts import PROMPT_VERSION
from tests.integration.conftest import API


async def test_conversation_is_named_saved_and_listed(ann, use_llm):
    use_llm()
    first, second, _unused = await ann.new(), await ann.new(), await ann.new()
    await ann.ask(first, "Task 1 là gì?")
    await ann.ask(second, "Task 2 là gì?")
    await ann.ask(first, "Còn gì nữa?")

    listed = (await ann.http.get("/api/chat/conversations")).json()
    assert [(c["id"], c["title"]) for c in listed] == [
        (first, "Task 1 là gì?"),
        (second, "Task 2 là gì?"),
    ]
    opened = await ann.open(first)
    assert [(m["role"], m["content"], m["status"]) for m in opened["messages"]] == [
        ("user", "Task 1 là gì?", "complete"),
        ("assistant", "Xin chào", "complete"),
        ("user", "Còn gì nữa?", "complete"),
        ("assistant", "Xin chào", "complete"),
    ]


async def test_earlier_messages_are_sent_to_the_model(ann, use_llm):
    llm = use_llm()
    chat = await ann.new()
    await ann.ask(chat, "One")
    await ann.ask(chat, "Two")
    assert [(m.role, m.content) for m in llm.calls[1]] == [
        ("user", "One"),
        ("assistant", "Xin chào"),
        ("user", "Two"),
    ]


async def test_old_messages_are_left_out_when_over_the_token_limit(ann, use_llm, settings):
    llm = use_llm()
    settings.chat_history_tokens = 20
    chat = await ann.new()
    await ann.ask(chat, "a" * 60)
    await ann.ask(chat, "Two")
    assert [m.content for m in llm.calls[1]] == ["Two"]


async def test_tokens_cost_model_and_prompt_version_are_saved(ann, use_llm, sql):
    use_llm()
    await ann.ask(await ann.new())
    rows = await sql(
        "SELECT role, model, prompt_version, input_tokens, output_tokens, cost_usd::float"
        " FROM messages ORDER BY created_at"
    )
    assert [tuple(row) for row in rows] == [
        ("user", None, None, None, None, None),
        ("assistant", "claude-opus-5-5", PROMPT_VERSION, 100, 10, 0.0006),
    ]


async def test_deleting_removes_the_messages(ann, sql):
    chat = await ann.new()
    await ann.ask(chat)
    url = f"/api/chat/conversations/{chat}"
    assert (await ann.http.delete(url)).status_code == 204
    assert (await ann.http.get(url)).status_code == 404
    assert (await sql("SELECT count(*) FROM messages"))[0][0] == 0


async def test_other_users_cannot_reach_a_conversation(ann, make_user):
    chat = await ann.new()
    bob = await make_user("bob@example.com")
    url = f"/api/chat/conversations/{chat}"
    for response in (
        await bob.http.get(url),
        await bob.http.delete(url),
        await bob.send(chat),
        await bob.send(str(uuid.uuid4())),
    ):
        assert response.status_code == 404
        assert response.json()["code"] == "conversation_not_found"
    assert (await bob.http.get("/api/chat/conversations")).json() == []
    assert (await ann.http.get(url)).status_code == 200


async def test_every_route_needs_a_signed_in_user(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=f"{API}/api/chat") as http:
        one = f"/conversations/{uuid.uuid4()}"
        for response in (
            await http.get("/conversations"),
            await http.post("/conversations"),
            await http.get(one),
            await http.delete(one),
            await http.post(f"{one}/messages", json={"content": "Hi"}),
        ):
            assert response.status_code == 401


async def test_empty_and_very_long_messages_are_refused(ann):
    chat = await ann.new()
    for content in ("   ", "x" * 4001):
        assert (await ann.send(chat, content)).status_code == 422
