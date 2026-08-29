"""The agent as a long-running HTTP service, replacing one `docker run` per
chat message (APIs/app/routers/agent_runs.py's old _spawn_agent_container).

Measured cost of the thing this removes: ~195ms container boot + ~195ms src
imports per message. The MCP stdio subprocess (~220ms) is NOT removed here —
it is still spawned per run, deliberately, and Phase 4 of the plan is the only
correct way to change that (see _run_turn below).

Shape: every endpoint validates, returns 202, and runs the turn as a
background asyncio.Task. That split is the point. It keeps the fire-and-forget
semantics the old spawn had (nobody waits on a turn that can take minutes)
while preserving the one property _spawn_agent_container's docstring said
actually mattered — a dispatch failure is available INSTANTLY and in-band, as
a real HTTP status, rather than a silently stillborn run. A queue would have
traded that away.

## Household isolation in a shared process

This process now serves every household, where each previously got its own
container. The real boundary has not moved: APIs re-checks the bearer token
and calls require_household_match on every request, for both listeners. What
this file must not do is undermine that from the inside, so:

  - No module-level mutable state. Every turn's token, StateStore and
    MCPClient are locals, created per turn and discarded with it.
  - set_trace_context is called INSIDE the task body (it lives in
    orchestrator, which runs there) — a contextvars.ContextVar is copied at
    Task creation, so two concurrent runs cannot write each other's
    agent.llm_calls rows.
  - One MCP subprocess per run, never pooled. See _run_turn.
  - A per-household lock, so two turns of the same household can't interleave,
    plus a global semaphore so one tenant can't starve the others.
"""

import asyncio
import os
import sys
import traceback
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, Header, HTTPException  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import turns  # noqa: E402
from http_pool import aclose_all  # noqa: E402
from state.store import drain_notifies  # noqa: E402

# How many turns may be in flight at once across all households. Each holds an
# MCP subprocess and an LLM connection, so this bounds real resources, not just
# concurrency. Low by default because a turn is minutes of mostly-idle waiting
# on an LLM — raise it when the measurement says to, not before.
MAX_CONCURRENT_TURNS = int(os.getenv("AGENT_MAX_CONCURRENT_TURNS", "8"))

# Only APIs should be able to start work here. Defence in depth: the service
# has no published port in compose, so this is the second lock, not the first.
DISPATCH_KEY = os.getenv("AGENT_DISPATCH_KEY")

_semaphore: asyncio.Semaphore | None = None
# household_id -> Lock. Two turns for one household must not interleave (they
# share run rows and, from Phase 3, a context cache). Keyed by household and
# never shared between them, which is the whole point.
_household_locks: dict[str, asyncio.Lock] = {}
# Strong references to in-flight turns. asyncio only holds a weak reference to
# a running Task, so without this the garbage collector may cancel a turn
# mid-flight — the failure mode is a run that stops silently at 'running'.
_in_flight: set[asyncio.Task] = set()


def _household_lock(household_id: str) -> asyncio.Lock:
    lock = _household_locks.get(household_id)
    if lock is None:
        lock = asyncio.Lock()
        _household_locks[household_id] = lock
    return lock


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _semaphore
    _semaphore = asyncio.Semaphore(MAX_CONCURRENT_TURNS)
    yield
    # Let anything still running finish before the pooled clients go away —
    # aclose_all() below would otherwise close connections a live turn is
    # using. This is the half of run_from_token._flush that MUST NOT run per
    # turn in a shared process.
    if _in_flight:
        await asyncio.gather(*list(_in_flight), return_exceptions=True)
    await drain_notifies()
    await aclose_all()


app = FastAPI(title="Pet Family Agent", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "in_flight": len(_in_flight), "max_concurrent": MAX_CONCURRENT_TURNS}


async def require_dispatch_key(x_agent_dispatch_key: str | None = Header(default=None)):
    """Rejects anything that isn't APIs. Unset key means unset on both sides
    (local dev without compose) — but if the service has one configured, a
    caller without it never reaches a turn."""
    if DISPATCH_KEY and x_agent_dispatch_key != DISPATCH_KEY:
        raise HTTPException(status_code=401, detail="Bad or missing dispatch key")


async def _run_turn(run_id: str, household_id: str, token: str, coro_factory) -> None:
    """One turn, start to finish, with every failure ending in a run the
    household can actually see.

    The MCP subprocess is spawned inside the loop stages this calls (see
    orchestrator's `async with MCPClient(...)`) and torn down with them, so it
    is per-run and carries exactly one household's token in its environment.
    That is not an oversight to optimize away: MCP/app/client.py's
    _auth_headers() reads AGENT_ACCESS_TOKEN from os.environ — a PROCESS
    global — so one MCP process is one identity, permanently. Pooling MCP
    across runs here would serve one household's tool calls under another
    household's token. Phase 4 (MCP over HTTP, token per request) is the only
    correct way to remove this spawn.
    """
    assert _semaphore is not None
    try:
        # Before the new work, not after: a run stranded by a previous kill is
        # showing this household a spinner right now. Never blocks the turn —
        # sweep_abandoned swallows its own failures. See its docstring.
        await turns.sweep_abandoned(household_id, token)
        async with _semaphore:
            async with _household_lock(household_id):
                await coro_factory()
    except Exception as exc:  # noqa: BLE001 — a failed turn is an outcome to record
        traceback.print_exc()
        await turns.mark_failed(run_id, token, str(exc))
    finally:
        # Per turn: yes. The notify tasks are what stop the chat window
        # spinning (see drain_notifies' docstring), and they must land before
        # this turn is considered done. This drains other turns' pending
        # notifies too — harmless, since waiting on an already-scheduled
        # notify costs nothing and never fails the turn.
        try:
            await drain_notifies()
        except Exception:  # noqa: BLE001 — teardown must not mask the outcome
            traceback.print_exc()


def _dispatch(run_id: str, household_id: str, token: str, coro_factory) -> None:
    task = asyncio.create_task(_run_turn(run_id, household_id, token, coro_factory))
    _in_flight.add(task)
    task.add_done_callback(_in_flight.discard)


class StartBody(BaseModel):
    goal: str
    household_id: str
    token: str


class ContinueBody(BaseModel):
    message: str
    household_id: str
    token: str


class ResolveBody(BaseModel):
    approval_id: str
    status: str
    household_id: str
    token: str


@app.post("/internal/runs/{run_id}/start", status_code=202, dependencies=[Depends(require_dispatch_key)])
async def start(run_id: str, body: StartBody):
    _dispatch(run_id, body.household_id, body.token, lambda: turns.start(run_id, body.goal, body.household_id, body.token))
    return {"status": "accepted", "run_id": run_id}


@app.post("/internal/runs/{run_id}/continue", status_code=202, dependencies=[Depends(require_dispatch_key)])
async def continue_run(run_id: str, body: ContinueBody):
    _dispatch(run_id, body.household_id, body.token, lambda: turns.continue_(run_id, body.message, body.token))
    return {"status": "accepted", "run_id": run_id}


@app.post("/internal/runs/{run_id}/resolve", status_code=202, dependencies=[Depends(require_dispatch_key)])
async def resolve(run_id: str, body: ResolveBody):
    _dispatch(
        run_id,
        body.household_id,
        body.token,
        lambda: turns.resolve(run_id, body.approval_id, body.status, body.token),
    )
    return {"status": "accepted", "run_id": run_id}


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("AGENT_SERVICE_PORT", "4002"))
    print(f"[agent-service] listening on :{port}, max {MAX_CONCURRENT_TURNS} concurrent turns", file=sys.stderr)
    uvicorn.run(app, host="0.0.0.0", port=port)
