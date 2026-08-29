"""Answer a pure question straight from the context already gathered.

Why this stage exists. Context already loads the household's pets, allergies,
boarding/grooming preferences, subscriptions and taught skills before Plan
ever runs. So for "how many pets do I have and what are their names?" the
answer is sitting in memory — and yet the run used to route it through Plan,
which proposed a `tool_name: null` task, which fell to the sandbox fallback,
which is unavailable, so the run reported "I couldn't confirm your pet count
or names" while the planner had literally written "2 pets, Bella and Max"
into the task description it was failing on. The agent denied knowing
something it demonstrably knew, which is worse than being slow.

Measured on a real run: 8 iterations, 25 LLM calls, 56s, to answer nothing.

This stage is deliberately allowed to decline. `answered: false` is a normal,
useful outcome that falls through to the ordinary Plan/Act loop — which is
what keeps questions that genuinely need a lookup ("what's my order status?")
working exactly as before. The alternative, forcing every question to be
answered from context, would trade a slow honest failure for a fast confident
wrong answer.
"""
from loop.goal import Goal
from loop.llm_json import parse_json_response
from loop.plan import format_skills, latest_message
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary
from state.models import RunState

# Keys that live in `context` for the machinery's benefit, not the model's.
# `_activity` is the transient "what am I doing right now" banner string and
# `follow_up_messages` is the chat backlog — both would read as household
# facts if dumped into an answer prompt.
_INTERNAL_CONTEXT_KEYS = {"follow_up_messages"}


def answerable_context(context: dict) -> dict:
    """The household record, minus this process's own bookkeeping."""
    return {
        k: v
        for k, v in (context or {}).items()
        if k not in _INTERNAL_CONTEXT_KEYS and not k.startswith("_")
    }


async def answer(goal: Goal, run: RunState, router: ModelRouter) -> dict:
    """Returns {"answered": bool, "response": str, "reason": str}.

    Only ever called when triage read the request as a pure question (see
    loop/triage.looks_like_question), so nothing here can change state — there
    is no tool call in this path at all, which is what makes it safe to answer
    without the gateway being involved. Note that triage is a heuristic, so a
    misread request can land here; this stage declining (`answered: false`) is
    exactly how that recovers, and costs one call.
    """
    question = latest_message(run.context) or goal.text

    prompt = render(
        "answer",
        question=question,
        context=answerable_context(run.context),
        skills=format_skills(run.context),
    )
    reply = await router.for_task("answer_question").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=True
    )
    parsed = parse_json_response(reply)

    response = str(parsed.get("response") or "").strip()
    # Both conditions, not just the flag. A model that sets answered: true and
    # then returns an empty string would otherwise end the run with a blank
    # reply — worse than falling through to Plan, which at least tries.
    answered = bool(parsed.get("answered")) and bool(response)

    return {
        "answered": answered,
        "response": response,
        "reason": str(parsed.get("reason") or "").strip(),
    }
