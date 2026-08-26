import sys

from loop import goal as goal_stage
from loop.act import act
from loop.answer import answer
from loop.context import gather_context
from loop.observe import observe
from loop.plan import _is_question, plan, route
from loop.summarize import summarize
from mcp_client.client import MCPClient
from models.router import ModelRouter
from models.tracing import set_iteration, set_trace_context
from policy.identity import IdentityScope
from sandbox.executor import SandboxExecutor
from state.models import RunState
from state.store import StateStore
from triggers.base import Trigger

# Safety valve, not something the docs call for explicitly: caps how many
# Plan/Act/Observe passes one run can take before it's forced to wrap up
# with whatever it has, so a model that keeps finding "one more thing" can't
# turn one request into an unbounded bill. See src/INNER_LOOP.md.
MAX_PLAN_ITERATIONS = 8


def _normalize_description(text: str) -> str:
    return " ".join((text or "").lower().split())


def _existing_task_summary(task) -> dict:
    """What Plan gets told about work already done this run.

    The error text matters as much as the status. Without it the planner sees
    only "failed" and has no way to tell a transient failure it should retry
    from a dead end it should route around — which is exactly how a run ends
    up proposing the same impossible task until the iteration cap stops it.
    Truncated because some tool errors carry a whole response body, and the
    planner needs the reason, not the payload."""
    summary = {"description": task.description, "status": task.status}
    if task.status == "failed" and isinstance(task.result, dict):
        error = task.result.get("error")
        if error:
            summary["error"] = str(error)[:400]
    return summary


def _all_already_attempted(proposed: list[dict], existing_tasks) -> bool:
    """True when every proposed task duplicates one that already ran and
    failed. Compared on normalized description because that's the only field
    the planner reliably reproduces verbatim across passes — tool_input in
    particular often differs cosmetically between two attempts at the same
    thing."""
    attempted = {
        _normalize_description(t.description) for t in existing_tasks if t.status in ("failed", "done", "skipped")
    }
    if not attempted:
        return False
    return all(_normalize_description(p.get("description", "")) in attempted for p in proposed)


class InnerLoop:
    """Goal -> Context -> Plan -> Act -> Observe -> (repeat), per
    Pet Family Docs/inner-loop/01 - The Five Stages.md. One InnerLoop
    instance is cheap to create (its dependencies are all just config/HTTP
    clients) and safe to reuse across runs.

    Every method below takes an `access_token` (see auth_client.login()) and
    threads it into MCPClient — that token, not anything this process
    decides, is what scopes every tool call to one household. There is no
    local PolicyGate anymore (see loop/act.py) — the real policy engine and
    identity boundary live in APIs/app/gateway.py and APIs/app/auth.py, per
    GATEWAY.md.
    """

    def __init__(self):
        self.router = ModelRouter()
        self.sandbox = SandboxExecutor()

    async def run(self, trigger: Trigger, access_token: str, on_created=None) -> RunState:
        """on_created, if given, is awaited with the new RunState immediately
        after its row exists — before Context/Plan/Act, which can take
        minutes with a local model. cli.py's `run` command is the remaining
        caller that needs this (it has no separate process able to
        pre-create the row and hand the id back before the whole run
        finishes — it just wants to print the id as soon as it exists).
        APIs' /agent/chat no longer uses this path — see run_existing below,
        and _create_run_row in APIs/app/routers/agent_runs.py, which is what
        creating the row a step earlier actually buys: the run_id can be
        returned to the HTTP caller, and the container spawned, without
        anything needing to synchronize with the child process at all."""
        g = goal_stage.intake(trigger)
        store = StateStore(access_token)
        run = await RunState.create(
            store, household_id=g.household_id, goal=g.text, trigger_type=trigger.type, trigger_source=trigger.source
        )
        if on_created is not None:
            await on_created(run)

        # Arm LLM tracing for this run. Everything the router hands out from
        # here on records into agent.llm_calls (see models/tracing.py) —
        # which is why no loop stage below has any tracing code in it.
        set_trace_context(run.run_id, store)

        await run.set_activity("Looking up your household and pets...")

        async with MCPClient(access_token=access_token) as mcp:
            tools = await mcp.list_tools()
            context = await gather_context(mcp, g.household_id)
            await run.set_context(context)

            pet_ids = [p["profile"]["pet_id"] for p in context["pets"]]
            identity = IdentityScope(g.household_id, pet_ids)

            await self._loop_body(g, run, mcp, identity, tools)

        return run

    async def run_existing(self, run_id: str, trigger: Trigger, access_token: str) -> RunState:
        """Identical to run() minus RunState.create() and on_created — the
        row already exists by the time this is called (APIs/app/routers/
        agent_runs.py's start_chat creates it before spawning the container
        at all, specifically so nothing here needs to hand a freshly-minted
        id back to anyone). This is what makes the container's spawn
        genuinely fire-and-forget: the caller never has to read this
        process's output to learn its own run_id."""
        g = goal_stage.intake(trigger)
        store = StateStore(access_token)
        run = await RunState.load(store, run_id)
        set_trace_context(run.run_id, store)

        await run.set_activity("Looking up your household and pets...")

        async with MCPClient(access_token=access_token) as mcp:
            tools = await mcp.list_tools()
            context = await gather_context(mcp, g.household_id)
            await run.set_context(context)

            pet_ids = [p["profile"]["pet_id"] for p in context["pets"]]
            identity = IdentityScope(g.household_id, pet_ids)

            await self._loop_body(g, run, mcp, identity, tools)

        return run

    async def continue_run(self, run_id: str, new_message: str, access_token: str) -> RunState:
        """A new task shows up mid-conversation ('...and can she get a bath
        before we go?') — Pet Family Docs/inner-loop/03 - Worked Example.md.
        Re-enters Plan with the existing context rather than re-running
        Context from scratch, which is what makes it a continuation and not
        a new request."""
        store = StateStore(access_token)
        run = await RunState.load(store, run_id)
        g = goal_stage.Goal(text=run.goal, household_id=run.household_id)

        set_trace_context(run.run_id, store)

        followups = run.context.get("follow_up_messages", []) + [new_message]
        await run.set_context({**run.context, "follow_up_messages": followups})
        if run.status in ("completed", "failed"):
            await run.set_status("running")
        await run.set_activity("Reading your follow-up...")

        async with MCPClient(access_token=access_token) as mcp:
            tools = await mcp.list_tools()
            pet_ids = [p["profile"]["pet_id"] for p in run.context["pets"]]
            identity = IdentityScope(run.household_id, pet_ids)
            await self._loop_body(g, run, mcp, identity, tools)

        return run

    async def resume(self, run_id: str, access_token: str) -> RunState:
        """'Wakes back up when the thing it's waiting for actually happens'
        — Pet Family Docs/inner-loop/04 - Iteration and Long-Running
        Workflows.md. Call this after both the real gateway.pending_actions
        row AND this run's own agent.approvals row have been resolved (see
        cli.py's approve/reject commands, which do both) — nothing polls;
        something outside this process (the outer loop's approval UI, not
        built yet) is expected to call this when a human actually responds."""
        store = StateStore(access_token)
        run = await RunState.load(store, run_id)
        g = goal_stage.Goal(text=run.goal, household_id=run.household_id)

        set_trace_context(run.run_id, store)

        if run.pending_approvals:
            return run  # still waiting — nothing to resume yet

        for task in run.awaiting_approval_tasks:
            approval = next((a for a in run.approvals if a.task_id == task.task_id), None)
            if approval and approval.status == "approved":
                await run.update_task(task.task_id, status="done")
            elif approval and approval.status == "rejected":
                await run.update_task(task.task_id, status="skipped")

        await run.set_status("running")
        await run.set_activity("Picking back up after your decision...")

        async with MCPClient(access_token=access_token) as mcp:
            tools = await mcp.list_tools()
            pet_ids = [p["profile"]["pet_id"] for p in run.context["pets"]]
            identity = IdentityScope(run.household_id, pet_ids)
            await self._loop_body(g, run, mcp, identity, tools)

        return run

    # --- internal ---------------------------------------------------------

    async def _try_answer_from_context(self, g, run: RunState, routing: dict) -> bool:
        """A pure question gets answered from the context already gathered,
        with no Plan, no Act and no tool call at all. Returns True if it was
        answered and the run is finished.

        Falling through on `answered: false` is the important half. A question
        whose answer genuinely isn't in the context ("what's my order status?")
        still goes through the normal loop and gets looked up properly — this
        only short-circuits when the answer is already in hand.

        Safe by construction rather than by instruction: this path reaches no
        tool, so it cannot mutate anything regardless of what the model
        decides. The gateway isn't bypassed; there is simply nothing for it to
        gate. If triage ever misclassifies a real request as a question, the
        cost is a wrong-shaped reply, never an unauthorized action.
        """
        if not _is_question(routing):
            return False

        await run.set_activity("Looking that up in what I already know...")
        result = await answer(g, run, self.router)
        if not result["answered"]:
            # Not a failure — the answer isn't in context, so do it the long
            # way. Worth recording: this is the branch that decides whether a
            # question was cheap or expensive.
            print(f"[answer] not in context, falling through to Plan: {result['reason']}", file=sys.stderr)
            return False

        await run.set_final_response(result["response"])
        await run.set_status("completed")
        return True

    async def _loop_body(self, g, run: RunState, mcp: MCPClient, identity: IdentityScope, tools: list[dict]) -> None:
        tool_schemas = {t["name"]: t["input_schema"] for t in tools}

        # Once per entry, not once per iteration. Routing reads only the goal
        # and the live follow-up message, neither of which changes between
        # iterations — traces measured 8 identical route calls costing 14-17s
        # on a single run. See loop/plan.route.
        await run.set_activity("Working out what you're asking for...")
        routing = await route(g, run.context, self.router)

        if await self._try_answer_from_context(g, run, routing):
            return

        for iteration in range(MAX_PLAN_ITERATIONS):
            set_iteration(iteration)
            await run.set_activity("Planning the steps...")
            existing = [_existing_task_summary(t) for t in run.tasks]
            proposed = await plan(g, run.context, existing, tools, self.router, routing=routing)

            # A Plan pass that only re-proposes work already tried and failed
            # is the loop spinning, not making progress. Observed live: a
            # single unachievable goal produced the SAME task with the same
            # failure eight times running, burning 25 LLM calls and 56s before
            # MAX_PLAN_ITERATIONS finally stopped it — the planner kept
            # re-proposing because a repeat looks identical to a fresh idea
            # from inside one iteration. Stop as soon as a pass adds nothing
            # new, and let summarize report honestly on what did happen.
            if proposed and _all_already_attempted(proposed, run.tasks):
                await run.set_activity("That approach isn't working — wrapping up.")
                break

            new_tasks = []
            for p in proposed:
                # Plan's pet_id is model output, not a real pet reference yet
                # — a hallucinated value here (wrong id, a pet's *name*
                # instead of its id, anything not actually one of this
                # household's pets) previously reached the DB as-is and
                # crashed the whole run with an unhandled asyncpg.DataError
                # on a plain string like "Bella". Same category of mistake
                # as the tool_input pet_id issue _normalize_tool_input
                # guards against in act.py — this is the create-time half of
                # that same guard.
                proposed_pet_id = p.get("pet_id")
                pet_id = proposed_pet_id if proposed_pet_id in identity.pet_ids else None

                task = await run.add_task(
                    p["description"],
                    tool_name=p.get("tool_name"),
                    tool_input=p.get("tool_input") or {},
                    pet_id=pet_id,
                )
                new_tasks.append(task)

            pending = run.pending_tasks
            if not pending:
                break  # Plan found nothing new and nothing was left queued

            # Act on the whole batch before checking for a pause — per the
            # worked example, all three actions actually complete and only
            # the one that crosses the threshold gets held; it doesn't stop
            # short of doing the others just because one needs approval.
            acted = []
            for task in pending:
                await run.set_activity(f"Working on: {task.description}")
                await act(run, task, mcp, identity, self.sandbox, tool_schemas)
                acted.append(task)

            if run.awaiting_approval_tasks:
                # Pause the whole run here — per the Iteration/Long-Running
                # doc, don't keep looping while waiting on a human.
                # resume() picks this back up once it's resolved.
                await run.set_activity("Waiting on your approval...")
                return

            await run.set_activity("Checking whether that actually worked...")
            obs = await observe(g, run, acted, self.router)
            for nt in obs.get("new_tasks", []):
                await run.add_task(
                    nt["description"], tool_name=nt.get("tool_name"), tool_input=nt.get("tool_input") or {}, pet_id=nt.get("pet_id")
                )

            if obs.get("satisfied") and not run.pending_tasks:
                break

        await run.set_activity("Putting together a response...")
        summary = await summarize(g, run, self.router)
        await run.set_final_response(summary)
        if run.status != "awaiting_approval":
            await run.set_status("completed")
