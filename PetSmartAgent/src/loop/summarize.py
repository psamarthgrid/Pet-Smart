from loop.goal import Goal
from loop.plan import format_skills
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary
from state.models import RunState


NOTHING_DONE_MESSAGE = (
    "I looked into this but didn't find any concrete action to take — nothing was booked, "
    "changed, or confirmed. Want to tell me more about what you need, or try rephrasing the request?"
)


async def summarize(goal: Goal, run: RunState, router: ModelRouter) -> str:
    """Turns the run's actual task results into the message that goes back
    to the person — grounded the same way Observe is: every task passed in
    here already carries a real tool result, so summarize.md's instruction
    to only state what's in the evidence has something real to point at.

    When run.tasks is empty, this returns a fixed honest message WITHOUT
    calling the model at all — verified against a real run that a small
    model, told explicitly and repeatedly to ground every claim in evidence,
    fabricated a detailed, specific, entirely false summary anyway when
    given nothing to work with. A prompt instruction is not a guarantee;
    this is the code-level one for the worst case (zero evidence). It does
    not guarantee the model never overstates when there IS at least one
    real result — that's a known, unresolved gap, not a solved problem."""
    if not run.tasks:
        return NOTHING_DONE_MESSAGE

    all_tasks = [
        {"description": t.description, "tool_name": t.tool_name, "status": t.status, "result": t.result}
        for t in run.tasks
    ]
    pending_approvals = [{"reason": a.reason} for a in run.pending_approvals]

    prompt = render(
        "summarize", goal=goal.text, all_tasks=all_tasks, pending_approvals=pending_approvals, skills=format_skills(run.context)
    )
    return await router.for_task("summarize_run").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=False
    )
