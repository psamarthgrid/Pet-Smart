import httpx

from config.settings import api_base_url


async def login(email: str, password: str) -> dict:
    """Calls the APIs service's real login directly (Pet Family Docs/
    outer-loop/gateway) — not through MCP, since login itself isn't an
    agent-facing tool, it's how a session's identity gets established
    *before* any tool call happens. Returns {access_token, user_id,
    household_id}. The access_token is what gets passed into MCPClient
    (mcp_client/client.py) so every tool call downstream is scoped to
    whoever actually logged in.
    """
    async with httpx.AsyncClient(base_url=api_base_url(), timeout=15.0) as client:
        res = await client.post("/auth/login", json={"email": email, "password": password})
        if res.is_error:
            data = res.json() if res.content else {}
            raise RuntimeError(f"Login failed ({res.status_code}): {data.get('error', res.text)}")
        return res.json()


async def signup(email: str, password: str, *, contact_name: str | None = None, treats_loyalty_id: str | None = None) -> dict:
    async with httpx.AsyncClient(base_url=api_base_url(), timeout=15.0) as client:
        res = await client.post(
            "/auth/signup",
            json={"email": email, "password": password, "contact_name": contact_name, "treats_loyalty_id": treats_loyalty_id},
        )
        if res.is_error:
            data = res.json() if res.content else {}
            raise RuntimeError(f"Signup failed ({res.status_code}): {data.get('error', res.text)}")
        return res.json()
