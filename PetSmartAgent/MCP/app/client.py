import os

import httpx


def _base_url() -> str:
    return os.getenv("API_BASE_URL", "http://localhost:4000")


def _clean(params: dict | None) -> dict | None:
    if not params:
        return None
    return {k: v for k, v in params.items() if v is not None}


def _auth_headers() -> dict:
    # Read fresh on every call, not cached at import time — the token
    # (AGENT_ACCESS_TOKEN) is set by whoever spawns this MCP server process
    # per session (see ../../src/mcp_client/client.py), so this always picks
    # up that session's identity. Every APIs route now requires this — Pet
    # Family Docs/outer-loop/gateway/03: there is no tool call this server
    # makes that skips it, reads included.
    token = os.getenv("AGENT_ACCESS_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


_client: httpx.AsyncClient | None = None


def _pooled_client() -> httpx.AsyncClient:
    """One client for this MCP server process, not one per request.

    Every tool call through tool_helper.logged_tool makes TWO calls in here
    (the tool's own data fetch, plus its event_log write), and the inner
    loop's gather_context alone fires 12-17 tool calls before planning even
    starts — so a fresh connection per request was paying a TCP handshake
    dozens of times per run.

    Created lazily rather than at import time because an httpx.AsyncClient
    binds to the running event loop, and this module is imported long before
    mcp.run() starts one. Deliberately not closed anywhere: this process is
    the MCP server, and it lives exactly as long as the stdio session that
    spawned it — when the inner loop's MCPClient exits, the whole process
    goes away and its sockets with it.

    Not a src/http_pool import: MCP is a separate deployable with its own
    venv (see Dockerfile.agent) and cannot import from src/.
    """
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(base_url=_base_url(), timeout=30.0)
    return _client


async def _request(method: str, path: str, *, params: dict | None = None, json: dict | None = None):
    client = _pooled_client()
    res = await client.request(method, path, params=_clean(params), headers=_auth_headers(), json=json)
    data = res.json() if res.content else None
    if res.is_error:
        message = data.get("error") if isinstance(data, dict) else res.text
        raise RuntimeError(f"{method} {path} failed ({res.status_code}): {message}")
    return data


class api:
    @staticmethod
    async def get(path: str, params: dict | None = None):
        return await _request("GET", path, params=params)

    @staticmethod
    async def post(path: str, json: dict | None = None):
        return await _request("POST", path, json=json or {})

    @staticmethod
    async def patch(path: str, json: dict | None = None):
        return await _request("PATCH", path, json=json or {})
