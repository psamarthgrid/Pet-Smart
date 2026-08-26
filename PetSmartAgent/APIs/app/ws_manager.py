"""WebSocket connection management for real-time run state updates."""
import asyncio
import json
from typing import Callable

from fastapi import WebSocket

# Global registry: run_id -> set of (websocket, user_id) tuples
_connections: dict[str, set[tuple[WebSocket, str]]] = {}
_lock = asyncio.Lock()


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


async def broadcast_update(run_id: str, update: dict) -> None:
    """Send an update to all clients watching a run."""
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
