"""WebSocket connection management for real-time run state updates.

## Why this is cross-process

`_connections` is per-process and always will be — a WebSocket belongs to the
process holding the socket, and no other process can write to it. But the
thing that *causes* an update no longer runs in the process holding the
socket: the agent posts its notify to whichever API listener it can reach,
while the browser is connected to :4000.

So a notify is not a broadcast, it is a **publish**: the receiving process
announces the run_id on a Postgres channel, and every API process — including
the one that received it — fans out to whatever local sockets it happens to
have for that run. Any process can receive the notify; the right sockets still
get the update.

Without this, pointing the agent at the agent-facing listener (:4001, the one
with no auth.router) would make live updates die silently while everything
still appeared to work: the notify would land in a process whose `_connections`
is empty, and the browser attached to :4000 would simply never hear anything.
That failure mode is why this exists, and it is also what makes running more
than one `api` replica possible at all.

Only the run_id travels on the channel. `pg_notify` truncates payloads at
8000 bytes and a run's JSON blows past that easily, so each process rebuilds
the payload for itself from the database.
"""
import asyncio
import json
from typing import Callable

import asyncpg
from fastapi import WebSocket

CHANNEL = "pet_family_run_updates"

# Global registry: run_id -> set of (websocket, user_id) tuples
_connections: dict[str, set[tuple[WebSocket, str]]] = {}
_lock = asyncio.Lock()

_listen_conn: asyncpg.Connection | None = None


async def add_connection(run_id: str, ws: WebSocket, user_id: str) -> None:
    """Register a new WebSocket client for a run."""
    async with _lock:
        if run_id not in _connections:
            _connections[run_id] = set()
        _connections[run_id].add((ws, user_id))


async def remove_connection(run_id: str, ws: WebSocket) -> None:
    """Unregister a WebSocket client."""
    async with _lock:
        if run_id in _connections:
            _connections[run_id] = {(w, u) for w, u in _connections[run_id] if w is not ws}
            if not _connections[run_id]:
                del _connections[run_id]


async def publish(run_id: str) -> None:
    """Announce that a run changed, to every API process.

    Fire-and-forget by design: a failure to publish must not fail the mutation
    that already happened. The cost of a dropped notify is a chat window that
    updates late, which is strictly better than a booking that reports failure
    after succeeding.
    """
    from app import db  # local import — db imports nothing from here, but this keeps it that way

    try:
        await db.execute("SELECT pg_notify($1, $2)", CHANNEL, str(run_id))
    except Exception as err:  # noqa: BLE001
        print(f"[ws] publish failed for run {run_id}: {err}")


async def _fan_out(run_id: str) -> None:
    """Build the run payload once and send it to this process's own sockets.

    Returns immediately when this process holds no sockets for the run, which
    is the common case with several processes listening — only one of them
    usually has the browser attached.
    """
    async with _lock:
        connections = _connections.get(run_id, set()).copy()
    if not connections:
        return

    from app import db
    from app.routers.agent_runs import get_run_json_unchecked

    try:
        payload = await get_run_json_unchecked(run_id)
    except Exception as err:  # noqa: BLE001
        print(f"[ws] could not build payload for run {run_id}: {err}")
        return

    await broadcast_update(run_id, {"type": "state", "data": payload})


def _on_notify(conn, pid, channel, payload) -> None:
    """asyncpg calls this synchronously from its protocol callback, so the
    real work has to be handed to a task rather than awaited here."""
    task = asyncio.create_task(_fan_out(payload))
    _listener_tasks.add(task)
    task.add_done_callback(_listener_tasks.discard)


# Strong refs: asyncio only weakly references running tasks, so without this a
# fan-out can be garbage collected mid-send.
_listener_tasks: set[asyncio.Task] = set()


async def start_listener() -> None:
    """Begin listening for run updates from any API process. Called once per
    process, from the FastAPI lifespan.

    A failure here is logged rather than raised: the API is still fully
    functional without live updates, and refusing to boot over a degraded
    WebSocket path would be a worse outcome than a chat window that needs a
    refresh.
    """
    global _listen_conn
    from app import db

    try:
        _listen_conn = await db.dedicated_connection()
        await _listen_conn.add_listener(CHANNEL, _on_notify)
    except Exception as err:  # noqa: BLE001
        print(f"[ws] LISTEN unavailable, live updates will not cross processes: {err}")
        _listen_conn = None


async def stop_listener() -> None:
    global _listen_conn
    if _listen_conn is None:
        return
    try:
        await _listen_conn.remove_listener(CHANNEL, _on_notify)
        await _listen_conn.close()
    except Exception:  # noqa: BLE001 — teardown
        pass
    _listen_conn = None


async def broadcast_update(run_id: str, update: dict) -> None:
    """Send an update to this process's clients watching a run.

    Local only, deliberately — `publish` is what reaches the other processes.
    """
    from app import db  # Import here to avoid circular imports

    async with _lock:
        connections = _connections.get(run_id, set()).copy()

    # Serialize once with UUID support, send to all clients
    try:
        message = json.dumps(update, default=db._json_default)
    except Exception:
        return

    dead_connections = set()
    for ws, _ in connections:
        try:
            await ws.send_text(message)
        except Exception:
            dead_connections.add((ws, None))

    for ws, _ in dead_connections:
        await remove_connection(run_id, ws)
