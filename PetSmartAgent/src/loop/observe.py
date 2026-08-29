from loop.goal import Goal
from loop.llm_json import normalize_goal_updates, parse_json_response, validate_tasks
from loop.plan import latest_message
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary
from state.models import RunState, TaskState


def _task_summary(t: TaskState) -> dict:
    return {"description": t.description, "tool_name": t.tool_name, "status": t.status, "result": t.result}


def _changes_made(run: RunState, goal_id: str, risk_classes: dict[str, str | None]) -> int:
    """How many completed tasks for this goal actually CHANGED something, as
    opposed to reading.

    Observe cannot be trusted to infer this from task descriptions — it was
    measured getting it exactly wrong. Asked to "get us ready for the trip
    next week", a run performed 20 read-only lookups, booked nothing, and
    Observe replied satisfied: true with the note "boarding availability was
    confirmed for September 1-2" — treating confirmation of availability as
    completion of the arrangement. So the fact is computed here from
    risk_class (the same tagging the gateway uses) and handed over as data.
    """
    return sum(
        1
        for t in run.tasks_for_goal(goal_id)
        if t.status == "done" and t.tool_name and (risk_classes.get(t.tool_name) or "read_only") != "read_only"
    )


async def observe(
    goal: Goal,
    run: RunState,
    just_acted: list[TaskState],
    router: ModelRouter,
    risk_classes: dict[str, str | None] | None = None,
) -> dict:
    """Observe stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Checks whether each action actually worked, and decides if more needs
    to happen.' The evidence rule (Fallback/Evidence/Boundary doc) is
    enforced by construction here, not just by prompt wording: this
    function is only ever given `just_acted` tasks that already carry a
    real tool result (Act always calls run.update_task(result=...) before
    this runs), so there is nothing for the model to ground a claim in
    *except* real tool output.

    Returns the parsed {"satisfied", "new_tasks", "notes", "goal_updates"} —
    the caller (loop/orchestrator.py) decides what to do with them; this
    function doesn't mutate RunState itself.

    `goal_updates` is how one call handles several open asks: each open goal is
    shown with only its OWN completed work, and the reply can close them
    individually. One call rather than one per goal, deliberately — observe is
    the cheapest stage in the loop (measured 1.6s, 0 reasoning tokens), so
    fanning out N calls would multiply cost for no wall-clock gain, and a
    single call can see that one goal's failure undermines another's premise
    where parallel calls would each be blind to the rest.

    Every update is filtered through normalize_goal_updates before the caller
    sees it, so a supersede with nothing to cite never reaches RunState.
    """
    # The live ask, not only the original goal. Without it this stage decided
    # "is the goal satisfied?" against whatever the conversation STARTED with,
    # which quietly dragged old work into new turns: four turns into a
    # trip-planning run, asked "show me all the remaining bookings", Observe
    # was still evaluating "get us ready for the trip next week", concluded it
    # wasn't satisfied because Max had no vaccine records, and queued a
    # follow-up that surfaced to the household as "please provide Max's
    # vaccine documentation" — an answer to a question nobody had just asked.
    # Each open ask with only the work done for IT, so the model judges one
    # thing at a time inside a single call instead of being handed the whole
    # run and left to infer which evidence belongs to which request.
    risks = risk_classes or {}
    open_goals = [
        {
            "goal_id": g.goal_id,
            "text": g.text,
            "work_done_for_this_goal": [_task_summary(t) for t in run.tasks_for_goal(g.goal_id)],
            # Read-only lookups don't count here. See _changes_made.
            "changes_actually_made": _changes_made(run, g.goal_id, risks),
        }
        for g in run.open_goals
    ]

    prompt = render(
        "observe",
        goal=goal.text,
        latest_message=latest_message(run.context) or "(none — this is the original request)",
        open_goals=open_goals or "(none recorded — judge the latest message above)",
        completed_tasks=[_task_summary(t) for t in just_acted],
        pending_tasks=[_task_summary(t) for t in run.pending_tasks],
    )
    reply = await router.for_task("observe_result").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=True
    )
    parsed = parse_json_response(reply)
    parsed["new_tasks"] = validate_tasks(parsed.get("new_tasks", []), source="observe")
    parsed["goal_updates"] = normalize_goal_updates(
        parsed.get("goal_updates"), {g.goal_id for g in run.open_goals}
    )
    return parsed
