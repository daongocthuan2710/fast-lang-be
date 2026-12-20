import asyncio
from datetime import timedelta

import httpx
import uvicorn
from redis.exceptions import ConnectionError as RedisConnectionError

from fastlang.integrations.llm.base import Finished, LlmError, Started, TextDelta
from fastlang.integrations.llm.fake import ANSWER


async def forever() -> None:
    await asyncio.sleep(60)


async def test_fake_provider_streams_its_fixed_answer(ann):
    events = await ann.ask(await ann.new(), "Xin chào")
    names = [name for name, _ in events]
    assert names[0] == "start" and names[-1] == "done"
    assert set(names[1:-1]) == {"delta"} and len(names) > 10
    assert events[0][1]["message"]["content"] == "Xin chào"
    assert "".join(data["text"] for name, data in events if name == "delta") == ANSWER
    assert events[-1][1]["message"]["content"] == ANSWER


async def test_answer_cut_by_the_length_limit_is_marked(ann, use_llm):
    use_llm(Started(5), TextDelta("Half"), Finished("length", 5, 50))
    name, data = (await ann.ask(await ann.new()))[-1]
    assert (name, data["message"]["status"]) == ("done", "truncated")


async def test_failure_after_some_text_keeps_the_text(ann, use_llm):
    use_llm(Started(5), TextDelta("Half"), LlmError("broken"))
    name, data = (await ann.ask(await ann.new()))[-1]
    assert (name, data["code"]) == ("error", "chat_failed")
    assert (data["message"]["content"], data["message"]["status"]) == ("Half", "failed")


async def test_refusal_is_reported(ann, use_llm):
    use_llm(Started(5), Finished("refusal", 5, 1))
    name, data = (await ann.ask(await ann.new()))[-1]
    assert (name, data["code"]) == ("error", "chat_refused")


async def test_slow_answer_times_out_and_stops_the_provider(ann, use_llm, settings):
    settings.llm_timeout = timedelta(milliseconds=50)
    llm = use_llm(Started(5), forever)
    name, data = (await ann.ask(await ann.new()))[-1]
    assert (name, data["code"]) == ("error", "chat_timeout")
    assert llm.closed_early


async def test_daily_limit(ann, use_llm, settings, sql):
    use_llm()
    settings.chat_daily_messages = 1
    chat = await ann.new()
    await ann.ask(chat)
    refused = await ann.send(chat)
    assert (refused.status_code, refused.json()["code"]) == (429, "daily_limit_reached")
    assert 0 < int(refused.headers["retry-after"]) <= 24 * 3600 + 1
    assert (await sql("SELECT count(*) FROM messages"))[0][0] == 2


async def test_answer_that_never_started_does_not_count(ann, use_llm, settings):
    settings.chat_daily_messages = 1
    chat = await ann.new()
    use_llm(LlmError("down"))
    assert (await ann.ask(chat))[-1][0] == "error"
    use_llm()
    assert (await ann.ask(chat))[-1][0] == "done"


async def test_no_chat_without_the_counter(ann, app, monkeypatch):
    async def down(*_):
        raise RedisConnectionError

    monkeypatch.setattr(app.state.redis, "eval", down)
    response = await ann.send(await ann.new())
    assert (response.status_code, response.json()["code"]) == (503, "usage_unavailable")


async def test_conversation_deleted_while_answering(ann, app, use_llm):
    chat = await ann.new()

    async def delete() -> None:
        await ann.http.delete(f"/api/chat/conversations/{chat}")

    use_llm(Started(5), TextDelta("Hi"), delete, Finished("end", 5, 5))
    assert (await ann.ask(chat))[-1] == ("error", {"code": "chat_failed", "message": None})


async def test_disconnecting_stops_the_provider_and_saves_the_text(ann, app, use_llm):
    """Through a real server, because the in-memory transport cannot disconnect."""
    llm = use_llm(Started(100), TextDelta("Xin chào"), forever)
    chat = await ann.new()
    server = uvicorn.Server(uvicorn.Config(app, port=0, lifespan="off", log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    url = f"http://127.0.0.1:{port}/api/chat/conversations/{chat}/messages"
    headers = {"Authorization": ann.http.headers["Authorization"]}
    async with httpx.AsyncClient(headers=headers) as http:
        async with http.stream("POST", url, json={"content": "Hi"}) as response:
            async for line in response.aiter_lines():
                if "Xin chào" in line:
                    break  # leaving the block closes the connection, like fetch's abort()

    async with asyncio.timeout(5):
        while len(messages := (await ann.open(chat))["messages"]) < 2:  # noqa: ASYNC110
            await asyncio.sleep(0.02)
    assert llm.closed_early
    assert (messages[1]["content"], messages[1]["status"]) == ("Xin chào", "stopped")
    server.should_exit = True
    await serving


async def test_stopped_answer_still_has_a_cost(ann, use_llm, sql):
    use_llm(Started(100), TextDelta("Xin chào"), LlmError("cut"))
    await ann.ask(await ann.new())
    row = (
        await sql("SELECT input_tokens, output_tokens, cost_usd FROM messages WHERE model > ''")
    )[0]
    assert row[0] == 100 and row[1] > 0 and row[2] > 0
