from loop.goal import Goal
from loop.llm_json import parse_json_response, validate_tasks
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
) -> list[dict]:
    """Plan stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Breaks the one sentence into a short list of concrete tasks.' Also
    where the 'mini call center' routing happens (doc's Gemini Flash /
    Gemini Pro split, §'Not all one model') — route_request classifies the
    request, then the actual planning call uses whichever tier that
    classification maps to in config/models.yaml.

    Returns a list of proposed task dicts (description/tool_name/tool_input/
    pet_id) — this function is intentionally pure/stateless; the caller
    (loop/orchestrator.py) is the one that persists them onto a RunState.

    `routing` comes from route(), above, and is passed in rather than
    computed here so it happens once per run entry instead of once per
    iteration. See route()'s docstring.
    """
    # The latest follow-up is the thing actually being asked for right now,
    # and the planning prompt needs to see it explicitly rather than having
    # to find it buried inside the full context dump alongside pet data.
    live_message = latest_message(context)

    tier_task = "plan_tasks_hard" if routing.get("complexity") == "complex" else "plan_tasks"

    prompt = render(
        "planning",
        goal=goal.text,
        latest_message=live_message or "(none — this is the original request)",
        context=context,
        skills=format_skills(context),
        existing_tasks=existing_tasks,
        available_tools=_condensed_tools(available_tools),
    )
    messages = [Message("system", system_boundary()), Message("user", prompt)]
    reply = await router.for_task(tier_task).complete(messages, json_mode=True)
    parsed = parse_json_response(reply)
    tasks = validate_tasks(parsed.get("tasks", []), source="plan")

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
    if not tasks and not _is_question(routing) and (not existing_tasks or live_message):
        nudge = Message(
            "user",
            "You responded with {\"tasks\": []}, but the goal is asking for "
            "something to be done, not just answered. Look again at the "
            "available tools and the household context above and propose at "
            "least one concrete task. An imperfect task (even tool_name: null, "
            "if truly no tool fits) is better than reporting nothing to do. "
            "Respond with the same JSON shape.",
        )
        retry_reply = await router.for_task(tier_task).complete(
            messages + [Message("assistant", reply), nudge], json_mode=True
        )
        retry_parsed = parse_json_response(retry_reply)
        tasks = validate_tasks(retry_parsed.get("tasks", []), source="plan-retry")

    return tasks
