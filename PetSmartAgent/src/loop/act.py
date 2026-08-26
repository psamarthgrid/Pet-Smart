from mcp_client.client import MCPClient
from policy.identity import IdentityScope
from sandbox.executor import SandboxExecutor, SandboxUnavailable
from state.models import RunState, TaskState


def _normalize_tool_input(tool_input: dict, task: TaskState, run: RunState, tool_schema: dict | None) -> dict:
    """Plan is told to include household_id/pet_id in tool_input itself, but
    a small model will sometimes write a plausible-looking but wrong id
    there even when the task's own pet_id/run's household_id (both already
    identity-checked above) are correct — e.g. "Bella123" instead of the
    real pet_id. This overwrites rather than fills-if-missing: whenever the
    target tool's schema expects household_id/pet_id, the task/run's own
    already-authorized values always win over whatever the model put in
    tool_input, not just when it's absent."""
    filled = dict(tool_input or {})
    props = (tool_schema or {}).get("properties", {}) if tool_schema else {}
    if "household_id" in props and run.household_id:
        filled["household_id"] = run.household_id
    if "pet_id" in props and task.pet_id:
        filled["pet_id"] = task.pet_id
    return filled


def _is_pending_approval(result) -> bool:
    return isinstance(result, dict) and result.get("status") == "pending_approval"


async def act(
    run: RunState,
    task: TaskState,
    mcp: MCPClient,
    identity: IdentityScope,
    sandbox: SandboxExecutor,
    tool_schemas: dict[str, dict],
) -> None:
    """Act stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Actually does the tasks, by calling the tools we designed.' Every
    branch below ends by calling run.update_task(...), which is how the
    result lands on the RunState *and* in the DB in the same call (see
    state/models.py) — Act never mutates `task` directly.

    identity.check() below is defense-in-depth against THIS run's own
    mistakes (a hallucinated pet_id, say) — it is not the real enforcement
    boundary anymore. The real 'never skip an identity check' /
    'never approve a threshold-crossing action alone' boundary
    (Pet Family Docs/outer-loop/gateway/) is now enforced server-side, in
    APIs/app/auth.py and APIs/app/gateway.py, on every request regardless of
    what this process does or doesn't check — see GATEWAY.md. What changed
    here: Act used to run its own local PolicyGate.check_task_result() after
    a call succeeded; now the gateway may refuse to even perform the
    mutation, returned as a {"status": "pending_approval", ...} result
    instead of a normal one, which this function just has to recognize.
    """
    await run.update_task(task.task_id, status="in_progress")
    identity.check(household_id=run.household_id, pet_id=task.pet_id)

    try:
        if task.tool_name:
            tool_input = _normalize_tool_input(task.tool_input, task, run, tool_schemas.get(task.tool_name))
            result = await mcp.call_tool(task.tool_name, tool_input)
        else:
            # No tool fits — Fallback/Evidence/Boundary doc's sandbox path.
            try:
                result = await sandbox.run(task.description)
            except SandboxUnavailable as err:
                await run.update_task(task.task_id, status="failed", result={"error": str(err)})
                return
    except Exception as err:  # noqa: BLE001 — a failed tool call is a normal outcome to record, not a bug
        await run.update_task(task.task_id, status="failed", result={"error": str(err)})
        return

    await run.update_task(task.task_id, result=result)

    if _is_pending_approval(result):
        # The gateway held this one — request_approval mirrors that onto
        # this run's own bookkeeping (task/run status) so resume() knows to
        # check back. result["pending_action_id"] is the real thing to
        # resolve (via POST /gateway/pending-actions/{id}/resolve) — see
        # cli.py's approve/reject commands.
        await run.request_approval(task.task_id, result["reason"])
    else:
        await run.update_task(task.task_id, status="done")
