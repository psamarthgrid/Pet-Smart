"""Learning layer entry point.

WHY THIS IS A LAYER AND NOT MORE PLANNING PROMPT
------------------------------------------------
Three runs in a row failed to capture a rule the household stated plainly
("I always prefer Priya", "Always use Priya", "always give me costs with a
split between my pets"). Each attempted fix added instruction to the planning
prompt, and each failed: run eea2e1e8 carried the full teach_skill guidance in
all 14 of its plan prompts and taught nothing. The planner was being asked to
book an appointment, split a bill, ask the right question AND notice a durable
rule, in one JSON response on the cheap tier — and the rule always lost, because
every other job in that list is what the person is visibly waiting for.

Noticing a rule also wants different evidence: the FINISHED turn, not the
turn-in-progress. So it runs here instead, after the agent layer has already
delivered its response, and the planner no longer sees teach_skill at all (see
loop/plan.py::_condensed_tools).

CADENCE
-------
Once per user message, because that is the only place a live process exists:
every message spawns its own container which exits when its entry point
returns (APIs/app/routers/agent_runs.py). Learning once per conversation would
need a scheduler that doesn't exist, and — worse — would mean the agent agrees
to "always use Priya" and then keeps ignoring it for the rest of the
conversation, since gather_context re-reads skills at every entry. A rule
captured on turn 3 is in the planner's context on turn 4 only if it is written
on turn 3.
"""

import sys

from learn.extract import extract
from learn.memory import apply_memories
from learn.preferences import apply_preferences
from learn.skills import apply_skills, teach
from loop.plan import format_skills

# Where in run.context the layer keeps its own bookkeeping. Leading underscore
# matches _activity's convention for "harness state, not gathered context".
_THROUGH_KEY = "_learned_through"
_LEARNED_KEY = "_learned"
_PENDING_KEY = "_pending_learning"

_USE_NEW = "Use the new rule"
_KEEP_EXISTING = "Keep the existing one"

# A run already paused by the agent layer must not have that pause overwritten
# by a learning question — resume()/continue_run() key off these.
_PAUSED_STATUSES = ("awaiting_approval", "awaiting_input")


def _user_messages(run) -> list[str]:
    """Every user turn in this run, oldest first. The goal IS the first user
    message (see _create_run_row, which appends it as one), so this
    reconstructs the same sequence the transcript shows without needing a
    messages read endpoint that doesn't exist."""
    return [run.goal] + list(run.context.get("follow_up_messages") or [])


def _pet_names(context: dict) -> dict:
    names = {}
    for pet in context.get("pets") or []:
        profile = pet.get("profile") or {}
        if profile.get("pet_id"):
            names[profile["pet_id"]] = profile.get("name") or "this pet"
    return names


async def _settle_pending_conflict(run, *, mcp, household_id: str) -> list[str]:
    """A conflict raised on an earlier turn, now that the household has
    answered. continue_run resolves pending questions BEFORE _loop_body, so
    by the time this runs the answer is already on run.questions."""
    pending = run.context.get(_PENDING_KEY)
    if not pending:
        return []

    question_id = pending.get("question_id")
    question = next((q for q in run.questions if q.question_id == question_id), None)
    if question is None or question.status != "answered" or not question.answer_text:
        return []  # still waiting

    learned = []
    answer = question.answer_text.strip().lower()
    # Accept the button label or any plainly affirmative typed reply — the
    # options are a shortcut, never the only way to answer (see QuestionState).
    if answer.startswith(_USE_NEW.lower()) or answer in ("yes", "y", "use the new one", "new"):
        line = await teach(pending["skill"], mcp=mcp, household_id=household_id)
        if line:
            learned.append(line)
    else:
        print(f"[learn] household kept the existing rule; discarding {pending['skill']['rule_text']!r}", file=sys.stderr)

    await run.set_context({k: v for k, v in run.context.items() if k != _PENDING_KEY})
    return learned


async def _raise_conflict(run, conflict: dict) -> None:
    question = (
        f'You\'ve told me "{conflict["conflicts_with"]}", and this turn sounds like '
        f'"{conflict["rule_text"]}". Those don\'t agree — which should I follow from now on?'
    )
    asked = await run.request_input(question, options=[_USE_NEW, _KEEP_EXISTING])
    await run.set_context({**run.context, _PENDING_KEY: {"question_id": asked.question_id, "skill": conflict}})


async def learn(run, mcp, identity, router) -> list[str]:
    """Called by the orchestrator after _loop_body, on every entry point.

    Never raises: a learning failure must not turn a delivered answer into a
    failed run. Returns the lines it recorded, for tests and for callers that
    want them — the chat reads them off run.context[_LEARNED_KEY] instead.
    """
    try:
        return await _learn(run, mcp, identity, router)
    except Exception as err:  # noqa: BLE001 — deliberately swallowed, see docstring
        print(f"[learn] learning layer failed (run is unaffected): {err}", file=sys.stderr)
        return []


async def _learn(run, mcp, identity, router) -> list[str]:
    household_id = run.household_id
    learned = await _settle_pending_conflict(run, mcp=mcp, household_id=household_id)

    messages = _user_messages(run)
    through = run.context.get(_THROUGH_KEY) or 0
    new_messages = messages[through:]

    if not new_messages:
        # Every resume(), and any entry with no new user turn. Nothing to
        # examine means no model call at all.
        if learned:
            await _record(run, learned)
        return learned

    skills, preferences, memories, dropped = await extract(
        new_messages=new_messages,
        prior_messages=messages[:through],
        context=run.context,
        existing_skills=format_skills(run.context) or "(none yet)",
        router=router,
    )
    for reason in dropped:
        print(f"[learn] dropped: {reason}", file=sys.stderr)

    pet_names = _pet_names(run.context)

    skill_lines, conflicts = await apply_skills(
        skills, mcp=mcp, identity=identity, household_id=household_id, context=run.context
    )
    learned += skill_lines
    learned += await apply_preferences(preferences, mcp=mcp, identity=identity, pet_names=pet_names)
    learned += await apply_memories(
        memories, mcp=mcp, identity=identity, household_id=household_id, pet_names=pet_names
    )

    # Mark these messages examined BEFORE any question is raised, so a
    # conflict the household never answers doesn't cause the same turn to be
    # re-extracted on every subsequent turn.
    await run.set_context({**run.context, _THROUGH_KEY: len(messages)})

    if learned:
        await _record(run, learned)

    if conflicts:
        if run.status in _PAUSED_STATUSES:
            # The agent layer is already waiting on the person for something
            # else. Don't clobber that pause; the conflict keeps for a later
            # turn — it stays in `conflicts`, unwritten, and will be
            # re-extracted from the same message only if it recurs.
            print(f"[learn] {len(conflicts)} conflict(s) deferred: run is {run.status}", file=sys.stderr)
        else:
            # One at a time — ask about the first and let the rest recur.
            await _raise_conflict(run, conflicts[0])

    return learned


async def _record(run, learned: list[str]) -> None:
    """Appends to the chat's visible "Learned:" list. Cumulative across the
    run, because the card that renders it is pinned below the whole
    transcript rather than attached to one turn."""
    existing = list(run.context.get(_LEARNED_KEY) or [])
    await run.set_context({**run.context, _LEARNED_KEY: existing + learned})
