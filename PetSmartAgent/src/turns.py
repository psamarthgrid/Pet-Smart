"""The three things that can be asked of the inner loop, in one place.

Extracted from run_from_token.py so the long-running service (service.py) and
the one-shot debugging entrypoint (run_from_token.py) drive the loop through
exactly the same code. They differ only in lifecycle — who owns the event
loop, and when the pooled HTTP clients get closed — never in what a turn does.

Nothing here is process-global. Every function takes the run's own token and
builds its own StateStore, which is what lets the service run turns for
different households concurrently in one process: the token is a local, and
APIs re-checks it (require_household_match) on every request regardless.
"""

import sys
import traceback
from datetime import datetime, timedelta, timezone

from loop.orchestrator import InnerLoop
from state.models import RunState
from state.store import StateStore
from triggers.chat import from_chat_message

# Safe to share across runs and households: its two attributes are a
# ModelRouter and a SandboxExecutor, both of which hold only config and
# per-call state (see InnerLoop's own docstring, "cheap to create and safe to
# reuse across runs"). Kept as one instance so the service doesn't rebuild it
# per turn.
_loop = InnerLoop()


async def start(run_id: str, goal: str, household_id: str, token: str) -> None:
    await _loop.run_existing(run_id, from_chat_message(goal, household_id=household_id), token)


async def continue_(run_id: str, message: str, token: str) -> None:
    await _loop.continue_run(run_id, message, token)


async def resolve(run_id: str, approval_id: str, status: str, token: str) -> None:
    """Resolving an approval is two separate writes (the real
    gateway.pending_actions row that actually performs or permanently skips the
    held mutation, and this run's own bookkeeping row) plus refreshing the
    task's evidence with the gateway's real outcome — see GATEWAY.md "Evidence
    staleness" — before resuming the loop past its pause point."""
    store = StateStore(token)
    run = await RunState.load(store, run_id)

    approval = next((a for a in run.approvals if a.approval_id == approval_id), None)
    if not approval:
        raise ValueError(f"No approval {approval_id} on run {run_id}")

    task = next((t for t in run.tasks if t.task_id == approval.task_id), None)
    pending_action_id = task.result.get("pending_action_id") if task and isinstance(task.result, dict) else None

    if pending_action_id:
        try:
            gateway_row = await store.resolve_gateway_pending_action(pending_action_id, status=status)
        except Exception as err:  # noqa: BLE001 — see below
            # Reaching here means the resolve call itself failed — the action
            # was already resolved, the id is unknown, the API is unreachable.
            # The mutation genuinely did not happen, so record that on the task
            # and let the loop replan, rather than letting it escape into
            # service.py's crash net and end the whole run with a raw HTTP
            # status in the chat window.
            gateway_row = {"status": "failed", "reason": str(err), "result": {"error": str(err)}}

        outcome = gateway_row.get("status")
        evidence = gateway_row.get("result") or {"status": outcome, "reason": gateway_row.get("reason")}

        if task:
            if outcome == "failed":
                # Status too, not just the result. Without it resume() below
                # sees a task still sitting in awaiting_approval with an
                # APPROVED approval and flips it to `done` — reporting a
                # booking that the world refused as a booking that happened.
                # Setting it here takes the task out of
                # run.awaiting_approval_tasks, so resume() leaves it alone and
                # the loop treats it exactly like any other failed tool call:
                # a real outcome, with a reason, to plan around.
                await store.update_task(task.task_id, status="failed", result=evidence)
            else:
                await store.update_task(task.task_id, result=evidence)

    # The approval records what the HUMAN decided, which is unchanged by
    # whether the world then accepted it. The action's own success or failure
    # lives on the task and on gateway.pending_actions.
    await store.resolve_approval(approval_id, status=status)
    await _loop.resume(run_id, token)


# How long a run may sit at status='running' without being touched before it
# is treated as abandoned. Deliberately far longer than any real turn: the
# measured pathological case was ~56s, and MAX_PLAN_ITERATIONS caps it, so 15
# minutes cannot catch a live run even on a very slow local model. A generous
# threshold is also what makes this safe to run from several service replicas
# at once — none of them can reach another's in-flight work.
_ABANDONED_AFTER = timedelta(minutes=15)


async def sweep_abandoned(household_id: str, token: str) -> int:
    """Fail runs this household left stuck at 'running', and say how many.

    mark_failed covers a turn that RAISES. It cannot cover a turn whose whole
    process disappears — SIGKILL, an OOM kill, `docker compose down` escalating
    past its grace period — because nothing is left alive to write the row.
    Verified: SIGKILL mid-turn leaves status='running' permanently, and since
    the frontend is WebSocket-only with no polling fallback, that is a spinner
    that never stops.

    That failure mode is not new (a killed one-shot container stranded its run
    the same way) but it IS worse now, because one kill can strand every turn
    the service had in flight rather than exactly one.

    Swept lazily, on dispatch, rather than at startup: the service holds no
    credentials of its own, and every route here is household-scoped by the
    caller's token. So a household's abandoned runs are cleaned up the next
    time that household does anything — which is also the first moment anyone
    could notice them.
    """
    try:
        store = StateStore(token)
        running = await store.list_runs(status="running", limit=50)
        cutoff = datetime.now(timezone.utc) - _ABANDONED_AFTER
        swept = 0
        for row in running:
            updated = row.get("updated_at") or row.get("created_at")
            if isinstance(updated, str):
                updated = datetime.fromisoformat(updated)
            if updated is None or updated.tzinfo is None:
                continue
            if updated >= cutoff:
                continue
            await store.update_run(
                str(row["run_id"]),
                status="failed",
                final_response="This run was interrupted before it could finish. Please try again.",
            )
            swept += 1
        if swept:
            print(f"[sweep] failed {swept} abandoned run(s) for household {household_id}", file=sys.stderr)
        return swept
    except Exception as err:  # noqa: BLE001 — housekeeping must never block a turn
        print(f"[sweep] skipped: {err}", file=sys.stderr)
        return 0


async def mark_failed(run_id: str, token: str, error: str) -> None:
    """Last-resort safety net. Whoever asked for this turn is not waiting on
    it — the one-shot process is detached, and the service returned 202 long
    ago. Without this, ANY unhandled exception (a hallucinated non-UUID pet_id
    causing an asyncpg.DataError on task creation was a real one we hit) leaves
    the run stuck at status='running' forever: the frontend's spinner never
    stops and there is no error to show, which is worse than surfacing the
    failure."""
    try:
        store = StateStore(token)
        run = await RunState.load(store, run_id)
        await run.set_final_response(f"Something went wrong while working on this: {error}")
        await run.set_status("failed")
    except Exception:  # noqa: BLE001
        # If even this fails (DB down, token expired mid-run, ...), there's
        # nothing left to do but let the caller's traceback explain why.
        traceback.print_exc()
