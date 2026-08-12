import functools
import json

from app.event_log import log_event


def logged_tool(tool_name: str, action: str):
    """Wraps a tool's core logic (which just returns plain data — already
    JSON-primitive, since it came back through the API's own HTTP/JSON
    round-trip) so every call — success or failure — is logged to the event
    log before the result (or exception) reaches FastMCP. FastMCP itself
    turns a raised exception into an isError tool result, so this re-raises
    rather than swallowing it.

    The return value is JSON-stringified here rather than left as a raw
    dict/list — FastMCP renders a returned list as N separate content
    blocks (one per element) instead of one block containing a JSON array,
    which is surprising for callers expecting a single text result.
    """

    def decorator(fn):
        @functools.wraps(fn)
        async def wrapper(**kwargs):
            status = "success"
            output = None
            error_message = None
            try:
                output = await fn(**kwargs)
                return json.dumps(output, indent=2)
            except Exception as err:
                status = "failed"
                error_message = str(err)
                raise
            finally:
                await log_event(
                    household_id=kwargs.get("household_id"),
                    pet_id=kwargs.get("pet_id"),
                    tool_name=tool_name,
                    action=action,
                    input=kwargs,
                    output=output if status == "success" else {"error": error_message},
                    status=status,
                )

        return wrapper

    return decorator
