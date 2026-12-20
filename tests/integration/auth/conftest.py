import asyncio

import httpx
import pytest

from fastlang.modules.auth.google import GoogleClient
from tests.integration.auth.fake_google import FakeGoogle
from tests.integration.conftest import API


@pytest.fixture
async def browser(app):
    """Make a browser: its own cookies and, if given, its own IP address."""
    clients = []

    def make(ip: str = "10.0.0.1") -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=app, client=(ip, 1234))
        client = httpx.AsyncClient(transport=transport, base_url=f"{API}/api/auth")
        clients.append(client)
        return client

    yield make
    await asyncio.gather(*(client.aclose() for client in clients))


@pytest.fixture
def client(browser) -> httpx.AsyncClient:
    return browser()


@pytest.fixture
async def google(app, settings):
    fake = FakeGoogle()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)) as http:
        app.state.google = GoogleClient(settings, http)
        yield fake
