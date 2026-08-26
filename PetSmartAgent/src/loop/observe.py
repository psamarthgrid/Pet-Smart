from loop.goal import Goal
from loop.llm_json import parse_json_response, validate_tasks
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary
from state.models import RunState, TaskState


def _task_summary(t: TaskState) -> dict:
    return {"description": t.description, "tool_name": t.tool_name, "status": t.status, "result": t.result}


async def observe(goal: Goal, run: RunState, just_acted: list[TaskState], router: ModelRouter) -> dict:
    """Observe stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Checks whether each action actually worked, and decides if more needs
    to happen.' The evidence rule (Fallback/Evidence/Boundary doc) is
    enforced by construction here, not just by prompt wording: this
    function is only ever given `just_acted` tasks that already carry a
    real tool result (Act always calls run.update_task(result=...) before
    this runs), so there is nothing for the model to ground a claim in
    *except* real tool output.

    Returns the parsed {"satisfied", "new_tasks", "notes"} — the caller
    (loop/orchestrator.py) decides what to do with new_tasks; this function
    doesn't mutate RunState itself.
    """
    prompt = render(
        "observe",
        goal=goal.text,
        completed_tasks=[_task_summary(t) for t in just_acted],
        pending_tasks=[_task_summary(t) for t in run.pending_tasks],
    )
    reply = await router.for_task("observe_result").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=True
    )
    parsed = parse_json_response(reply)
    parsed["new_tasks"] = validate_tasks(parsed.get("new_tasks", []), source="observe")
    return parsed
