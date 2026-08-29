from loop.goal import Goal
from loop.plan import format_skills, latest_message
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

    # The live ask, not just the original goal. Without this, summarize wrote
    # every turn's reply against the goal the conversation STARTED with:
    # asked "can you show all the reservations I have for Bella?" four turns
    # into a trip-planning run, it answered with a trip summary, because
    # "Get us ready for the trip next week" was the only request it could
    # see. Same reasoning as plan.py's latest_message handling — on any
    # re-entry the live ask is the last follow-up.
    # Anything still open when the run ends. A run can stop for reasons that
    # have nothing to do with being finished — MAX_PLAN_ITERATIONS, the
    # spin guard, an Observe verdict — and before goals existed there was no
    # record of "this was asked and never done", so the final response was
    # written as though everything had gone fine either way. That is how a
    # request to cancel reservations came back as a restatement of the
    # bookings. Naming them is the honest ending; see prompts/summarize.md.
    unfinished = [{"they_asked": g.text} for g in run.open_goals]

    prompt = render(
        "summarize",
        goal=goal.text,
        latest_message=latest_message(run.context) or "(none — this is the original request)",
        all_tasks=all_tasks,
        pending_approvals=pending_approvals,
        unfinished_asks=unfinished or "(none — everything asked for was handled)",
        skills=format_skills(run.context),
    )
    return await router.for_task("summarize_run").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=False
    )
