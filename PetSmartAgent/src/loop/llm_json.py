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
    return {
        "description": description.strip(),
        "tool_name": tool_name,
        "tool_input": raw.get("tool_input") or {},
        "pet_id": raw.get("pet_id"),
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
