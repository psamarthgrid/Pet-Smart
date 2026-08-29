"""Manual entrypoint for exercising the inner loop without a real channel/UI
in front of it yet. See src/INNER_LOOP.md and GATEWAY.md "Trying it out" for
full examples.

    python cli.py run "get us ready for the trip next week" --email demo@example.com --password DemoPass123!
    python cli.py show <run_id> --email ... --password ...
    python cli.py continue <run_id> "and can she get a bath before we go?" --email ... --password ...
    python cli.py approve <run_id> <approval_id> --email ... --password ...   # stands in for a human tapping "Approve"
    python cli.py reject <run_id> <approval_id> --email ... --password ...
    python cli.py resume <run_id> --email ... --password ...                 # picks the run back up after approve/reject

Every command needs real credentials now (see GATEWAY.md) — there is no
--loyalty-id shortcut anymore. Sign up first if you don't have an account:
    python cli.py signup you@example.com yourpassword

Scope note on the actor claim (APIs/app/auth.py, Policy vs Skill plan): the
token this file gets from login()/signup() always carries actor="human", and
is passed to InnerLoop as-is — deliberately, not an oversight. That claim
exists to distinguish the real chat path (APIs/app/routers/agent_runs.py
mints a separate actor="agent" token before spawning the loop) from the
household's own login, so a policy route can refuse the agent regardless of
what MCP tools happen to expose. This file requires a real password at the
terminal every time — there's no chat history or autonomous trigger that
could ever reach it — so the operator running it *is* the human, and giving
its own driven loop an "agent" token would misrepresent who's actually
acting. If this ever grows a mode that runs unattended, that mode should
mint an agent token the same way agent_runs.py does, not inherit this one.
"""

import argparse
import asyncio
import json

import auth_client
from loop.orchestrator import InnerLoop
from run_from_token import _flush
from state.models import RunState
from state.store import StateStore
from triggers.chat import from_chat_message
from triggers.scheduled import from_scheduled_routine


def _print_run(run: RunState) -> None:
    print(f"\nrun_id: {run.run_id}")
    print(f"status: {run.status}")
    print(f"goal:   {run.goal}\n")
    print("tasks:")
    for t in run.tasks:
        print(f"  [{t.status:16}] {t.description}")
        if t.tool_name:
            print(f"                     tool: {t.tool_name}  input: {json.dumps(t.tool_input)}")
        if t.result is not None:
            print(f"                     result: {json.dumps(t.result)[:200]}")
    if run.approvals:
        print("\napprovals:")
        for a in run.approvals:
            pending_action_id = None
            task = next((t for t in run.tasks if t.task_id == a.task_id), None)
            if task and isinstance(task.result, dict):
                pending_action_id = task.result.get("pending_action_id")
            print(f"  [{a.status:9}] approval_id={a.approval_id}  pending_action_id={pending_action_id}  {a.reason}")
    if run.final_response:
        print(f"\nfinal_response:\n  {run.final_response}")
    print()


async def cmd_signup(args) -> None:
    result = await auth_client.signup(args.email, args.password, contact_name=args.name, treats_loyalty_id=args.loyalty_id)
    print(f"Signed up. household_id={result['household_id']}")


async def cmd_run(args) -> None:
    login = await auth_client.login(args.email, args.password)
    trigger = from_chat_message(args.goal, household_id=login["household_id"])
    run = await InnerLoop().run(trigger, login["access_token"])
    _print_run(run)


async def cmd_scheduled(args) -> None:
    login = await auth_client.login(args.email, args.password)
    trigger = from_scheduled_routine(args.routine, login["household_id"])
    run = await InnerLoop().run(trigger, login["access_token"])
    _print_run(run)


async def cmd_continue(args) -> None:
    login = await auth_client.login(args.email, args.password)
    run = await InnerLoop().continue_run(args.run_id, args.message, login["access_token"])
    _print_run(run)


async def cmd_resume(args) -> None:
    login = await auth_client.login(args.email, args.password)
    run = await InnerLoop().resume(args.run_id, login["access_token"])
    _print_run(run)


async def cmd_show(args) -> None:
    login = await auth_client.login(args.email, args.password)
    run = await RunState.load(StateStore(login["access_token"]), args.run_id)
    _print_run(run)


async def _resolve_and_approve(args, status: str) -> None:
    """Approving/rejecting is two separate resolutions, both needed:
    1. The real gateway.pending_actions row (app/gateway.py) — this is what
       actually performs (or permanently skips) the held mutation.
    2. This run's own agent.approvals row — this run's bookkeeping (needed
       for resume() to know it's no longer waiting).
    Pet Family Docs/outer-loop/gateway/00: "no charge fires... until a real
    yes comes back" — step 1 is that yes; step 2 is just so this process
    remembers it happened.
    """
    login = await auth_client.login(args.email, args.password)
    store = StateStore(login["access_token"])
    run = await RunState.load(store, args.run_id)

    approval = next((a for a in run.approvals if a.approval_id == args.approval_id), None)
    if not approval:
        print(f"No approval {args.approval_id} on run {args.run_id}")
        return
    task = next((t for t in run.tasks if t.task_id == approval.task_id), None)
    pending_action_id = task.result.get("pending_action_id") if task and isinstance(task.result, dict) else None

    if pending_action_id:
        gateway_row = await store.resolve_gateway_pending_action(pending_action_id, status=status)
        # Without this, the task's stored result stays frozen at
        # {"status": "pending_approval", ...} forever — verified live that
        # summarize() then describes an already-approved, already-executed
        # redemption as still "pending" your OK, because that's the only
        # evidence it had. The gateway's response here carries the real
        # outcome (the executor's actual return value on approval, or just
        # the resolved status on rejection) — write that back as the task's
        # evidence instead of leaving the stale pre-resolution snapshot.
        if task:
            await store.update_task(task.task_id, result=gateway_row.get("result") or {"status": gateway_row["status"], "reason": gateway_row["reason"]})
    else:
        print("Warning: no pending_action_id found on the task's result — only resolving this run's own bookkeeping.")

    await store.resolve_approval(args.approval_id, status=status)
    print(f"{status.capitalize()} {args.approval_id}. Run `python cli.py resume {args.run_id} --email ... --password ...` to continue.")


async def cmd_approve(args) -> None:
    await _resolve_and_approve(args, "approved")


async def cmd_reject(args) -> None:
    await _resolve_and_approve(args, "rejected")


def _add_auth_args(parser) -> None:
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_signup = sub.add_parser("signup", help="Create a new login + household")
    p_signup.add_argument("email")
    p_signup.add_argument("password")
    p_signup.add_argument("--name", dest="name", default=None, help="Contact name for a brand-new household")
    p_signup.add_argument("--loyalty-id", default=None, help="Link to an existing household by Treats loyalty ID instead")
    p_signup.set_defaults(fn=cmd_signup)

    p_run = sub.add_parser("run", help="Start a new run from a chat-style goal")
    p_run.add_argument("goal")
    _add_auth_args(p_run)
    p_run.set_defaults(fn=cmd_run)

    p_sched = sub.add_parser("scheduled", help="Start a new run from a named scheduled routine")
    p_sched.add_argument("routine", help="e.g. monthly_restock, grooming_day")
    _add_auth_args(p_sched)
    p_sched.set_defaults(fn=cmd_scheduled)

    p_cont = sub.add_parser("continue", help="Add a new message to an existing run")
    p_cont.add_argument("run_id")
    p_cont.add_argument("message")
    _add_auth_args(p_cont)
    p_cont.set_defaults(fn=cmd_continue)

    p_resume = sub.add_parser("resume", help="Pick a paused run back up after its approval(s) resolve")
    p_resume.add_argument("run_id")
    _add_auth_args(p_resume)
    p_resume.set_defaults(fn=cmd_resume)

    p_show = sub.add_parser("show", help="Print a run's current state")
    p_show.add_argument("run_id")
    _add_auth_args(p_show)
    p_show.set_defaults(fn=cmd_show)

    p_approve = sub.add_parser("approve", help="Stand-in for a human approving a pending action")
    p_approve.add_argument("run_id")
    p_approve.add_argument("approval_id")
    _add_auth_args(p_approve)
    p_approve.set_defaults(fn=cmd_approve)

    p_reject = sub.add_parser("reject", help="Stand-in for a human rejecting a pending action")
    p_reject.add_argument("run_id")
    p_reject.add_argument("approval_id")
    _add_auth_args(p_reject)
    p_reject.set_defaults(fn=cmd_reject)

    args = parser.parse_args()

    async def _run_and_flush() -> None:
        # Same teardown contract as run_from_token._flush, and for the same
        # reason: notify_run is fire-and-forget now, and asyncio.run() cancels
        # whatever is still pending the instant this returns. The CLI's own
        # output doesn't depend on those broadcasts, but a browser watching
        # the same run does.
        try:
            await args.fn(args)
        finally:
            await _flush()

    asyncio.run(_run_and_flush())


if __name__ == "__main__":
    main()
