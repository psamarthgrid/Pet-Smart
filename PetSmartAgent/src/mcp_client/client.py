import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from config.settings import mcp_api_base_url, mcp_server_command
from loop import context_cache
from loop.tool_gate import INVALIDATE_ALL, ToolGate, attempt_key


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

    Every call made through here passes the tool gate (loop/tool_gate.py)
    first, which suppresses a read this client has already made with the same
    arguments — and stops suppressing it as soon as a write happens that could
    have changed the answer. The gate's history is per-instance, so it covers
    Act, gather_context and the learning layer alike, and starts empty on every
    new entry into the loop.

    Use as an async context manager:
        async with MCPClient(access_token=token) as mcp:
            tools = await mcp.list_tools()
            result = await mcp.call_tool("get_pet_allergies", {"pet_id": "..."})
    """

    def __init__(self, access_token: str | None = None, household_id: str | None = None):
        self._stack = AsyncExitStack()
        self._session: ClientSession | None = None
        self._access_token = access_token
        # Only used to tell the context cache WHOSE snapshot a write just
        # invalidated. Never an authorization input — the token is what scopes
        # every call, server-side. Optional so cli.py and tests can build a
        # client without one; see context_cache.on_write for what that costs.
        self._household_id = household_id
        self._gate = ToolGate()
        # name -> {"risk_class": ..., "capability": ...}, populated by
        # list_tools() (which every loop entry point calls) or lazily on the
        # first call_tool, so this class stays usable on its own.
        self._tool_meta: dict[str, dict] | None = None
        # In-flight identical reads share one call rather than racing each
        # other into the gate's blind spot: gather_context issues its pet reads
        # through asyncio.gather, so two identical ones would both miss the
        # cache and both go out on the wire.
        self._inflight: dict[tuple, asyncio.Future] = {}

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
        tools = [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.inputSchema,
                "risk_class": (t.meta or {}).get("risk_class"),
                "capability": (t.meta or {}).get("capability"),
            }
            for t in result.tools
        ]
        self._tool_meta = {
            t["name"]: {"risk_class": t["risk_class"], "capability": t["capability"]} for t in tools
        }
        return tools

    def gate_stats(self) -> dict:
        """How much this entry's gate actually did — {"calls", "suppressed",
        "invalidated"}. Read by orchestrator at the end of a turn."""
        return self._gate.stats()

    async def _tool_metadata(self, name: str) -> dict:
        if self._tool_meta is None:
            await self.list_tools()
        # An unknown tool gets no risk class, which tool_gate treats as a write
        # — so its result is never reused and it invalidates everything. That's
        # the fail-open direction: a redundant call, never a stale one.
        return (self._tool_meta or {}).get(name, {})

    async def call_tool(self, name: str, arguments: dict):
        """Calls an MCP tool and returns the parsed JSON result. Raises
        RuntimeError on isError, with the tool's own error text — this is
        what lets Act tell a real tool failure apart from a successful
        result.

        The returned result may not come from a fresh call: if this client
        already made the identical read (same tool, same arguments) earlier in
        this entry and nothing has happened since that could change the answer,
        the gate serves the first result and no request goes out. Writes are
        never suppressed — only their effect on what reads stay reusable
        matters. See loop/tool_gate.py.
        """
        meta = await self._tool_metadata(name)
        risk_class, capability = meta.get("risk_class"), meta.get("capability")

        decision = self._gate.decide(name, arguments, risk_class=risk_class, capability=capability)
        if not decision.allow:
            self._gate.note_suppressed()
            print(
                f"[tool-gate] suppressed {name} — {decision.reason} (reusing call #{decision.source})",
                file=sys.stderr,
            )
            return decision.result

        key = attempt_key(name, arguments)
        if key is not None and key in self._inflight:
            return await asyncio.shield(self._inflight[key])

        coro = self._call_and_record(name, arguments, risk_class=risk_class, capability=capability)
        if key is None or risk_class != "read_only":
            return await coro

        task = asyncio.ensure_future(coro)
        self._inflight[key] = task
        try:
            return await task
        finally:
            self._inflight.pop(key, None)

    async def _call_and_record(self, name: str, arguments: dict, *, risk_class, capability):
        try:
            result = await self._session.call_tool(name, arguments)
            text = result.content[0].text if result.content else "null"
            if result.isError:
                raise RuntimeError(text)
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = text
        except Exception:
            # A failed write still invalidates: a booking that raised may have
            # left a partial hold behind, and a redundant read costs far less
            # than a wrong one. A failed read records nothing.
            self._record(name, arguments, risk_class=risk_class, capability=capability, failed=True)
            raise

        self._record(name, arguments, risk_class=risk_class, capability=capability, result=parsed)
        return parsed

    def _record(self, name, arguments, *, risk_class, capability, result=None, failed=False):
        dirty = self._gate.record(
            name, arguments, risk_class=risk_class, capability=capability, result=result, failed=failed
        )
        if dirty:
            scope = "every cached read" if dirty == INVALIDATE_ALL else ", ".join(sorted(dirty))
            print(f"[tool-gate] {name} changed things — invalidating {scope}", file=sys.stderr)
            # The same write that dirties this run's cached reads can also
            # dirty the household's cached Context snapshot, which outlives
            # this client. One capability map drives both.
            context_cache.on_write(self._household_id, dirty)
