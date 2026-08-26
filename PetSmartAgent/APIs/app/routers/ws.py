"""WebSocket endpoint for real-time run state updates."""
import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status, Query
from app import auth, ws_manager, db
from app.errors import ApiError

router = APIRouter()


async def _get_run_json_for_ws(run_id: str, user: auth.CurrentUser) -> dict:
    """Helper for WebSocket to fetch current run state (same as agent_runs._get_run_json)."""
    run = await db.fetchrow("SELECT * FROM agent.runs WHERE run_id = $1", run_id)
    if not run:
        raise ApiError(404, "Run not found")
    if run["household_id"] is not None and str(run["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this run")
    tasks = await db.fetch("SELECT * FROM agent.tasks WHERE run_id = $1 ORDER BY sequence, created_at", run_id)
    approvals = await db.fetch("SELECT * FROM agent.approvals WHERE run_id = $1 ORDER BY requested_at", run_id)
    return dict(run) | {"tasks": [dict(t) for t in tasks], "approvals": [dict(a) for a in approvals]}


@router.websocket("/ws/runs/{run_id}")
async def websocket_run_updates(
    websocket: WebSocket,
    run_id: str,
    token: str = Query(...),
) -> None:
    """
    WebSocket endpoint for real-time run state updates.

    Query params:
    - token: Bearer token from /auth/login

    Usage:
        ws = new WebSocket('ws://localhost:4000/ws/runs/{run_id}?token=<token>')
        ws.onmessage = (event) => {
            const update = JSON.parse(event.data)
            // update.type: 'state' (full state)
        }
    """
    try:
        user = auth.get_current_user_sync(token)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    try:
        run_json = await _get_run_json_for_ws(run_id, user)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    await ws_manager.add_connection(run_id, websocket, user.user_id)

    try:
        # Send initial state — use db._json_default to handle UUIDs
        await websocket.send_text(
            json.dumps({"type": "state", "data": run_json}, default=db._json_default)
        )

        while True:
            msg = await websocket.receive_text()
            # For now, just echo "got it". In the future, this could handle
            # commands like continue_run or send_message.
            await websocket.send_text(
                json.dumps({"type": "ack"}, default=db._json_default)
            )

    except WebSocketDisconnect:
        await ws_manager.remove_connection(run_id, websocket)
