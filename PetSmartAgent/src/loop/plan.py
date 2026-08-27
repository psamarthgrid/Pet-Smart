from loop.goal import Goal
from loop.llm_json import normalize_needs_input, parse_json_response, validate_tasks
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary


def format_skills(context: dict) -> str:
    """Flattens gather_context's household + per-pet skill lists into
    readable lines for the planner prompt — a directive sitting inside the
    raw {{context}} JSON dump, next to vaccine records, is exactly the
    Tier-1 miss Pet Family Docs/outer-loop/skills/03 warns about ('the
    consequence is mild — a forgotten photo, not a real problem' only holds
    if the model actually sees it). prompt_loader.render already
    substitutes '(none)' for an empty string, so a household with no
    skills degrades cleanly without this needing to special-case it."""
    lines = []
    for s in context.get("skills") or []:
        lines.append(f'Household — {s["domain"]}: "{s["rule_text"]}"')
    for pet in context.get("pets") or []:
        name = pet.get("profile", {}).get("name", "?")
        for s in pet.get("skills") or []:
            lines.append(f'{name} — {s["domain"]}: "{s["rule_text"]}"')
    return "\n".join(lines)


def _condensed_tools(tools: list[dict]) -> list[dict]:
    """Full JSON-schema tool defs are large; the planner only needs names,
    descriptions, and top-level parameter names/types to write tool_input."""
    condensed = []
    for tool in tools:
        props = (tool.get("input_schema") or {}).get("properties", {})
        condensed.append(
            {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": {name: spec.get("type", "any") for name, spec in props.items()},
            }
        )
    return condensed


def _is_question(routing: dict) -> bool:
    """Whether triage called this a pure question — someone asking to be told
    something, with nothing to change as a result.

    Reads the explicit boolean, and falls back to the older free-form
    `category` label so a routing reply from before that field existed (or
    one where the model omitted it) still behaves as it used to rather than
    silently becoming False.
    """
    if "is_question" in routing:
        return bool(routing["is_question"])
    return str(routing.get("category", "")).strip().lower() == "question"


def latest_message(context: dict) -> str | None:
    """The thing actually being asked right now. InnerLoop.continue_run
    appends each new chat message onto context["follow_up_messages"] rather
    than replacing the goal, so on any re-entry the live ask is the last
    follow-up, not the original goal."""
    follow_ups = context.get("follow_up_messages") or []
    return follow_ups[-1] if follow_ups else None


async def route(goal: Goal, context: dict, router: ModelRouter) -> dict:
    """Goal-stage triage: complexity, whether this is a pure question, and a
    category label. Public because the orchestrator now calls it ONCE per
    entry into the loop and hands the result to plan() on every iteration.

    It used to be called from inside plan(), i.e. once per iteration. That
    was pure waste: routing reads only the goal and the live follow-up
    message, neither of which changes between iterations of the same
    _loop_body, so it returned the same answer every time. Traces measured 8
    route calls costing 14-17s on a single run. Once per entry is also what
    the 'route on whatever the live ask actually is' rule below always meant
    — 're-entry' is a new continue_run/resume, not a new iteration.

    Routing on the stale original goal would misclassify a continuation
    entirely (e.g. call a real new request "already answered" because the
    classifier never even saw it), which is why it reads latest_message.
    """
    household_summary = {"pets": [p["profile"]["name"] for p in context.get("pets", [])]}
    prompt = render("routing", goal=latest_message(context) or goal.text, household_summary=household_summary)
    reply = await router.for_task("route_request").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=True
    )
    return parse_json_response(reply)


async def plan(
    goal: Goal,
    context: dict,
    existing_tasks: list[dict],
    available_tools: list[dict],
    router: ModelRouter,
    *,
    routing: dict,
    conversation: list[Message] | None = None,
    observe_notes: str | None = None,
    answered_questions: list[dict] | None = None,
) -> tuple[list[dict], dict | None, list[Message]]:
    """Plan stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Breaks the one sentence into a short list of concrete tasks.' Also
    where the 'mini call center' routing happens (doc's Gemini Flash /
    Gemini Pro split, §'Not all one model') — route() classifies the request
    once per run entry, and the actual planning call uses whichever tier
    that classification maps to in config/models.yaml.

    Returns (tasks, needs_input, conversation). needs_input is
    {"question": "..."} or None — Plan's "I don't have enough information to
    keep going, and no tool will get it for me" signal, distinct from an
    empty `tasks` list (which the nudge below still treats as the
    second-guessing failure mode it always has). The orchestrator acts on
    whatever `tasks` there are — a question about one blocked thing must not
    stall unrelated progress this same iteration — then pauses the run for
    it. `conversation` is the full message history for this run's planning
    "session", to be passed back into the NEXT call plan() makes this run so
    the underlying API can reuse it.

    Why this shape, not a fresh prompt every iteration (the design before
    this): empirically probed against this project's actual OpenAI-compatible
    endpoint (not assumed from generic docs) — its prompt cache is a
    WHOLE-REQUEST match, not the partial/block-level prefix caching real
    OpenAI documents. Editing a rendered string's content, even by one
    trailing character, always misses (cached_tokens stayed 0 across dozens
    of probe calls with a >2900-token shared prefix and a tiny varying
    tail). The only pattern that hit: a later request whose message array is
    the PRIOR request's array with new messages strictly appended after it —
    1381 of 1384 prefix tokens came back cached in that shape. The old
    design rebuilt one fresh mega-string with `existing_tasks` spliced into
    the middle every iteration, which can never match that pattern no matter
    how the prompt's sections are ordered — reordering alone (the standard
    "static content first" advice) was verified to buy nothing here.

    So: iteration 1 sends the full stable prompt (goal/context/skills/tools/
    instructions — prompts/planning_base.md) as the base of a conversation.
    Every later iteration in the SAME run appends a short new turn
    (prompts/planning_delta.md, just the current task statuses) onto that
    UNMODIFIED prior array rather than rebuilding it — which is exactly the
    shape that hit in the probe. `conversation=None` starts fresh, which is
    correct on every new run() / continue_run() / resume() entry: context
    just changed, so nothing from a prior entry is a valid prefix of the new
    one anyway (see orchestrator.py, which resets it to None per entry and
    threads it iteration-to-iteration within one _loop_body call only).
    """
    # The latest follow-up is the thing actually being asked for right now,
    # and the planning prompt needs to see it explicitly rather than having
    # to find it buried inside the full context dump alongside pet data.
    live_message = latest_message(context)

    tier_task = "plan_tasks_hard" if routing.get("complexity") == "complex" else "plan_tasks"

    # The questions this run has already asked, each with its answer. A
    # follow-up like "Bella" or "Mon Aug 31, 9:00 AM" is an answer, not a
    # standalone request, and is unreadable without the question it replies
    # to — see orchestrator._answered_questions for the run that proved it.
    qa_history = answered_questions or []

    if conversation is None:
        prompt = render(
            "planning_base",
            goal=goal.text,
            latest_message=live_message or "(none — this is the original request)",
            answered_questions=qa_history or "(none yet)",
            context=context,
            skills=format_skills(context),
            available_tools=_condensed_tools(available_tools),
        )
        messages = [Message("system", system_boundary()), Message("user", prompt)]
    else:
        # Extends `conversation` verbatim — never edit an already-sent
        # message here, that's exactly what breaks the cache match. The Q&A
        # history rides the delta too: within one entry a question can be
        # asked and answered after the base prompt was built.
        delta_prompt = render(
            "planning_delta",
            existing_tasks=existing_tasks,
            observe_notes=observe_notes or "(none)",
            answered_questions=qa_history or "(none yet)",
        )
        messages = conversation + [Message("user", delta_prompt)]

    reply = await router.for_task(tier_task).complete(messages, json_mode=True)
    parsed = parse_json_response(reply)
    tasks = validate_tasks(parsed.get("tasks", []), source="plan")
    needs_input = normalize_needs_input(parsed.get("needs_input"))
    updated_conversation = messages + [Message("assistant", reply)]

    # Verified live (see src/INNER_LOOP.md "The real finding") that qwen3
    # returns {"tasks": []} far too often for requests that are plainly
    # asking for something to happen — not because there's nothing to do,
    # but because the model second-guessed itself despite the prompt's own
    # instruction not to. One corrective retry, whenever routing itself
    # didn't classify this as a pure question, and either nothing is
    # already queued (a fresh goal) or there's a new follow-up message
    # (a continuation always has *something* to potentially act on, even if
    # existing_tasks from earlier in the same run are all long done) — a
    # genuinely-satisfied plan with no follow-up legitimately returns empty
    # and shouldn't be second-guessed.
    # `is_question` rather than category != "question": category is a
    # free-form label the prompt only gives examples for, so string-matching
    # it was always fragile. `live_message`, not `latest_message` — the
    # latter is now the function above, which would be truthy every time.
    # `needs_input` also skips the nudge: an empty `tasks` because the model
    # is asking a real question is not the second-guessing failure mode this
    # exists for, and re-pushing it toward a task would be actively wrong.
    if not tasks and not needs_input and not _is_question(routing) and (not existing_tasks or live_message):
        nudge = Message(
            "user",
            "You responded with {\"tasks\": []}, but the goal is asking for "
            "something to be done, not just answered. Look again at the "
            "available tools and the household context above and propose at "
            "least one concrete task. An imperfect task (even tool_name: null, "
            "if truly no tool fits) is better than reporting nothing to do. "
            "If what's actually blocking you is missing information only the "
            "household can give you, use \"needs_input\" instead — don't guess. "
            "Respond with the same JSON shape.",
        )
        retry_reply = await router.for_task(tier_task).complete(updated_conversation + [nudge], json_mode=True)
        retry_parsed = parse_json_response(retry_reply)
        tasks = validate_tasks(retry_parsed.get("tasks", []), source="plan-retry")
        needs_input = normalize_needs_input(retry_parsed.get("needs_input"))
        # The conversation handed back to the next iteration must reflect
        # what actually happened (the retry's real reply), not the original
        # empty-tasks one — otherwise the next delta turn would extend a
        # branch the model never actually committed to.
        updated_conversation = updated_conversation + [nudge, Message("assistant", retry_reply)]

    return tasks, needs_input, updated_conversation
