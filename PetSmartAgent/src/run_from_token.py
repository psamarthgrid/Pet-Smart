"""One-shot entrypoint: run a single turn and exit.

No longer how the product dispatches work — that is service.py now, one
long-lived container instead of one `docker run` per message. This is kept as
the debugging escape hatch, unchanged in behaviour:

    docker run --rm --entrypoint python petfamily-agent \\
        run_from_token.py new <run_id> <goal> <household_id> <token>

Modes (first argv):
    new <run_id> <goal> <household_id> <token>
    continue <run_id> <message> <token>
    resolve <run_id> <approval_id> <status> <token>

The turn bodies themselves live in turns.py, shared with service.py so the
two paths can never drift. What is different here is only lifecycle: this
process owns the event loop and dies at the end of one turn, so it closes the
pooled HTTP clients on the way out. The service must not do that per turn —
see service.py's lifespan.

Every mode's run_id is created by the CALLER before this process is even
spawned (agent_runs.py's _create_run_row, for "new"; the run/approval already
existing, for the other two) — this process never creates a run_id of its own
and prints nothing for a caller to wait on.
"""
import asyncio
import sys
import traceback

import turns
from http_pool import aclose_all
from state.store import drain_notifies


async def _flush() -> None:
    """Finish the work that outlives the turn's own return, before this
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
    for step in (drain_notifies, aclose_all):
        try:
            await step()
        except Exception:  # noqa: BLE001 — teardown must not mask the run's outcome
            traceback.print_exc()


async def main() -> None:
    mode = sys.argv[1]
    run_id = None
    token = sys.argv[-1]

    try:
        if mode == "new":
            _, _, run_id, goal, household_id, token = sys.argv
            await turns.start(run_id, goal, household_id, token)

        elif mode == "continue":
            _, _, run_id, message, token = sys.argv
            await turns.continue_(run_id, message, token)

        elif mode == "resolve":
            _, _, run_id, approval_id, status, token = sys.argv
            await turns.resolve(run_id, approval_id, status, token)

        else:
            raise SystemExit(f"Unknown mode: {mode}")

    except Exception as exc:
        traceback.print_exc()
        if run_id:
            await turns.mark_failed(run_id, token, str(exc))
        raise

    finally:
        # Both paths, deliberately: mark_failed's own set_final_response /
        # set_status writes schedule notifies too, and the failure message is
        # the one the person most needs to actually arrive.
        await _flush()


if __name__ == "__main__":
    asyncio.run(main())
