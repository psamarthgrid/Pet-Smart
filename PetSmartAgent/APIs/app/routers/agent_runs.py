import asyncio
import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db, ws_manager
from app.auth import CurrentUser, get_current_user, mint_agent_token, require_household_match
from app.errors import ApiError

router = APIRouter()

# The inner loop is a separate process from this API, spawned per chat
# message rather than imported in-process — now as a container
# (Dockerfile.agent, at the PetSmartAgent/ root) rather than a bare host
# subprocess. See the Policy vs Skill plan's Phase 3: this is the other half
# of the boundary the agent_app listener (app/main.py) already closes for
# /auth/* specifically — this bounds what the process can reach on the host
# filesystem/network more generally (the sandbox fallback, a hallucinated
# outbound call), independent of that HTTP-layer restriction.
_SRC_DIR = Path(__file__).resolve().parents[3] / "src"
_AGENT_IMAGE = "petfamily-agent:latest"


def _agent_container_env() -> list[str]:
    """`-e KEY=value` flags for `docker run`, sourced from src/.env at spawn
    time rather than baked into the image (Dockerfile.agent's .dockerignore
    deliberately excludes it — src/.env has held a real API key, and an
    image is something that could someday be pushed to a registry).

    The three service URLs are ALWAYS rewritten to host.docker.internal
    regardless of what src/.env says: 'localhost' inside the container
    resolves to the container itself, not the host running
    Postgres/Ollama/this API — forwarding src/.env's own localhost-based
    defaults verbatim would silently point the container at nothing.
    """
    values = dotenv_values(_SRC_DIR / ".env")
    flags = []
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "SANDBOX_DB_RO_USER", "SANDBOX_DB_RO_PASSWORD"):
        if values.get(key):
            flags += ["-e", f"{key}={values[key]}"]
    api_port = os.getenv("API_PORT", "4000")
    agent_api_port = os.getenv("AGENT_API_PORT", "4001")
    pg_port = values.get("PGPORT", "5442")
    pg_database = values.get("PGDATABASE", "pet_family_memory")
    flags += [
        "-e", f"API_BASE_URL=http://host.docker.internal:{api_port}",
        "-e", f"MCP_API_BASE_URL=http://host.docker.internal:{agent_api_port}",
        "-e", "OLLAMA_BASE_URL=http://host.docker.internal:11434",
        # The sandbox fallback's query_db action (src/sandbox/executor.py)
        # connects to Postgres directly with the read-only role above — same
        # 'localhost inside the container isn't the host' rewrite as the
        # other service URLs.
        "-e", "PGHOST=host.docker.internal",
        "-e", f"PGPORT={pg_port}",
        "-e", f"PGDATABASE={pg_database}",
    ]
    return flags


async def _spawn_agent_container(argv: list[str]) -> None:
    """Fire-and-forget, genuinely — no stdout read, no timeout, no
    handshake of any kind. This only works because every mode's run_id is
    now known to the CALLER before this is ever invoked (see
    _create_run_row and run_from_token.py's `new` mode, which now takes an
    already-created run_id as an argument instead of creating one itself
    and printing it back).

    An earlier version of this synchronized with the container by reading
    a `RUN_ID:` line from its stdout (the run_id didn't exist until the
    *child* called RunState.create()). That version reliably lost the
    container within seconds of this handler returning when spawned from
    inside a real FastAPI request — even though the identical `docker run`
    command survived indefinitely when run directly from a shell. Root
    cause not fully isolated (a starved child watcher, a signal propagated
    through a shared process group, or the unread pipes filling on a long
    run — all plausible, none confirmed). Rather than chase that further,
    this removes the reason a handshake was needed at all: the row already
    exists, so there's nothing to wait for.

    The one failure mode still worth catching synchronously is `docker run`
    itself failing outright (image missing, daemon down) — that's available
    instantly and a person deserves a real error instead of a silently
    stillborn run. Anything that goes wrong *inside* the container after
    that surfaces through run_from_token.py's own `_mark_failed` crash-
    safety net, the same as any other mid-run failure.
    """
    proc = await asyncio.create_subprocess_exec(
        "docker", "run", "-d", "--rm", "--add-host=host.docker.internal:host-gateway",
        *_agent_container_env(), _AGENT_IMAGE, *argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise ApiError(502, f"Failed to start agent container: {stderr.decode()[-2000:]}")


# --- Runs -----------------------------------------------------------------


async def _create_run_row(
    *, household_id: str, goal: str, trigger_type: str = "chat", trigger_source: str | None = None, context: dict | None = None
) -> dict:
    """The one place agent.runs gets a new row — used by the plain
    POST /agent/runs route below AND by start_chat, so the run_id exists
    (and can be handed straight back to the HTTP caller) BEFORE anything
    is ever spawned. See _spawn_agent_container's own docstring for why
    that ordering is what actually matters here."""
    run = await db.fetchrow(
        """
        INSERT INTO agent.runs (household_id, goal, trigger_type, trigger_source, context)
        VALUES ($1, $2, $3, $4, $5)
        RETURNING *
        """,
        household_id,
        goal,
        trigger_type,
        trigger_source,
        context or {},
    )
    message_id = await _append_message(run["run_id"], "user", goal)
    # The run's first ask, as a real goal row. Created here rather than by the
    # loop so it exists for every entry point (this route, start_chat, cli.py)
    # and for a run that is created but never picked up — the same reasoning
    # that puts run creation itself here.
    await db.execute(
        """
        INSERT INTO agent.goals (run_id, text, origin, message_id, sequence)
        VALUES ($1, $2, 'initial', $3, 0)
        """,
        run["run_id"],
        goal,
        message_id,
    )
    return run


async def _append_message(run_id, role: str, content: str) -> str | None:
    """One conversational turn, timestamped. This is what makes the chat
    transcript renderable in the order things actually happened —
    agent.runs.final_response is overwritten on every turn, so it can only
    ever show the newest reply, and context.follow_up_messages carries no
    timestamps at all. See the be71c4d9f2a0 migration.

    Returns the new message_id, or None if nothing was recorded. Callers use
    it to anchor an agent.goals row to the turn that introduced it, and to
    anchor a supersede to the turn that caused it — the whole
    "no goal gets dropped without something to cite" guarantee depends on that
    id existing, so it has to come back out of here.

    Never raises into the caller's path: a run whose message log missed a row
    is a cosmetic problem, and must not be able to fail the run itself or
    reject a mutation that already happened."""
    if not (content or "").strip():
        return None
    try:
        row = await db.fetchrow(
            "INSERT INTO agent.messages (run_id, role, content) VALUES ($1, $2, $3) RETURNING message_id",
            run_id,
            role,
            content,
        )
        return str(row["message_id"]) if row else None
    except Exception as err:  # noqa: BLE001 — transcript bookkeeping, never fatal
        print(f"[messages] failed to record {role} turn for run {run_id}: {err}", file=sys.stderr)
        return None


class CreateRun(BaseModel):
    household_id: str | None = None
    goal: str
    trigger_type: Literal["chat", "scheduled", "event"] = "chat"
    trigger_source: str | None = None
    context: dict | None = None


@router.post("/agent/runs", status_code=201)
async def create_run(body: CreateRun, user: CurrentUser = Depends(get_current_user)):
    # Default to the caller's own household if the inner loop didn't set one
    # explicitly; if it did, it must actually be the caller's.
    household_id = body.household_id or user.household_id
    require_household_match(user, household_id)
    return await _create_run_row(
        household_id=household_id,
        goal=body.goal,
        trigger_type=body.trigger_type,
        trigger_source=body.trigger_source,
        context=body.context,
    )


async def _require_run(run_id: str, user: CurrentUser) -> dict:
    run = await db.fetchrow("SELECT * FROM agent.runs WHERE run_id = $1", run_id)
    if not run:
        raise ApiError(404, "Run not found")
    if run["household_id"] is not None and str(run["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this run")
    return run


async def _get_run_json(run_id: str, user: CurrentUser) -> dict:
    """Get the full run state as a JSON-serializable dict."""
    run = await _require_run(run_id, user)
    tasks = await db.fetch("SELECT * FROM agent.tasks WHERE run_id = $1 ORDER BY sequence, created_at", run_id)
    approvals = await db.fetch("SELECT * FROM agent.approvals WHERE run_id = $1 ORDER BY requested_at", run_id)
    questions = await db.fetch("SELECT * FROM agent.questions WHERE run_id = $1 ORDER BY requested_at", run_id)
    messages = await db.fetch(
        "SELECT * FROM agent.messages WHERE run_id = $1 ORDER BY created_at", run_id
    )
    goals = await db.fetch(
        "SELECT * FROM agent.goals WHERE run_id = $1 ORDER BY sequence, created_at", run_id
    )
    return dict(run) | {
        "tasks": [dict(t) for t in tasks],
        "approvals": [dict(a) for a in approvals],
        "questions": [dict(q) for q in questions],
        # The chat transcript, in the order it happened — rides the existing
        # WebSocket state broadcast so the UI needs no extra fetch.
        "messages": [dict(m) for m in messages],
        # Every ask this conversation has made, with its own status. runs.goal
        # is still the first one, denormalised; this is what says which are
        # actually still open. Small (one row per request), so unlike the LLM
        # trace it's fine to ride the broadcast.
        "goals": [dict(g) for g in goals],
    }


@router.get("/agent/runs/{run_id}")
async def get_run(run_id: str, user: CurrentUser = Depends(get_current_user)):
    return await _get_run_json(run_id, user)


# --- LLM trace ------------------------------------------------------------
#
# Deliberately NOT part of _get_run_json. notify_run below broadcasts that
# payload over the WebSocket on every single state mutation, and a run's
# prompts are megabytes — folding them in would push all of it through the
# socket dozens of times per run. The audit page fetches this separately,
# once, on demand.


class RecordLlmCall(BaseModel):
    stage: str
    task_name: str
    tier: str
    provider: str
    model: str
    iteration: int | None = None
    prompt: list[dict] | None = None
    response: str | None = None
    parsed_ok: bool | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_tokens: int | None = None
    # How much of prompt_tokens was a cache hit vs newly written to the
    # provider's cache — see loop/plan.py's growing-conversation design and
    # models/tracing.py. Lets the audit page show whether caching is
    # actually happening on a given run, not just whether it should be.
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None
    duration_ms: int = 0
    error: str | None = None


@router.post("/agent/runs/{run_id}/llm-calls", status_code=201)
async def record_llm_call(run_id: str, body: RecordLlmCall, user: CurrentUser = Depends(get_current_user)):
    """Written by the agent process's TracedClient (src/models/tracing.py),
    once per LLM call. _require_run enforces the same household check as
    every other route here, so an agent token can only ever append to its
    own household's runs."""
    await _require_run(run_id, user)
    return await db.fetchrow(
        """
        INSERT INTO agent.llm_calls (
            run_id, iteration, stage, task_name, tier, provider, model,
            prompt, response, parsed_ok,
            prompt_tokens, completion_tokens, reasoning_tokens,
            cached_tokens, cache_write_tokens,
            duration_ms, error
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $10, $11, $12, $13, $14, $15, $16, $17)
        RETURNING llm_call_id, created_at
        """,
        run_id,
        body.iteration,
        body.stage,
        body.task_name,
        body.tier,
        body.provider,
        body.model,
        # Passed as a Python list, NOT json.dumps'd — db.py registers a jsonb
        # codec whose encoder is already json.dumps, so pre-encoding here
        # double-encoded it and stored a jsonb *string* containing JSON rather
        # than a jsonb array. The data survived but `Array.isArray(prompt)`
        # was false in the frontend, so the prompt viewer silently vanished.
        body.prompt,
        body.response,
        body.parsed_ok,
        body.prompt_tokens,
        body.completion_tokens,
        body.reasoning_tokens,
        body.cached_tokens,
        body.cache_write_tokens,
        body.duration_ms,
        body.error,
    )


def _timing_summary(run: dict, tasks: list[dict], llm_calls: list[dict]) -> dict:
    """What turns "the agent is slow" into a number. Splits the run's wall
    clock into time spent waiting on models vs everything else (tool calls,
    bookkeeping, container/worker overhead), which is the first question
    worth asking and the one nothing could answer before now."""
    llm_ms = sum(c.get("duration_ms") or 0 for c in llm_calls)

    # The end of the run's wall clock. `completed_at` is authoritative once
    # set; otherwise take the latest thing we actually have evidence of,
    # which includes the trace rows themselves — a run whose row hasn't been
    # PATCHed since creation would otherwise measure as 0ms while its LLM
    # calls plainly took seconds, and report a negative `other_ms`.
    started = run.get("created_at")
    candidates = [run.get("completed_at"), run.get("updated_at")]
    candidates += [c.get("created_at") for c in llm_calls]
    ended = max((t for t in candidates if t is not None), default=None)

    total_ms = None
    if started and ended:
        total_ms = int((ended - started).total_seconds() * 1000)

    # Clamped, never negative. If LLM time still exceeds the measured span
    # (clock skew, or calls that outlived the last state write), report 0
    # rather than a nonsense negative — and `llm_ms > total_ms` stays visible
    # in the raw numbers for anyone who wants to notice.
    other_ms = max(0, total_ms - llm_ms) if total_ms is not None else None

    by_stage: dict[str, dict] = {}
    for call in llm_calls:
        entry = by_stage.setdefault(call["stage"], {"calls": 0, "ms": 0})
        entry["calls"] += 1
        entry["ms"] += call.get("duration_ms") or 0

    # Whether loop/plan.py's growing-conversation cache design is actually
    # landing on this run, not just whether it should be — the audit page's
    # answer to "is the cache doing anything" needs a real number, not a
    # claim.
    cached_tokens = sum(c.get("cached_tokens") or 0 for c in llm_calls)
    prompt_tokens = sum(c.get("prompt_tokens") or 0 for c in llm_calls)

    return {
        "total_ms": total_ms,
        "llm_ms": llm_ms,
        # Everything not spent inside a model call: tool calls, bookkeeping
        # round trips, container/worker startup.
        "other_ms": other_ms,
        "llm_calls": len(llm_calls),
        "task_count": len(tasks),
        "iterations": len({c["iteration"] for c in llm_calls if c.get("iteration") is not None}),
        "by_stage": by_stage,
        "slowest_call_ms": max((c.get("duration_ms") or 0 for c in llm_calls), default=0),
        "failed_parses": sum(1 for c in llm_calls if c.get("parsed_ok") is False),
        "errors": sum(1 for c in llm_calls if c.get("error")),
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached_tokens,
        "cache_hit_pct": round(100 * cached_tokens / prompt_tokens) if prompt_tokens else None,
    }


@router.get("/agent/runs/{run_id}/trace")
async def get_run_trace(run_id: str, user: CurrentUser = Depends(get_current_user)):
    """The full audit trail for one run: the action trail (tasks) and the
    reasoning trail (llm_calls) in one payload, plus the timing summary. The
    frontend interleaves the two by created_at."""
    run = await _require_run(run_id, user)
    tasks = await db.fetch("SELECT * FROM agent.tasks WHERE run_id = $1 ORDER BY sequence, created_at", run_id)
    approvals = await db.fetch("SELECT * FROM agent.approvals WHERE run_id = $1 ORDER BY requested_at", run_id)
    questions = await db.fetch("SELECT * FROM agent.questions WHERE run_id = $1 ORDER BY requested_at", run_id)
    llm_calls = await db.fetch("SELECT * FROM agent.llm_calls WHERE run_id = $1 ORDER BY created_at", run_id)

    tasks = [dict(t) for t in tasks]
    llm_calls = [dict(c) for c in llm_calls]
    return dict(run) | {
        "tasks": tasks,
        "approvals": [dict(a) for a in approvals],
        "questions": [dict(q) for q in questions],
        "llm_calls": llm_calls,
        "timing": _timing_summary(dict(run), tasks, llm_calls),
    }


@router.post("/agent/runs/{run_id}/notify")
async def notify_run_updated(run_id: str, user: CurrentUser = Depends(get_current_user)):
    """Internal endpoint: StateStore calls this after updating run state,
    so WebSocket clients can receive the latest state."""
    run_json = await _get_run_json(run_id, user)
    await ws_manager.broadcast_update(run_id, {"type": "state", "data": run_json})
    return {"status": "notified"}


class StartChat(BaseModel):
    goal: str


@router.post("/agent/chat", status_code=202)
async def start_chat(body: StartChat, user: CurrentUser = Depends(get_current_user)):
    """What the frontend's 'Start' button actually calls. Creates the
    agent.runs row itself (same insert POST /agent/runs does — see
    _create_run_row) so the run_id is already known, THEN spawns the real
    inner loop (src/run_from_token.py, mode 'new', now taking that run_id
    as an argument rather than creating its own) as a detached container.
    It calls back into this same API as this user without needing their
    password again — but with a freshly minted actor="agent" token
    (mint_agent_token), not the human's own bearer token, so every route the
    agent's process calls afterward is provably an agent action, not
    indistinguishable from the person who typed the chat message. Returns
    as soon as the row exists — the spawn itself is fire-and-forget; the
    rest streams over the WebSocket."""
    row = await _create_run_row(household_id=user.household_id, goal=body.goal)
    run_id = str(row["run_id"])
    await _spawn_agent_container(["new", run_id, body.goal, user.household_id, mint_agent_token(user)])
    return {"run_id": run_id, "status": "started"}


class ContinueRun(BaseModel):
    message: str


@router.post("/agent/runs/{run_id}/continue", status_code=202)
async def continue_run(run_id: str, body: ContinueRun, user: CurrentUser = Depends(get_current_user)):
    """Continue a run with a follow-up message — spawns
    src/run_from_token.py in mode 'continue', same fire-and-forget
    container pattern as /agent/chat, including the actor="agent" token.
    Already had no real handshake need even in the old design (run_id is
    an argument here, never generated by the child) — this just drops the
    now-pointless stdout read to match."""
    await _require_run(run_id, user)
    # The follow-up turn is recorded by InnerLoop.continue_run, not here —
    # cli.py drives that method directly without ever touching this route, and
    # the transcript has to be complete regardless of which entry point was
    # used. Appending here as well would double-record the web UI's turns.
    await _spawn_agent_container(["continue", run_id, body.message, mint_agent_token(user)])
    return {"run_id": run_id, "status": "continuing"}


# Always scoped to the caller's own household — same fix as event_log.py's
# list_events: no more accepting an arbitrary household_id (or none,
# returning every household's runs).
@router.get("/agent/runs")
async def list_runs(status: str | None = None, limit: int | None = None, user: CurrentUser = Depends(get_current_user)):
    return await db.fetch(
        """
        SELECT * FROM agent.runs
        WHERE household_id = $1 AND ($2::text IS NULL OR status = $2)
        ORDER BY created_at DESC
        LIMIT $3
        """,
        user.household_id,
        status,
        limit or 50,
    )


class UpdateRun(BaseModel):
    status: Literal["running", "awaiting_approval", "awaiting_input", "completed", "failed", "cancelled"] | None = None
    context: dict | None = None
    final_response: str | None = None


@router.patch("/agent/runs/{run_id}")
async def update_run(run_id: str, body: UpdateRun, user: CurrentUser = Depends(get_current_user)):
    await _require_run(run_id, user)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise ApiError(400, "No updatable fields provided")
    sets = [f"{key} = ${i + 1}" for i, key in enumerate(fields)]
    values = list(fields.values())
    if "status" in fields and fields["status"] in ("completed", "failed", "cancelled"):
        sets.append("completed_at = now()")
    values.append(run_id)
    updated = await db.fetchrow(
        f"UPDATE agent.runs SET {', '.join(sets)}, updated_at = now() WHERE run_id = ${len(values)} RETURNING *",
        *values,
    )
    # This column gets overwritten every turn, so the transcript needs each
    # reply appended as its own turn or all but the last one is lost.
    if fields.get("final_response"):
        await _append_message(run_id, "assistant", fields["final_response"])
    return updated


# --- Tasks ------------------------------------------------------------------


class CreateTask(BaseModel):
    description: str
    pet_id: str | None = None
    tool_name: str | None = None
    tool_input: dict | None = None
    sequence: int = 0
    # Which ask this task serves (agent.goals). Nullable so a caller that
    # doesn't track goals still works, but the loop always sets it — it's what
    # lets observe judge one ask at a time and keeps a new request's opening
    # lookups from being mistaken for a repeat of an earlier one.
    goal_id: str | None = None


@router.post("/agent/runs/{run_id}/tasks", status_code=201)
async def create_task(run_id: str, body: CreateTask, user: CurrentUser = Depends(get_current_user)):
    await _require_run(run_id, user)
    return await db.fetchrow(
        """
        INSERT INTO agent.tasks (run_id, pet_id, description, tool_name, tool_input, sequence, goal_id)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        RETURNING *
        """,
        run_id,
        body.pet_id,
        body.description,
        body.tool_name,
        body.tool_input or {},
        body.sequence,
        body.goal_id,
    )


class UpdateTask(BaseModel):
    status: Literal["pending", "in_progress", "done", "failed", "awaiting_approval", "skipped"] | None = None
    # `str` is here because mcp_client.call_tool falls back to returning raw
    # text when a tool's output isn't JSON. Rejecting that with a 422 would
    # fail the whole run over a tool being chatty; a bare string is valid
    # jsonb, and db.py's codec encodes it correctly.
    result: dict | list | str | None = None


async def _require_task(task_id: str, user: CurrentUser) -> dict:
    task = await db.fetchrow(
        """
        SELECT t.*, r.household_id AS run_household_id
        FROM agent.tasks t JOIN agent.runs r ON r.run_id = t.run_id
        WHERE t.task_id = $1
        """,
        task_id,
    )
    if not task:
        raise ApiError(404, "Task not found")
    if task["run_household_id"] is not None and str(task["run_household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this task")
    return task


@router.patch("/agent/tasks/{task_id}")
async def update_task(task_id: str, body: UpdateTask, user: CurrentUser = Depends(get_current_user)):
    await _require_task(task_id, user)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise ApiError(400, "No updatable fields provided")
    sets = []
    values = []
    for key, value in fields.items():
        sets.append(f"{key} = ${len(values) + 1}")
        values.append(value)
    values.append(task_id)
    return await db.fetchrow(
        f"UPDATE agent.tasks SET {', '.join(sets)}, updated_at = now() WHERE task_id = ${len(values)} RETURNING *",
        *values,
    )


# --- Approvals ---------------------------------------------------------------
# The inner loop's side of the contract with the (not-yet-built) outer loop's
# approval gate: it can create a pending approval and pause, but never
# resolve one itself. See Pet Family Docs/inner-loop/05 - Fallback, Evidence,
# and The Boundary.md.


class CreateApproval(BaseModel):
    task_id: str | None = None
    reason: str


@router.post("/agent/runs/{run_id}/approvals", status_code=201)
async def create_approval(run_id: str, body: CreateApproval, user: CurrentUser = Depends(get_current_user)):
    await _require_run(run_id, user)
    return await db.fetchrow(
        "INSERT INTO agent.approvals (run_id, task_id, reason) VALUES ($1, $2, $3) RETURNING *",
        run_id,
        body.task_id,
        body.reason,
    )


class ResolveApproval(BaseModel):
    status: Literal["approved", "rejected"]


async def _require_approval(approval_id: str, user: CurrentUser) -> dict:
    approval = await db.fetchrow(
        """
        SELECT a.*, r.household_id AS run_household_id
        FROM agent.approvals a JOIN agent.runs r ON r.run_id = a.run_id
        WHERE a.approval_id = $1
        """,
        approval_id,
    )
    if not approval:
        raise ApiError(404, "Approval not found")
    if approval["run_household_id"] is not None and str(approval["run_household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this approval")
    return approval


# resolved_by now always comes from the authenticated caller, not a
# caller-supplied string — Pet Family Docs/outer-loop/gateway/00: a human
# actually has to be the one saying yes, which real login is what makes
# meaningful here.
@router.patch("/agent/approvals/{approval_id}")
async def resolve_approval(approval_id: str, body: ResolveApproval, user: CurrentUser = Depends(get_current_user)):
    """Raw bookkeeping write only — does NOT touch the real
    gateway.pending_actions hold or resume the run. Kept for the inner
    loop's own low-level use (see StateStore.resolve_approval). The
    frontend's Approve/Reject buttons should call POST
    /agent/approvals/{id}/resolve below instead, which does the whole job."""
    await _require_approval(approval_id, user)
    approval = await db.fetchrow(
        """
        UPDATE agent.approvals
        SET status = $1, resolved_by = $2, resolved_at = now()
        WHERE approval_id = $3 AND status = 'pending'
        RETURNING *
        """,
        body.status,
        user.user_id,
        approval_id,
    )
    if not approval:
        raise ApiError(404, "Pending approval not found")
    return approval


@router.post("/agent/approvals/{approval_id}/resolve", status_code=202)
async def resolve_approval_and_resume(approval_id: str, body: ResolveApproval, user: CurrentUser = Depends(get_current_user)):
    """What the frontend's Approve/Reject buttons actually call. Does the
    full job cli.py's approve/reject commands do: resolves the real
    gateway.pending_actions hold (executes or permanently skips the
    mutation), refreshes the task's evidence with the gateway's real
    outcome, resolves this run's own approvals bookkeeping row, then
    resumes the inner loop past its pause point — all as one background
    process (src/run_from_token.py, mode 'resolve') so this request doesn't
    block on however long the rest of the run takes.

    The approve/reject decision itself is the human's — recorded via
    user.user_id as resolved_by, above and in gateway.resolve_pending_action.
    But the resumed run keeps executing after this point, so the token handed
    to that resumed process is still a freshly minted actor="agent" one, not
    this request's own human token — the resumption is the agent's continued
    work, not one more human action."""
    approval = await _require_approval(approval_id, user)
    if approval["status"] != "pending":
        # Without this check, a double-click (or a retried request) would
        # still spawn the background process, which would then hit the
        # gateway's own 409 on the already-resolved pending_action and trip
        # the crash-safety net — incorrectly marking an already-finished run
        # 'failed' instead of just no-op'ing the duplicate request.
        raise ApiError(409, f"Approval already {approval['status']}")
    run_id = str(approval["run_id"])
    await _spawn_agent_container(["resolve", run_id, approval_id, body.status, mint_agent_token(user)])
    return {"run_id": run_id, "approval_id": approval_id, "status": "resolving"}


# --- Questions ---------------------------------------------------------------
# The inner loop's *other* pause: a run.status = 'awaiting_input' point where
# the model has run out of information, not permission. Unlike approvals
# there is no gateway.pending_actions counterpart (a question gates nothing)
# and no dedicated resolve-and-resume route: the household just answers in
# chat, and src/loop/orchestrator.py's continue_run resolves the pending
# question itself before re-entering the loop — see the agent_questions
# migration's docstring.


class CreateQuestion(BaseModel):
    task_id: str | None = None
    question_text: str
    # Pickable shortcuts for the household, rendered as buttons in chat. An
    # empty list is the normal case for an open-ended question, and even when
    # options are present a typed answer still resolves the question.
    options: list[str] = []


@router.post("/agent/runs/{run_id}/questions", status_code=201)
async def create_question(run_id: str, body: CreateQuestion, user: CurrentUser = Depends(get_current_user)):
    await _require_run(run_id, user)
    return await db.fetchrow(
        """
        INSERT INTO agent.questions (run_id, task_id, question_text, options)
        VALUES ($1, $2, $3, $4) RETURNING *
        """,
        run_id,
        body.task_id,
        body.question_text,
        body.options,
    )


# --- Goals ----------------------------------------------------------------


class CreateGoal(BaseModel):
    text: str
    origin: Literal["initial", "follow_up"] = "follow_up"
    message_id: str | None = None
    sequence: int = 0


@router.post("/agent/runs/{run_id}/goals", status_code=201)
async def create_goal(run_id: str, body: CreateGoal, user: CurrentUser = Depends(get_current_user)):
    """One ask. A conversation makes several; runs.goal only ever held the
    first (see the f4b8e2c71a95 migration)."""
    await _require_run(run_id, user)
    return await db.fetchrow(
        """
        INSERT INTO agent.goals (run_id, text, origin, message_id, sequence)
        VALUES ($1, $2, $3, $4, $5) RETURNING *
        """,
        run_id,
        body.text,
        body.origin,
        body.message_id,
        body.sequence,
    )


class UpdateGoal(BaseModel):
    """A goal's lifecycle transition.

    `superseded_by_message_id` and `superseded_reason` are required together
    when status is 'superseded', and rejected otherwise — enforced below
    rather than trusted, because the whole point of this shape is that a goal
    cannot be abandoned without an attributable cause. The agent-side
    validator (src/loop/llm_json.normalize_goal_updates) drops a model's
    unsupported supersede before it ever gets here; this is the second line,
    so a bug or a direct API call can't bypass it either.
    """

    status: Literal["open", "satisfied", "superseded"]
    superseded_by_message_id: str | None = None
    superseded_reason: str | None = None


@router.patch("/agent/goals/{goal_id}")
async def update_goal(goal_id: str, body: UpdateGoal, user: CurrentUser = Depends(get_current_user)):
    goal = await db.fetchrow("SELECT * FROM agent.goals WHERE goal_id = $1", goal_id)
    if not goal:
        raise ApiError(404, "Goal not found")
    run = await db.fetchrow("SELECT household_id FROM agent.runs WHERE run_id = $1", goal["run_id"])
    if not run or str(run["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this goal")

    if body.status == "superseded":
        if not (body.superseded_by_message_id and (body.superseded_reason or "").strip()):
            raise ApiError(
                400,
                "A superseded goal needs both superseded_by_message_id and superseded_reason — "
                "an ask can only be dropped by pointing at what the household said, never on inference alone",
            )
    elif body.superseded_by_message_id or body.superseded_reason:
        raise ApiError(400, "superseded_* fields only apply to status='superseded'")

    return await db.fetchrow(
        """
        UPDATE agent.goals
           SET status = $1,
               superseded_by_message_id = $2,
               superseded_reason = $3,
               resolved_at = CASE WHEN $1 IN ('satisfied', 'superseded') THEN now() ELSE NULL END,
               updated_at = now()
         WHERE goal_id = $4
        RETURNING *
        """,
        body.status,
        body.superseded_by_message_id,
        body.superseded_reason,
        goal_id,
    )


class CreateMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


@router.post("/agent/runs/{run_id}/messages", status_code=201)
async def create_message(run_id: str, body: CreateMessage, user: CurrentUser = Depends(get_current_user)):
    """One conversational turn. Called by the inner loop for a follow-up
    message, so the transcript is recorded wherever the loop was entered from
    — the chat UI's /continue route and cli.py's direct InnerLoop call alike.
    Run creation and final responses record themselves in _create_run_row and
    update_run, which both paths already go through."""
    await _require_run(run_id, user)
    message_id = await _append_message(run_id, body.role, body.content)
    # message_id goes back so the caller can anchor a goal (or a supersede) to
    # this exact turn — see agent.goals.message_id.
    return {"run_id": run_id, "role": body.role, "message_id": message_id}


class ResolveQuestion(BaseModel):
    answer_text: str


async def _require_question(question_id: str, user: CurrentUser) -> dict:
    question = await db.fetchrow(
        """
        SELECT q.*, r.household_id AS run_household_id
        FROM agent.questions q JOIN agent.runs r ON r.run_id = q.run_id
        WHERE q.question_id = $1
        """,
        question_id,
    )
    if not question:
        raise ApiError(404, "Question not found")
    if question["run_household_id"] is not None and str(question["run_household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this question")
    return question


# resolved_by comes from the authenticated caller for the same reason it does
# on resolve_approval — but note who the caller actually is here: this is
# called by the agent process itself (src/state/store.py's resolve_question,
# from InnerLoop.continue_run), using the freshly-minted agent token for the
# run, at the moment the household's chat reply is folded in as the answer.
@router.patch("/agent/questions/{question_id}")
async def resolve_question(question_id: str, body: ResolveQuestion, user: CurrentUser = Depends(get_current_user)):
    await _require_question(question_id, user)
    question = await db.fetchrow(
        """
        UPDATE agent.questions
        SET status = 'answered', answer_text = $1, resolved_by = $2, resolved_at = now()
        WHERE question_id = $3 AND status = 'pending'
        RETURNING *
        """,
        body.answer_text,
        user.user_id,
        question_id,
    )
    if not question:
        raise ApiError(404, "Pending question not found")
    return question
