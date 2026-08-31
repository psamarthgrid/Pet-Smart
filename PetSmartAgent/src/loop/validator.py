"""Completion Validator — is the household's ask actually satisfied?

The second half of the split described in loop/observer.py. The Observer says
what changed, in code, without judgement; this stage judges, and is structurally
prevented from judging on anything but what the Observer recorded.

Two guarantees, and neither of them is the prompt:

  - `llm_json.normalize_validation` downgrades a `task_complete: true` whose
    citations do not resolve to evidence from a world-changing task. Prompt
    wording was already proven insufficient for this class of rule in this
    codebase — see normalize_goal_updates and plan._LEARNING_OWNED_TOOLS.

  - `_blocked_by_shape` below refuses completion for an action-shaped ask that
    changed nothing, without consulting the model at all. That rule is here
    because `expected_outcome` is written by the PLANNER: a planner that
    decides success means "boarding availability is confirmed" defines
    completion down, and a faithful Validator would then correctly pass a run
    that booked nothing. The shape of the ask has to come from the household's
    own words, so it does — via loop/triage.looks_action_shaped.

Returns the normalized dict; like the stage it replaces, it mutates no state.
The caller (loop/orchestrator.py) decides what to do with the verdict.
"""

import os
import sys

from loop.goal import Goal
from loop.llm_json import normalize_validation, parse_json_response
from loop.observer import ExecutionResult, changes_made
from loop.plan import latest_message
from loop.triage import looks_action_shaped
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary
from state.models import RunState, TaskState


def _strict() -> bool:
    """AGENT_VALIDATOR_STRICT=0 turns off citation enforcement without a
    redeploy. A kill switch, not a setting: if this proves over-tight in
    production, goals that ought to close stay open and summarize reports
    finished work as unfinished — which is worse for the household than the
    over-optimism it replaces."""
    return os.getenv("AGENT_VALIDATOR_STRICT", "1") != "0"


# The two halves of "looking something up is not doing it". Which one the
# Validator is shown depends on what the household actually asked for, never on
# what the planner decided to do about it.
_ACTION_RULE = """This household asked for something to HAPPEN, not just to be told something.

So completion has to be backed by a change. To say `task_complete: true` you
must list one or more `evidence_refs` whose `changed_world` is true — evidence
from a task that actually altered something. Identifiers returned by a lookup
are real, but they prove only that you looked: `get_pet_boarding_reservations`
returns reservation ids that look exactly like a booking's, and citing one of
those to claim a booking happened will be rejected.

If `changes_actually_made` is 0, it is not satisfied, no matter how much was
looked up. Confirming a slot is available is not booking it. Pulling a vaccine
record is not arranging the stay.

This has gone wrong for real: asked to "get us ready for the trip next week",
20 lookups were performed, nothing was booked, and the verdict came back
satisfied with the note "boarding availability was confirmed". The household
was told availability existed and the trip never happened. Do not repeat that."""

_READ_RULE = """This household asked to be TOLD something, not for anything to be done.

So reading IS the whole job here, and read-only work satisfies it. Say so.
`changes_actually_made` staying 0 is correct and expected — do not treat it as
a reason the ask is unfinished.

An empty result is still an answer: "Bella has no medications on file" answers
the question. Cite what you can from the evidence below, but a lookup that
legitimately returned nothing does not make the ask incomplete. A validator
that only ever says "not done" is no better than one that only ever says
"done"."""


def _task_summary(t: TaskState) -> dict:
    return {"description": t.description, "tool_name": t.tool_name, "status": t.status}


def _blocked_by_shape(run: RunState, risk_classes: dict[str, str | None]) -> list[str]:
    """Open goals that asked for something to HAPPEN and have no world-changing
    work behind them. These cannot be satisfied, whatever the model says.

    Deliberately abstains when the ask isn't clearly action-shaped: a lookup
    misread as an action can never close, which shows the household a
    "didn't finish" report for work that was finished. See
    triage.looks_action_shaped for why the heuristic leans that way.
    """
    blocked = []
    for goal in run.open_goals:
        if looks_action_shaped(goal.text) and changes_made(run, goal.goal_id, risk_classes) == 0:
            blocked.append(goal.goal_id)
    return blocked


async def validate(
    goal: Goal,
    run: RunState,
    execution: ExecutionResult,
    router: ModelRouter,
    risk_classes: dict[str, str | None] | None = None,
) -> dict:
    risks = risk_classes or {}
    open_goals = [
        {
            "goal_id": g.goal_id,
            "text": g.text,
            "work_done_for_this_goal": [_task_summary(t) for t in run.tasks_for_goal(g.goal_id)],
            # Read-only lookups don't count. Computed in code, handed over as
            # data — a model was measured getting this exactly wrong.
            "changes_actually_made": changes_made(run, g.goal_id, risks),
        }
        for g in run.open_goals
    ]

    payload = execution.as_prompt_payload()
    live_ask = latest_message(run.context) or goal.text
    # Whether completion has to be BACKED BY A CHANGE, decided from the
    # household's own words. Applying that unconditionally was measured wrong:
    # a read-only run has nothing with changed_world=True by construction, so
    # it made completion unreachable for every question — one answered "show me
    # Bella's reservations" correctly and then reported the ask as unfinished.
    require_change = looks_action_shaped(live_ask)

    prompt = render(
        "validator",
        goal=goal.text,
        latest_message=latest_message(run.context) or "(none — this is the original request)",
        completion_rule=_ACTION_RULE if require_change else _READ_RULE,
        open_goals=open_goals or "(none recorded — judge the latest message above)",
        execution=payload["tasks"],
        evidence=payload["evidence"] or "(nothing citable — no identifiers came back)",
        pending_tasks=[_task_summary(t) for t in run.pending_tasks],
    )
    reply = await router.for_task("validate_completion").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=True
    )

    result = normalize_validation(
        parse_json_response(reply),
        execution,
        {g.goal_id for g in run.open_goals},
        require_change=require_change,
        strict=_strict(),
    )

    # The hard rule, applied after normalization so it can override a verdict
    # that survived citation checking — a run can cite a real write and still
    # be judged against an ask that write doesn't serve.
    if _strict():
        blocked = _blocked_by_shape(run, risks)
        if blocked:
            kept = [u for u in result["goal_updates"] if not (u["goal_id"] in blocked and u["status"] == "satisfied")]
            if len(kept) != len(result["goal_updates"]):
                print(
                    f"[validate] refusing to satisfy {blocked}: the household asked for something to happen "
                    "and nothing did. Looking it up is not doing it.",
                    file=sys.stderr,
                )
            result["goal_updates"] = kept
            if result["task_complete"]:
                print(f"[validate] task_complete overridden to false: {blocked} still has no completed change.", file=sys.stderr)
                result["task_complete"] = False

    return result
