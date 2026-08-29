from loop.goal import Goal
from loop.llm_json import normalize_needs_input, parse_json_response, validate_tasks
from models.base import Message
from models.router import ModelRouter
from prompt_loader import render, system_boundary

# Owned by the learning layer (src/learn), not the planner. Withheld from the
# planner's tool list rather than merely discouraged in the prompt: two rounds
# of prompt guidance were verified insufficient (runs 97846367 and eea2e1e8
# both carried full teach_skill instructions and taught nothing), and the
# planner cannot misuse — or spend prompt space on — a tool it cannot see.
# list_skills deliberately stays: READING the household's rules is part of
# planning, only writing them moved.
_LEARNING_OWNED_TOOLS = frozenset({"teach_skill", "update_skill"})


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


def _param_type_and_enum(spec: dict) -> tuple[str, list | None]:
    """One parameter's type and allowed values, looking THROUGH the anyOf
    wrapper an optional field arrives in.

    FastMCP derives these schemas from the Python signature, so a required
    Literal renders flat:

        {"type": "string", "enum": ["vet-confirmed", "owner-reported"]}

    but an OPTIONAL one (`status: Literal[...] | None = None`) renders as a
    union, with the enum buried a level down and no type at the top:

        {"anyOf": [{"type": "string", "enum": [...]}, {"type": "null"}],
         "default": null}

    Reading only the top level therefore found neither, and the old code fell
    back to the string "any" — which is how real runs failed. The planner was
    shown `"status": "any"` for get_pet_food_orders and passed
    `status="any"` verbatim (a literal_error, since the tool accepts
    placed/processing/shipped/delivered/cancelled/returned), and shown the
    same for get_pet_boarding_reservations it guessed `status="active"`,
    which is also not a member. Four task failures in one conversation traced
    to this. The model was not hallucinating; it was told the type was "any".
    """
    variants = spec.get("anyOf") or spec.get("oneOf")
    if variants:
        # Drop the null arm of Optional[...] and prefer whichever remaining
        # arm actually carries the allowed values.
        real = [v for v in variants if isinstance(v, dict) and v.get("type") != "null"]
        chosen = next((v for v in real if v.get("enum")), real[0] if real else {})
    else:
        chosen = spec
    return chosen.get("type", "any"), chosen.get("enum")


def _condensed_tools(tools: list[dict]) -> list[dict]:
    """Full JSON-schema tool defs are large; the planner only needs names,
    descriptions, and top-level parameter names/types (plus enum/required,
    below) to write tool_input.

    Also where _LEARNING_OWNED_TOOLS are withheld — this is the single place
    the planner's visible tool list is built, so filtering here covers every
    prompt that carries {{available_tools}}."""
    condensed = []
    for tool in tools:
        if tool["name"] in _LEARNING_OWNED_TOOLS:
            continue
        schema = tool.get("input_schema") or {}
        props = schema.get("properties", {})
        required = schema.get("required") or []
        parameters = {}
        for name, spec in props.items():
            # Real enum values the tool schema already carries (e.g. a
            # Literal["vet-confirmed", "owner-reported"] param) are exactly
            # the kind of "already got it" option planning_base.md tells the
            # planner to offer — condensing them away silently reintroduced
            # the "nothing concrete to offer" gap that guidance exists to
            # close, so they ride along here instead of just the bare type.
            param_type, enum = _param_type_and_enum(spec)
            parameters[name] = {"type": param_type, "enum": enum} if enum else param_type
        condensed.append(
            {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": parameters,
                "required": required,
            }
        )
    return condensed


# Which planning pass first earns the deep_reasoning tier.
#
# This replaced an upfront "is this complex?" LLM classification. That
# classification was measured returning "complex" on 56% of requests and
# contradicting itself on identical text (the same goal scored simple, simple,
# complex across three entries), which meant most runs paid think: high
# planning — 5.05s and 332 reasoning tokens per call, versus 2.6s and 44 on the
# normal tier — on the strength of a coin flip.
#
# "Two cheap passes have already failed to resolve this" is real evidence of
# difficulty, where the classifier's verdict was noise. So the first two
# iterations plan on the normal tier and only a run that is genuinely still
# going escalates. Bounded above by MAX_PLAN_ITERATIONS (orchestrator), which
# therefore also caps how much hard-tier time one run can spend.
_HARD_TIER_FROM_ITERATION = 2


def _tier_for_iteration(iteration: int) -> str:
    return "plan_tasks_hard" if iteration >= _HARD_TIER_FROM_ITERATION else "plan_tasks"


def latest_message(context: dict) -> str | None:
    """The thing actually being asked right now. InnerLoop.continue_run
    appends each new chat message onto context["follow_up_messages"] rather
    than replacing the goal, so on any re-entry the live ask is the last
    follow-up, not the original goal."""
    follow_ups = context.get("follow_up_messages") or []
    return follow_ups[-1] if follow_ups else None


async def plan(
    goal: Goal,
    context: dict,
    existing_tasks: list[dict],
    available_tools: list[dict],
    router: ModelRouter,
    *,
    iteration: int = 0,
    is_question: bool = False,
    conversation: list[Message] | None = None,
    observe_notes: str | None = None,
    answered_questions: list[dict] | None = None,
) -> tuple[list[dict], dict | None, list[Message]]:
    """Plan stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Breaks the one sentence into a short list of concrete tasks.' Also
    where the 'mini call center' tiering happens (doc's Gemini Flash /
    Gemini Pro split, §'Not all one model') — but chosen from `iteration`
    now rather than from an upfront classification, see
    _tier_for_iteration.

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

    tier_task = _tier_for_iteration(iteration)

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
    # instruction not to. One corrective retry, whenever triage didn't read
    # this as a pure question, and either nothing is
    # already queued (a fresh goal) or there's a new follow-up message
    # (a continuation always has *something* to potentially act on, even if
    # existing_tasks from earlier in the same run are all long done) — a
    # genuinely-satisfied plan with no follow-up legitimately returns empty
    # and shouldn't be second-guessed.
    # `is_question` comes from loop.triage.looks_like_question now rather than
    # an LLM's label — see that module for why a heuristic is sound for this
    # specific call (both failure directions are cheap). `live_message`, not
    # `latest_message` — the latter is the function above, truthy every time.
    # `needs_input` also skips the nudge: an empty `tasks` because the model
    # is asking a real question is not the second-guessing failure mode this
    # exists for, and re-pushing it toward a task would be actively wrong.
    if not tasks and not needs_input and not is_question and (not existing_tasks or live_message):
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
        # Deliberately "plan_tasks", NOT tier_task: the retry does not inherit
        # the hard tier even when this request was classified complex.
        #
        # Measured, not assumed. A real plan_retry call on the deep_reasoning
        # tier took 14,428ms — the single most expensive LLM call in a 5-run
        # sample, more than every route() call in that sample combined. Its
        # prompt was NOT the cost: 10,193 prompt tokens of which 10,073 came
        # back cached (99%, the append-only shape below working as designed).
        # The cost was 1,357 reasoning tokens at reasoning_effort: high.
        #
        # And high effort is the wrong tool for this job. The nudge is a
        # compliance correction — "you returned an empty list, the goal
        # plainly asks for action, look again" — not a harder reasoning
        # problem than the call that just failed. The model already had the
        # hard tier's full effort available on the first attempt and chose to
        # second-guess itself anyway; spending MORE reasoning on the same
        # context is not what changes the answer, the explicit instruction is.
        #
        # Frequency is not the problem either, so this doesn't tighten the
        # condition above: the nudge fired once in 17 plan calls in that
        # sample, and it worked (an empty plan became a real task). It earns
        # its keep — it just shouldn't cost 14 seconds to do so.
        retry_reply = await router.for_task("plan_tasks").complete(updated_conversation + [nudge], json_mode=True)
        retry_parsed = parse_json_response(retry_reply)
        tasks = validate_tasks(retry_parsed.get("tasks", []), source="plan-retry")
        needs_input = normalize_needs_input(retry_parsed.get("needs_input"))
        # The conversation handed back to the next iteration must reflect
        # what actually happened (the retry's real reply), not the original
        # empty-tasks one — otherwise the next delta turn would extend a
        # branch the model never actually committed to.
        updated_conversation = updated_conversation + [nudge, Message("assistant", retry_reply)]

    return tasks, needs_input, updated_conversation
