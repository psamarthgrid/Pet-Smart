import json
import re
import sys

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_json_response(text: str) -> dict:
    """Ollama's format="json" (used for every planning/observe call) should
    already return clean JSON, but this strips markdown fences defensively
    in case a model wraps its answer in ```json ... ``` anyway."""
    cleaned = _FENCE_RE.sub("", text).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as err:
        raise ValueError(f"Model did not return valid JSON: {text!r}") from err


def _normalize_task(raw: dict) -> dict | None:
    """A small local model gets the task shape *close* fairly reliably, but
    not exact — e.g. writing "tool" instead of "tool_name", or dropping
    "description" entirely while still including a perfectly good
    tool_name/tool_input. Salvage what's usable instead of dropping the
    whole entry over a wrong key name: only give up if there's neither a
    usable tool_name nor a description to fall back on."""
    if not isinstance(raw, dict):
        return None
    tool_name = raw.get("tool_name") or raw.get("tool")
    description = raw.get("description")
    if not (isinstance(description, str) and description.strip()) and tool_name:
        description = f"Call {tool_name}"
    if not (isinstance(description, str) and description.strip()):
        return None
    expected = raw.get("expected_outcome")
    return {
        "description": description.strip(),
        "tool_name": tool_name,
        "tool_input": raw.get("tool_input") or {},
        "pet_id": raw.get("pet_id"),
        # The checkable end state this task is meant to bring about, for the
        # Completion Validator to compare evidence against. Optional and
        # degrades to None like every other field here — a model that omits it
        # should still get its task run, just validated on evidence alone.
        "expected_outcome": expected.strip() if isinstance(expected, str) and expected.strip() else None,
    }


_MAX_QUESTION_OPTIONS = 6


def _normalize_options(raw) -> list[str]:
    """The pickable choices for a question, rendered as buttons in the chat UI
    (web/src/components/QuestionCard.jsx). Optional by design: plenty of
    questions are genuinely open-ended ("which day suits you?"), and a
    question with no options still works exactly as it always has — the
    household types an answer.

    Accepts either bare strings or {label/value} dicts, since the prompt only
    asks for strings but a model will occasionally volunteer the richer shape.
    Capped and de-duplicated: this list becomes on-screen buttons, so a model
    that returns forty near-identical slots must not produce forty buttons.
    """
    if not isinstance(raw, list):
        return []
    options = []
    for item in raw:
        if isinstance(item, dict):
            item = item.get("label") or item.get("value") or item.get("name")
        if isinstance(item, (str, int, float)) and str(item).strip():
            label = str(item).strip()[:120]
            if label not in options:
                options.append(label)
        if len(options) >= _MAX_QUESTION_OPTIONS:
            break
    return options


def normalize_needs_input(raw) -> dict | None:
    """Plan's "I need information, not another tool call" signal
    (planning_base.md/planning_delta.md's `needs_input` key). Same defensive
    shape as _normalize_task: a malformed or empty value degrades to None
    rather than raising — a model that gets this field wrong should fall
    back to normal planning, not crash the run.

    `options` degrades to [] on its own, independently of the question: a
    model that botches the options list should still get its question asked,
    just without buttons.
    """
    if not isinstance(raw, dict):
        return None
    question = raw.get("question")
    if not (isinstance(question, str) and question.strip()):
        return None
    return {"question": question.strip(), "options": _normalize_options(raw.get("options"))}


_GOAL_STATUSES = {"satisfied", "superseded"}


def normalize_goal_updates(raw, open_goal_ids: set[str]) -> list[dict]:
    """Observe's per-goal verdicts (observe.md's `goal_updates`), filtered down
    to the ones that are actually allowed to happen.

    This is where "a goal must never be dropped silently" is enforced, rather
    than merely asked for in the prompt — the same reasoning that made
    _LEARNING_OWNED_TOOLS a code-level exclusion instead of prompt guidance
    (see loop/plan.py: two rounds of prompt instructions were verified
    insufficient). Rules, and what each is protecting against:

      - Unknown or already-closed goal_id is dropped. A model referring to a
        goal that isn't open can't be acted on, and guessing which one it meant
        would be worse than ignoring it.
      - `superseded` REQUIRES a non-empty reason quoting what the household
        said. An ask retired on the agent's own inference, with nothing to
        cite, is exactly the silent override this exists to prevent; without a
        reason the update is dropped and the goal stays open.
      - Anything other than satisfied/superseded is dropped. Notably a model
        cannot reopen a closed goal here, and cannot invent a new status.
      - Duplicates keep the first verdict, so a reply that contradicts itself
        about one goal doesn't apply both.

    Everything dropped is reported to stderr rather than swallowed: a run that
    quietly declined to close a goal should be diagnosable afterwards.
    """
    if not isinstance(raw, list):
        return []
    updates: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        goal_id = item.get("goal_id")
        status = str(item.get("status") or "").strip().lower()
        reason = str(item.get("reason") or "").strip()

        if not isinstance(goal_id, str) or goal_id not in open_goal_ids:
            print(f"[goals] dropping update for unknown/closed goal {goal_id!r}", file=sys.stderr)
            continue
        if goal_id in seen:
            print(f"[goals] dropping duplicate update for goal {goal_id}", file=sys.stderr)
            continue
        if status not in _GOAL_STATUSES:
            print(f"[goals] dropping update for goal {goal_id}: bad status {status!r}", file=sys.stderr)
            continue
        if status == "superseded" and not reason:
            print(
                f"[goals] refusing to supersede goal {goal_id}: no reason given. "
                "An ask can only be retired by citing what the household said.",
                file=sys.stderr,
            )
            continue

        seen.add(goal_id)
        updates.append({"goal_id": goal_id, "status": status, "reason": reason})
    return updates


def validate_tasks(raw_tasks: list, *, source: str) -> list[dict]:
    """Normalizes each entry in `tasks`/`new_tasks` (see _normalize_task)
    and drops anything still unusable afterward, rather than letting a
    malformed entry crash the run (KeyError deep in the orchestrator).
    `source` (e.g. "plan", "observe") is only used for the stderr warning
    so a dropped entry is traceable to which stage produced it."""
    valid = []
    for i, task in enumerate(raw_tasks or []):
        normalized = _normalize_task(task)
        if normalized:
            valid.append(normalized)
        else:
            print(f"[{source}] dropping malformed task at index {i}: {task!r}", file=sys.stderr)
    return valid


def normalize_validation(
    raw, execution, open_goal_ids: set[str], *, require_change: bool = False, strict: bool = True
) -> dict:
    """The Completion Validator's reply, reduced to what it is allowed to claim.

    Prompt wording is not the mechanism, and this codebase has already
    established why — see normalize_goal_updates above, and loop/plan.py's
    _LEARNING_OWNED_TOOLS, where two rounds of prompt instructions were
    verified insufficient and the rule had to move into code.

    Two rules:

    (a) **When the household asked for something to HAPPEN** (`require_change`,
        decided from their own words by triage.looks_action_shaped), every
        `evidence_refs` entry must resolve to an evidence item the Observer
        minted whose `changed_world` is True. This is keyed on the
        PRODUCING TASK, not on the identifier's value, and that distinction is
        the whole point: `get_pet_boarding_reservations` is read-only and
        returns reservation_ids, so a run of twenty lookups has reservation ids
        sitting in evidence that look identical to a booking's. Resolving by
        ref makes a completion claim unexpressible for a run that changed
        nothing.

        Resolution is a dict lookup on an opaque handle. No substring search,
        no fuzzy comparison — a citation is a reference, not a description, so
        there is nothing for the model to word differently. `rationale` is
        never read here; it exists for the audit trail.

        `require_change` is NOT optional decoration, and getting it wrong in
        the permissive direction was measured: applied unconditionally, this
        rule made completion unreachable for every question, because a
        read-only run has nothing with changed_world=True by construction. The
        run answered "show me Bella's reservations" correctly and then reported
        the ask as unfinished. A question is satisfied by reading — that was
        never the failure mode — so citations are not demanded of one.

    (b) An uncited or unresolvable `task_complete: true` is downgraded to
        false, with the reason on stderr — the same shape as refusing a
        `superseded` verdict that cites nothing.

    `strict=False` (AGENT_VALIDATOR_STRICT=0) keeps the parsing and drops rule
    (a), as a kill switch: if this turns out to be over-tight in production,
    goals that should close would otherwise stay open and summarize would
    report finished work as unfinished, which is worse than the over-optimism
    it replaces.
    """
    if not isinstance(raw, dict):
        raw = {}

    refs = [r for r in (raw.get("evidence_refs") or []) if isinstance(r, str)]
    citable = execution.citable_refs()
    resolved = [r for r in refs if r in citable]

    complete = bool(raw.get("task_complete"))
    if complete and strict and require_change:
        unknown = [r for r in refs if r not in execution.evidence]
        read_only = [r for r in refs if r in execution.evidence and r not in citable]
        if not resolved:
            if unknown:
                print(
                    f"[validate] refusing task_complete: cited {unknown} — no such evidence. "
                    "A completion claim must point at something that actually happened.",
                    file=sys.stderr,
                )
            elif read_only:
                print(
                    f"[validate] refusing task_complete: {read_only} came from read-only work. "
                    "Looking something up is not doing it.",
                    file=sys.stderr,
                )
            else:
                print(
                    "[validate] refusing task_complete: no evidence cited.",
                    file=sys.stderr,
                )
            complete = False

    missing = [str(m) for m in (raw.get("missing") or []) if isinstance(m, (str, int, float))]

    return {
        "task_complete": complete,
        "evidence_refs": resolved,
        # Never machine-checked. Kept because it is what the household and the
        # audit trail actually read.
        "rationale": str(raw.get("rationale") or "").strip(),
        "missing": missing,
        "goal_updates": normalize_goal_updates(raw.get("goal_updates"), open_goal_ids),
    }
