"""WebSocket endpoint for real-time run state updates."""
import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status, Query
from app import auth, ws_manager, db
from app.routers.agent_runs import _get_run_json

router = APIRouter()

# The initial state this endpoint sends deliberately reuses agent_runs'
# _get_run_json — the very same builder notify_run broadcasts on every
# mutation — rather than keeping a second copy of the query here. There used
# to be a local `_get_run_json_for_ws` whose docstring claimed it was "the
# same as agent_runs._get_run_json"; it had since drifted, missing
# `questions` (so a clarifying question never appeared until some later
# mutation happened to trigger a notify) and then `messages`. One builder
# means the payload on connect can't disagree with the payload on update.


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
        run_json = await _get_run_json(run_id, user)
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
