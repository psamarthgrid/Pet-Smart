import json

from mcp_client.client import MCPClient
from policy.identity import IdentityScope
from sandbox.executor import SandboxExecutor, SandboxUnavailable
from state.models import RunState, TaskState


def _attempt_key(tool_name: str | None, tool_input: dict | None) -> tuple | None:
    """A tool call's identity, independent of how Plan worded the task around
    it. None for a no-tool task — those are compared on description only (see
    orchestrator._all_already_attempted), since there's no call here to key on.

    Lives here rather than in orchestrator.py because both this module's
    read-only result reuse and orchestrator's retry-detection key calls the
    same way, and orchestrator already imports from act (the reverse would be
    a cycle).

    Empty-valued keys are dropped before hashing so a task_id/pet_id filled
    in one attempt and omitted (or explicitly null) in another still counts
    as the same attempt. This intentionally does NOT catch two attempts that
    differ in a real, non-empty argument (a different guessed slot_id, say)
    — that's arguably new information, not a repeat, and this key is meant
    to be conservative about what it calls a duplicate."""
    if not tool_name:
        return None
    normalized = {k: v for k, v in (tool_input or {}).items() if v not in (None, "")}
    return (tool_name, json.dumps(normalized, sort_keys=True, default=str))


def _prior_read_only_result(task: TaskState, run: RunState, tool_input: dict, risk_class: str | None):
    """An identical read-only call's result from earlier in this run, if there
    is one — so a re-proposed lookup costs nothing instead of a second round
    trip.

    A backstop, not the primary fix: the planner now sees each done task's
    result (orchestrator._existing_task_summary) and shouldn't re-ask for what
    it already has. It used to be blind to results, and one real run fetched
    the identical grooming service list three times and the same availability
    window four times — cheap insurance against that recurring.

    read_only ONLY. Skipping a repeated write would silently drop a real
    mutation the household asked for; a repeated read is pure waste. Anything
    whose risk class we can't confirm is treated as not reusable.
    """
    if risk_class != "read_only":
        return None
    key = _attempt_key(task.tool_name, tool_input)
    if key is None:
        return None
    for prior in run.tasks:
        if prior.task_id == task.task_id or prior.status != "done":
            continue
        if _attempt_key(prior.tool_name, prior.tool_input) == key:
            return prior.result
    return None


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
    risk_classes: dict[str, str | None] | None = None,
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
            tool_schema = tool_schemas.get(task.tool_name)
            tool_input = _normalize_tool_input(task.tool_input, task, run, tool_schema)

            # The other half of _normalize_tool_input's own guard. That
            # function only overwrites tool_input's pet_id when task.pet_id
            # is truthy — but when Plan hallucinates a pet_id badly enough
            # that orchestrator.py's own check rejects it, task.pet_id is
            # correctly None, and there's nothing to overwrite WITH. That
            # leaves whatever the model put in tool_input untouched, and it's
            # exactly as likely to be hallucinated as the top-level one was —
            # verified live: a task with pet_id: null still carried
            # tool_input: {"pet_id": "33333333-33333333-3333-3333-..."} (a
            # malformed 42-char value), which reached asyncpg raw and failed
            # with a UUID-length parse error instead of a clean one.
            # identity.check() already exists for exactly this; it just
            # never got pointed at the value actually going out on the wire.
            props = (tool_schema or {}).get("properties", {})
            if "pet_id" in props:
                identity.check(pet_id=tool_input.get("pet_id"))

            reused = _prior_read_only_result(
                task, run, tool_input, (risk_classes or {}).get(task.tool_name)
            )
            if reused is not None:
                result = reused
            else:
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
