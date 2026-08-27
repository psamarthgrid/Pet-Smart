import json
import sys

from loop import goal as goal_stage
from loop.act import _attempt_key, act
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


_EMPTY_RESULT_NOTE = "returned nothing (empty result)"
# Enough rows that a slot the household picked out of a day's availability
# still has its slot_id visible to book with. At 3 the planner could be shown
# the first three of thirty openings, be told "the 4pm one", and have no id for
# it — costing a whole extra lookup round trip, or a stall. _item_digest keeps
# every *_id intact, so these rows stay usable rather than merely indicative.
_DIGEST_PREVIEW_ITEMS = 10
# Up to _MAX_LABELS of these are shown per row, in this order. slot_start and
# groomer_name are both listed so an availability row reads "9:30 AM, Jamie R."
# rather than just a time — a "which groomer?" question needs the name to
# offer, and the only alternative on the row is a raw UUID.
_LABEL_FIELDS = ("name", "description", "title", "slot_start", "groomer_name", "message")
_MAX_LABELS = 2


_MAX_QA_PAIRS = 5


def _answered_questions(run: RunState) -> list[dict]:
    """Each question this run asked, paired with the answer it got.

    Without this, Plan is handed answers with no antecedent. Verified from a
    real run: the agent asked "Saturday is fully booked. Should I check Bella
    for Monday, Aug 31 at 9:00 AM?", the household picked "Mon Aug 31, 9:00
    AM", and the planning prompt contained the answer but NOT the question —
    `run.context.follow_up_messages` is a bare list of strings, and
    `run.questions` was never passed in. A lone timestamp with no antecedent
    doesn't read as an instruction, so Plan fell back on the original goal,
    re-checked Saturday, found it empty, and reported the date unavailable
    instead of booking the Monday slot that had just been agreed.

    Same shape of bug as _existing_task_summary withholding results: the
    harness held what the planner needed and didn't hand it over.
    """
    pairs = [
        {"you_asked": q.question_text, "they_answered": q.answer_text}
        for q in run.questions
        if q.status == "answered" and q.answer_text
    ]
    return pairs[-_MAX_QA_PAIRS:]


def _is_empty(value) -> bool:
    return value is None or (isinstance(value, (list, dict, str)) and len(value) == 0)


def _item_digest(item) -> str:
    """One row, rendered so the planner can actually USE it.

    Any *_id field is reproduced in full and never truncated: these are the
    values a follow-up task has to pass back (a slot_id to book, a
    subscription id to pause), and half a UUID is worse than none — it looks
    usable and fails at the gateway. Everything else is just a human-readable
    label.
    """
    if not isinstance(item, dict):
        return str(item)[:80]
    labels = [str(item[key])[:80] for key in _LABEL_FIELDS if item.get(key) is not None]
    parts = labels[:_MAX_LABELS]
    parts += [f"{k}={v}" for k, v in item.items() if k.endswith("_id") and v]
    return " ".join(parts) if parts else str(next(iter(item.values()), "?"))[:80]


def _digest_result(result) -> str:
    """A compact, plain-language rendering of what a tool actually returned,
    for the planning prompt.

    The empty case is spelled out in words rather than shown as `[]`, because
    an empty container is exactly what a planner glosses over — verified from
    a real run: four grooming-availability calls each returned `[]`, and
    across three rounds Plan kept asking the household to choose a slot,
    because nothing it was shown said the list was empty. A sentence is much
    harder to misread than a pair of brackets.

    Populated results are summarized rather than dumped, since this string
    goes into every subsequent planning prompt — but summarized field-by-field
    rather than by truncating the JSON, because a blind character cut lands
    mid-value and mangles exactly the ids the next task needs.
    """
    if _is_empty(result):
        return _EMPTY_RESULT_NOTE

    if isinstance(result, list):
        preview = "; ".join(_item_digest(item) for item in result[:_DIGEST_PREVIEW_ITEMS])
        suffix = "; ..." if len(result) > _DIGEST_PREVIEW_ITEMS else ""
        return f"{len(result)} item(s): {preview}{suffix}"

    if isinstance(result, dict):
        parts = []
        # A `message` is the tool explaining itself in words (see
        # APIs/app/routers/salon.py's availability route) — lead with it.
        if isinstance(result.get("message"), str):
            parts.append(result["message"])
        for key, value in result.items():
            if key == "message":
                continue
            if _is_empty(value):
                parts.append(f"{key}: {_EMPTY_RESULT_NOTE}")
            elif isinstance(value, list):
                parts.append(f"{key}: {_digest_result(value)}")
            elif isinstance(value, dict):
                parts.append(f"{key}: {_item_digest(value)}")
            else:
                parts.append(f"{key}={str(value)[:80]}")
        return " | ".join(parts)

    return json.dumps(result, default=str)[:400]


def _existing_task_summary(task) -> dict:
    """What Plan gets told about work already done this run.

    The error text matters as much as the status. Without it the planner sees
    only "failed" and has no way to tell a transient failure it should retry
    from a dead end it should route around — which is exactly how a run ends
    up proposing the same impossible task until the iteration cap stops it.
    Truncated because some tool errors carry a whole response body, and the
    planner needs the reason, not the payload.

    A `done` task carries a digest of its RESULT for the same reason a failed
    one carries its error: "done" alone is indistinguishable from "done and
    found what you needed". Without this, a successful-but-empty lookup looks
    to the planner exactly like a successful-and-fruitful one — the bug behind
    the grooming doom loop, where Plan asked the household to pick from a list
    it had never been shown was empty. This is also what stops the planner
    re-requesting information it already has (the same run fetched the
    identical service list three times).
    """
    summary = {"description": task.description, "status": task.status}
    if task.status == "failed" and isinstance(task.result, dict):
        error = task.result.get("error")
        if error:
            summary["error"] = str(error)[:400]
    elif task.status == "done":
        summary["result"] = _digest_result(task.result)
    return summary


def _all_already_attempted(proposed: list[dict], existing_tasks) -> bool:
    """True when every proposed task duplicates one that already ran and
    failed/finished. Two ways to match, because the planner is reliable about
    neither on its own:

    - normalized description text — the original check; catches a model
      that reuses its own wording.
    - (tool_name, tool_input) via _attempt_key — catches a model that calls
      the exact same tool with the exact same arguments again under a
      DIFFERENT description (verified live: three actually-distinct-looking
      task descriptions all stuck on the same missing grooming slot_id,
      none of which the description check alone would have caught).

    Neither one is a substitute for Plan proactively asking a question when
    it's genuinely missing information (see needs_input in plan.py) — this
    stays a safety net for when it doesn't, not the primary fix."""
    finished = [t for t in existing_tasks if t.status in ("failed", "done", "skipped")]
    attempted_descriptions = {_normalize_description(t.description) for t in finished}
    attempted_keys = {key for key in (_attempt_key(t.tool_name, t.tool_input) for t in finished) if key is not None}
    if not attempted_descriptions and not attempted_keys:
        return False

    def _matches(p: dict) -> bool:
        if _normalize_description(p.get("description", "")) in attempted_descriptions:
            return True
        key = _attempt_key(p.get("tool_name"), p.get("tool_input"))
        return key is not None and key in attempted_keys

    return all(_matches(p) for p in proposed)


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
        # The same turn, timestamped, for the chat transcript. Recorded here
        # rather than in the /continue route because cli.py calls this method
        # directly and the transcript must not depend on the entry point.
        # follow_up_messages stays as-is: the loop reads it for planning
        # context, this is the renderable history.
        await store.create_message(run_id, role="user", content=new_message)

        # If Plan paused this run asking a question, the household's own
        # follow-up message here IS the answer — there is no separate
        # "answer" endpoint (see the agent_questions migration's docstring).
        # Resolve it before flipping status back, same ordering as the
        # awaiting_approval branch below.
        if run.pending_questions:
            for question in run.pending_questions:
                await run.answer_question(question.question_id, new_message)

        if run.status in ("completed", "failed", "awaiting_input"):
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

        if run.pending_approvals or run.pending_questions:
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
        # Act reuses an identical read-only result from earlier in the run
        # rather than calling twice; it needs the risk class to know which
        # tools are safe to treat that way. See act._prior_read_only_result.
        risk_classes = {t["name"]: t.get("risk_class") for t in tools}

        # Once per entry, not once per iteration. Routing reads only the goal
        # and the live follow-up message, neither of which changes between
        # iterations — traces measured 8 identical route calls costing 14-17s
        # on a single run. See loop/plan.route.
        await run.set_activity("Working out what you're asking for...")
        routing = await route(g, run.context, self.router)

        if await self._try_answer_from_context(g, run, routing):
            return

        # Grows across iterations of THIS entry only (see loop/plan.plan's
        # docstring for why: this API's prompt cache only hits when a new
        # request's message array is a prior request's array with messages
        # strictly appended, never when content is edited in place). Reset
        # per entry, not per run — a fresh run()/continue_run()/resume() call
        # means context changed, so nothing here would be a valid prefix of
        # what comes next anyway.
        conversation: list | None = None
        # Observe's own read-out of the last batch. Observe is the only stage
        # that sees full tool results (loop/observe.py), and its notes used to
        # be dropped on the floor here — so its reading of "these lookups came
        # back empty" never reached the stage that needed it. Carried into the
        # next planning delta instead.
        observe_notes: str | None = None

        for iteration in range(MAX_PLAN_ITERATIONS):
            set_iteration(iteration)
            await run.set_activity("Planning the steps...")
            existing = [_existing_task_summary(t) for t in run.tasks]
            proposed, needs_input, conversation = await plan(
                g,
                run.context,
                existing,
                tools,
                self.router,
                routing=routing,
                conversation=conversation,
                observe_notes=observe_notes,
                answered_questions=_answered_questions(run),
            )

            # A Plan pass that only re-proposes work already tried and failed
            # is the loop spinning, not making progress. Observed live: a
            # single unachievable goal produced the SAME task with the same
            # failure eight times running, burning 25 LLM calls and 56s before
            # MAX_PLAN_ITERATIONS finally stopped it — the planner kept
            # re-proposing because a repeat looks identical to a fresh idea
            # from inside one iteration. Stop as soon as a pass adds nothing
            # new, and let summarize report honestly on what did happen.
            #
            # `and not needs_input`: if Plan is asking a real question instead
            # of blindly re-proposing, that's strictly better than giving up
            # silently — let it through to the pause below rather than
            # breaking here.
            if proposed and _all_already_attempted(proposed, run.tasks) and not needs_input:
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
            if not pending and not needs_input:
                break  # Plan found nothing new, nothing left queued, and no question to ask

            if pending:
                # Act on the whole batch before checking for any pause — per
                # the worked example, all three actions actually complete and
                # only the one that crosses the threshold gets held; it
                # doesn't stop short of doing the others just because one
                # needs approval (or, now, because a DIFFERENT part of this
                # same iteration needs a question answered).
                acted = []
                for task in pending:
                    await run.set_activity(f"Working on: {task.description}")
                    await act(run, task, mcp, identity, self.sandbox, tool_schemas, risk_classes)
                    acted.append(task)

                if run.awaiting_approval_tasks:
                    # Pause the whole run here — per the Iteration/Long-Running
                    # doc, don't keep looping while waiting on a human.
                    # resume() picks this back up once it's resolved.
                    await run.set_activity("Waiting on your approval...")
                    return

                await run.set_activity("Checking whether that actually worked...")
                obs = await observe(g, run, acted, self.router)
            else:
                # Nothing was actionable this iteration — the whole pass was
                # Plan asking a question. Nothing to Act on or Observe.
                obs = {"satisfied": False, "new_tasks": []}

            observe_notes = obs.get("notes")

            if needs_input:
                # The other pause, alongside awaiting_approval_tasks above —
                # information-shaped rather than permission-shaped. See
                # RunState.request_input and the agent_questions migration.
                # Same position in the loop as the approval check: after
                # acting on whatever was actionable, never before.
                await run.request_input(needs_input["question"], options=needs_input.get("options"))
                await run.set_activity("Waiting for your answer...")
                return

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
