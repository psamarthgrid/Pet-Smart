import json
import os
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from config.settings import mcp_api_base_url, mcp_server_command


class MCPClient:
    """Connects to ../MCP/main.py as a subprocess over stdio and stays
    connected for the life of this object — this is the inner loop's Tool
    Gateway client. Context (read tools) and Act (action tools) both go
    through here; nothing in src/ talks to the FastAPI service in ../APIs
    directly for agent-facing data, only for its own run-state bookkeeping
    (see state/store.py) — see src/INNER_LOOP.md for why that split exists.

    `access_token` (from auth_client.login(), threaded through by
    loop/orchestrator.py) is passed to the spawned MCP subprocess as
    AGENT_ACCESS_TOKEN — see ../../MCP/app/client.py, which attaches it as a
    bearer token on every APIs call it makes. Every tool call this session
    makes is scoped to whoever that token belongs to, enforced server-side —
    see ../../GATEWAY.md.

    Use as an async context manager:
        async with MCPClient(access_token=token) as mcp:
            tools = await mcp.list_tools()
            result = await mcp.call_tool("get_pet_allergies", {"pet_id": "..."})
    """

    def __init__(self, access_token: str | None = None):
        self._stack = AsyncExitStack()
        self._session: ClientSession | None = None
        self._access_token = access_token

    async def __aenter__(self) -> "MCPClient":
        python, script = mcp_server_command()
        env = {**os.environ}
        if self._access_token:
            env["AGENT_ACCESS_TOKEN"] = self._access_token
        # Explicit, not inherited: env = {**os.environ} would otherwise pass
        # this process's OWN API_BASE_URL straight through (they're the same
        # process's env), silently pointing MCP at whichever listener src/
        # itself uses — including the human-facing one with auth.router,
        # which is exactly the route this override exists to keep MCP away
        # from. See config/settings.py::mcp_api_base_url.
        env["API_BASE_URL"] = mcp_api_base_url()
        params = StdioServerParameters(command=python, args=[script], env=env)
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        return self

    async def __aexit__(self, *exc_info):
        await self._stack.aclose()

    async def list_tools(self) -> list[dict]:
        result = await self._session.list_tools()
        return [
            {"name": t.name, "description": t.description, "input_schema": t.inputSchema, "risk_class": (t.meta or {}).get("risk_class")}
            for t in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict):
        """Calls an MCP tool and returns the parsed JSON result. Raises
        RuntimeError on isError, with the tool's own error text — this is
        what lets Act tell a real tool failure apart from a successful
        result."""
        result = await self._session.call_tool(name, arguments)
        text = result.content[0].text if result.content else "null"
        if result.isError:
            raise RuntimeError(text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
