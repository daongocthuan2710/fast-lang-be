import json
from collections.abc import Sequence
from dataclasses import dataclass

import httpx
import pytest

from fastlang.integrations.llm.base import Finished, LlmEvent, LlmMessage, Started, TextDelta
from tests.integration.conftest import API


class ScriptedLlm:
    """Plays back events. An exception in the script is raised, and a callable is awaited."""

    model = "claude-opus-5-5"

    def __init__(self, *script) -> None:
        self.script = script or (Started(100), TextDelta("Xin chào"), Finished("end", 100, 10))
        self.calls: list[Sequence[LlmMessage]] = []
        self.closed_early = False

    async def stream(self, *, system, messages, max_tokens):
        self.calls.append(messages)
        finished = False
        try:
            for step in self.script:
                if isinstance(step, Exception):
                    raise step
                if callable(step):
                    await step()
                else:
                    event: LlmEvent = step
                    yield event
            finished = True
        finally:
            self.closed_early = not finished

    async def aclose(self) -> None:
        pass


@pytest.fixture
def use_llm(app):
    def use(*script) -> ScriptedLlm:
        app.state.llm = ScriptedLlm(*script)
        return app.state.llm

    return use


@dataclass
class Chatter:
    """A signed-in user of the chat API."""

    http: httpx.AsyncClient

    async def new(self) -> str:
        response = await self.http.post("/api/chat/conversations")
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def send(self, conversation: str, content: str = "Hi") -> httpx.Response:
        url = f"/api/chat/conversations/{conversation}/messages"
        return await self.http.post(url, json={"content": content})

    async def ask(self, conversation: str, content: str = "Hi") -> list[tuple[str, dict]]:
        response = await self.send(conversation, content)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        return parse_events(response.text)

    async def open(self, conversation: str) -> dict:
        return (await self.http.get(f"/api/chat/conversations/{conversation}")).json()


def parse_events(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.split("\n\n")[:-1]:
        name, data = block.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


@pytest.fixture
async def make_user(app):
    clients = []

    async def make(email: str = "ann@example.com") -> Chatter:
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=API)
        clients.append(http)
        body = {"email": email, "password": "correct horse battery"}
        token = (await http.post("/api/auth/signup", json=body)).json()["access_token"]
        http.headers["Authorization"] = f"Bearer {token}"
        return Chatter(http)

    yield make
    for client in clients:
        await client.aclose()


@pytest.fixture
async def ann(make_user) -> Chatter:
    return await make_user()
