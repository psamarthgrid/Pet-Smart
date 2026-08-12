import sys

from app.client import api


# Every tool call gets logged here — matches the per-tool-call event log
# design in MemorySetup (public.event_log) so agent actions stay
# replayable/auditable, per Pet Family Docs/memory/... §3.4. Logging failures
# are swallowed (to stderr) so a DB hiccup on the log write never blocks the
# tool's actual response.
async def log_event(*, household_id, pet_id, tool_name, action, input, output, status):
    try:
        await api.post(
            "/event-log",
            {
                "household_id": household_id,
                "pet_id": pet_id,
                "actor": "agent",
                "tool_name": tool_name,
                "action": action,
                "input": input,
                "output": output,
                "status": status,
            },
        )
    except Exception as err:  # noqa: BLE001 — logging must never break the tool call
        print(f"[event-log] failed to record {tool_name}: {err}", file=sys.stderr)
