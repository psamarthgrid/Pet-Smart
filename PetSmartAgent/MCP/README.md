# Pet Family Agent — MCP Server

MCP server (Python, `mcp` SDK's `FastMCP`) exposing the tools an agent
needs, each backed by a call into `../APIs` (which in turn queries the
Postgres DB in `../MemorySetup`). Runs over stdio — the standard transport
for Claude Code / Claude Desktop to spawn and talk to a local MCP server.

Tool naming and the dedicated-tool-vs-generic-attribute split follow
[`Pet Family - Tool & Field Names Reference.md`](<../../Pet Family Docs/tools/Pet Family - Tool & Field Names Reference.md>)
and
[`Pet Family - Tool & Memory Design Framework.md`](<../../Pet Family Docs/tools/Pet Family - Tool & Memory Design Framework.md>).
Skills (`teach_skill` / `list_skills` / `revoke_skill`) and governance tools
(`check_policy_threshold`, `request_human_approval`, ...) are **not**
included — those are deferred per the plan, and the governance ones are
described in the reference doc itself as enforced automatically rather than
agent-invoked.

## Prerequisites

- `../APIs` running (`cd ../APIs && .venv/bin/python run.py`), which itself
  needs `../MemorySetup` running.
- Python 3.10+ (`mcp` SDK requirement).

## Setup

```bash
cd PetSmartAgent/MCP
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # API_BASE_URL, defaults to http://localhost:4000
```

## Auth — every tool call now needs a real login

Every route in `../APIs` requires a bearer token (see `../GATEWAY.md`), and
this server forwards one on every call it makes — `app/client.py` reads
`AGENT_ACCESS_TOKEN` from its own environment and attaches it as
`Authorization: Bearer <token>` (see `_auth_headers` in that file). Without
it set, every tool call fails with a `401` from the API.

This server does **not** log in itself — logging in isn't a tool call, it's
what establishes the session *before* any tool call happens. Whatever
spawns this process is responsible for calling `POST /auth/login` first and
passing the resulting token through as `AGENT_ACCESS_TOKEN` in this
process's env. `../src/mcp_client/client.py` does exactly this — see
`../src/auth_client.py` and `../GATEWAY.md` for the full flow.

## Registering with Claude Code

Either add a `.mcp.json` in the project you want it available in:

```json
{
  "mcpServers": {
    "pet-family": {
      "command": "/absolute/path/to/PetSmartAgent/MCP/.venv/bin/python",
      "args": ["/absolute/path/to/PetSmartAgent/MCP/main.py"],
      "env": { "API_BASE_URL": "http://localhost:4000" }
    }
  }
}
```

or use the CLI (`claude mcp add --help` for exact current flags):

```bash
claude mcp add pet-family -- /absolute/path/to/PetSmartAgent/MCP/.venv/bin/python /absolute/path/to/PetSmartAgent/MCP/main.py
```

(Point at the venv's own `python`, not a bare `python`/`python3` on `PATH` —
that's what has `mcp`/`httpx` installed.)

## Tools, by domain

| Domain | Tools |
|---|---|
| Household identity | `resolve_household`, `get_household_pets` |
| Profile & allergy | `get_pet_profile`, `update_pet_profile`, `get_pet_allergies`, `add_pet_allergy`, `get_pet_medical_conditions`, `add_pet_medical_condition`, `get_pet_medications`, `add_pet_medication`, `get_pet_behavioral_flags`, `add_pet_behavioral_flag` |
| Vet / health (read-only) | `get_pet_vaccine_records` |
| Preferences | `get_pet_boarding_preferences`, `update_boarding_preferences`, `get_pet_grooming_preferences`, `update_grooming_preferences` |
| Autoship / subscriptions | `get_pet_active_subscriptions`, `expedite_autoship_order`, `pause_autoship_subscription`, `update_dietary_preference` |
| Generic attributes | `get_pet_attributes`, `set_pet_attribute` |
| Booking history | `get_pet_booking_history`, `get_pet_grooming_appointments`, `get_pet_boarding_reservations` |
| Semantic memory | `search_pet_memory`, `add_pet_memory` |
| Food / commerce | `search_products`, `get_pet_food_orders` |
| Salon (grooming) | `get_grooming_services`, `search_grooming_services`, `get_grooming_availability`, `book_grooming_appointment`, `reschedule_grooming_appointment`, `cancel_grooming_appointment` |
| PetsHotel (boarding) | `get_boarding_packages`, `search_boarding_packages`, `get_boarding_availability`, `hold_boarding_slot`, `cancel_boarding_hold` |
| Loyalty | `get_treats_points_balance`, `redeem_treats_points` |

43 tools total, all argument names `snake_case`. Every tool's parameters and
description live next to its `@mcp.tool(...)` registration in
`app/tools/*.py` — that's the source of truth, not this table.

## Risk class

Every tool's registration now also carries `meta={"risk_class": "..."}` —
`read_only`, `write_low_risk`, `write_operational`, or `write_financial`,
per `Pet Family Docs/outer-loop/gateway/02 - Risk Class`. This is visible
via `list_tools()` for introspection, but **it is not what actually
enforces anything** — the real source of truth the gateway checks against
is `gateway.tool_risk_classes` in Postgres, seeded independently in
`../MemorySetup/sql/906_seed_gateway.sql`. See `../GATEWAY.md`.

## Event logging

Every tool call — success or failure — is logged via `POST /event-log`
(`app/event_log.py`, applied through the `@logged_tool(...)` decorator in
`app/tool_helper.py`) before the tool returns, so `public.event_log` in the
core memory DB stays a complete record of agent actions for replay/audit,
per the Memory & Context Data Model doc. A logging failure never blocks the
tool's actual response — it's written to stderr and swallowed.

## Why every tool returns a JSON string, not a raw dict/list

FastMCP auto-serializes a returned `dict` into one text content block, but
renders a returned `list` as **N separate content blocks** — one per
element — rather than one block containing a JSON array. That's surprising
for a caller expecting a single result, so `@logged_tool` JSON-stringifies
the tool's return value itself before handing it back, guaranteeing exactly
one text block per call regardless of whether the underlying data is an
object or an array.

## Manually testing tools without a full agent

The `mcp` package ships a `ClientSession` + `stdio_client` you can script
directly:

```python
import asyncio, os
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    login = httpx.post("http://localhost:4000/auth/login", json={"email": "demo@example.com", "password": "DemoPass123!"}).json()
    params = StdioServerParameters(command=".venv/bin/python", args=["main.py"], env={**os.environ, "AGENT_ACCESS_TOKEN": login["access_token"]})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print(await session.list_tools())
            print(await session.call_tool("get_household_pets", {"household_id": login["household_id"]}))

asyncio.run(main())
```

Or use the MCP Inspector: `npx @modelcontextprotocol/inspector .venv/bin/python main.py`.
