"""The real provider against a fake HTTP server: no key and no network."""

import json

import anthropic
import httpx2
import pytest

from fastlang.core.config import Settings
from fastlang.integrations.llm.anthropic import AnthropicLlm
from fastlang.integrations.llm.base import Finished, LlmError, LlmMessage, Started, TextDelta


def sse(*events: dict) -> str:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def answer(stop_reason: str) -> str:
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 1},
    }
    text = {"type": "text", "text": ""}
    return sse(
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": text},
        *(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": piece},
            }
            for piece in ("Xin ", "chào")
        ),
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 7},
        },
        {"type": "message_stop"},
    )


async def ask(handler) -> list:
    settings = Settings(
        _env_file=None,
        database_url="unused",
        redis_url="unused",
        jwt_secret="x" * 32,
        anthropic_api_key="test-key",
    )
    llm = AnthropicLlm(settings)
    transport = httpx2.MockTransport(handler)
    llm._client = llm._client.with_options(
        http_client=anthropic.DefaultAsyncHttpxClient(transport=transport), max_retries=0
    )
    messages = [LlmMessage("user", "Hi")]
    return [e async for e in llm.stream(system="Be kind", messages=messages, max_tokens=50)]


@pytest.mark.parametrize(
    ("stop_reason", "stop"),
    [("end_turn", "end"), ("max_tokens", "length"), ("refusal", "refusal")],
)
async def test_streams_text_and_usage(stop_reason, stop):
    sent = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.update(json.loads(request.content))
        headers = {"content-type": "text/event-stream"}
        return httpx2.Response(200, text=answer(stop_reason), headers=headers)

    assert await ask(handler) == [
        Started(12),
        TextDelta("Xin "),
        TextDelta("chào"),
        Finished(stop, 12, 7),
    ]
    assert sent["system"] == "Be kind"
    assert sent["messages"] == [{"role": "user", "content": "Hi"}]
    assert (sent["model"], sent["max_tokens"]) == ("claude-opus-5-5", 50)


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_api_errors_become_llm_errors(status):
    body = {"type": "error", "error": {"type": "some_error", "message": "quotes the chat"}}
    with pytest.raises(LlmError) as caught:
        await ask(lambda _: httpx2.Response(status, json=body))
    assert "quotes the chat" not in str(caught.value)
