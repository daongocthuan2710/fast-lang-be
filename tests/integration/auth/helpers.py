import httpx

EMAIL = "ann@example.com"
PASSWORD = "correct horse battery"


async def sign_up(client: httpx.AsyncClient, email: str = EMAIL) -> dict:
    response = await client.post("/signup", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()


async def sign_in(client: httpx.AsyncClient, password: str = PASSWORD, email: str = EMAIL):
    return await client.post("/login", json={"email": email, "password": password})


async def me(client: httpx.AsyncClient, access_token: str) -> httpx.Response:
    return await client.get("/me", headers={"Authorization": f"Bearer {access_token}"})


def use_refresh_token(client: httpx.AsyncClient, token: str) -> None:
    client.cookies.clear()
    # Same domain and path as the API uses, so its next Set-Cookie replaces this one.
    client.cookies.set("refresh_token", token, domain="api.example.com", path="/api/auth")
