"""Standalone entrypoint spawned by APIs' /agent/chat, /agent/runs/{id}/
continue, and /agent/approvals/{id}/resolve endpoints (see
app/routers/agent_runs.py) — the web frontend already has a valid bearer
token from login, so this skips auth_client entirely and drives the inner
loop directly with it.

Modes (first argv):
    new <run_id> <goal> <household_id> <token>
    continue <run_id> <message> <token>
    resolve <run_id> <approval_id> <status> <token>

Every mode's run_id is created by the CALLER before this process is even
spawned (agent_runs.py's _create_run_row, for "new"; the run/approval
already existing, for the other two) — this process never creates a run_id
of its own and prints nothing for the spawning process to wait on. That's
deliberate: reading this process's stdout from inside the FastAPI request
handler that spawns it turned out to be exactly the fragile part (see
agent_runs.py's _spawn_agent_container docstring) — removing the need for
a handshake was the fix, not making the handshake more robust.
"""
import asyncio
import sys
import traceback

from http_pool import aclose_all
from loop.orchestrator import InnerLoop
from state.store import StateStore, drain_notifies
from state.models import RunState
from triggers.chat import from_chat_message


async def _flush() -> None:
    """Finish the work that outlives the loop's own return, before this
    one-shot process disappears.

    Order matters: notifies first, connections second — the pending notify
    tasks send over the pooled client, so closing it first would kill exactly
    the broadcasts we're waiting on. See state.store.drain_notifies for why
    dropping them is user-visible (a chat window that spins forever) rather
    than merely untidy.

    Neither step may raise: by the time this runs the turn has already
    happened and its state is already persisted, so a teardown failure must
    not convert a successful run into a failed one.
    """
    try:
        await drain_notifies()
    except Exception:  # noqa: BLE001 — teardown must not mask the run's outcome
        traceback.print_exc()
    try:
        await aclose_all()
    except Exception:  # noqa: BLE001 — same
        traceback.print_exc()


async def _resolve_and_resume(run_id: str, approval_id: str, status: str, token: str) -> None:
    """Mirrors cli.py's _resolve_and_approve: resolving an approval is two
    separate writes (the real gateway.pending_actions row that actually
    performs or permanently skips the held mutation, and this run's own
    bookkeeping row) plus refreshing the task's evidence with the gateway's
    real outcome — see GATEWAY.md "Evidence staleness" — before resuming the
    loop past its pause point."""
    store = StateStore(token)
    run = await RunState.load(store, run_id)

    approval = next((a for a in run.approvals if a.approval_id == approval_id), None)
    if not approval:
        raise SystemExit(f"No approval {approval_id} on run {run_id}")

    task = next((t for t in run.tasks if t.task_id == approval.task_id), None)
    pending_action_id = task.result.get("pending_action_id") if task and isinstance(task.result, dict) else None

    if pending_action_id:
        gateway_row = await store.resolve_gateway_pending_action(pending_action_id, status=status)
        if task:
            await store.update_task(
                task.task_id,
                result=gateway_row.get("result") or {"status": gateway_row["status"], "reason": gateway_row["reason"]},
            )

    await store.resolve_approval(approval_id, status=status)
    await InnerLoop().resume(run_id, token)


async def _mark_failed(run_id: str, token: str, error: str) -> None:
    """Last-resort safety net: this process is fully detached from
    whoever's watching the browser tab. Without this, ANY unhandled
    exception here (a hallucinated non-UUID pet_id causing an asyncpg.
    DataError on task creation was a real one we hit) leaves the run stuck
    at status='running' forever — the frontend's spinner never stops and
    there is no error to show, which is worse than surfacing the failure."""
    try:
        store = StateStore(token)
        run = await RunState.load(store, run_id)
        await run.set_final_response(f"Something went wrong while working on this: {error}")
        await run.set_status("failed")
    except Exception:
        # If even this fails (DB down, token expired mid-run, ...), there's
        # nothing left to do but let the real traceback below explain why.
        pass


async def main() -> None:
    mode = sys.argv[1]
    run_id = None
    token = sys.argv[-1]

    try:
        if mode == "new":
            _, _, run_id, goal, household_id, token = sys.argv
            trigger = from_chat_message(goal, household_id=household_id)
            await InnerLoop().run_existing(run_id, trigger, token)

        elif mode == "continue":
            _, _, run_id, message, token = sys.argv
            await InnerLoop().continue_run(run_id, message, token)

        elif mode == "resolve":
            _, _, run_id, approval_id, status, token = sys.argv
            await _resolve_and_resume(run_id, approval_id, status, token)

        else:
            raise SystemExit(f"Unknown mode: {mode}")

    except Exception as exc:
        traceback.print_exc()
        if run_id:
            await _mark_failed(run_id, token, str(exc))
        raise

    finally:
        # Both paths, deliberately: _mark_failed's own set_final_response /
        # set_status writes schedule notifies too, and the failure message is
        # the one the person most needs to actually arrive.
        await _flush()


if __name__ == "__main__":
    asyncio.run(main())
