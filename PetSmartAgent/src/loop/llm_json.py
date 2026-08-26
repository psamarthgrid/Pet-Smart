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
