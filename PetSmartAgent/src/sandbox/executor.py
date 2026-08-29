import json
import os
import re

from config.settings import sandbox_db_readonly_dsn
from models.base import Message
from models.router import ModelRouter

# Two of these routinely go to schema discovery before any real work starts,
# so 6 left roughly four for the actual analysis — verified too tight in run
# eea2e1e8, where 5 of 8 sandbox tasks returned "hit its step limit before
# finishing" and the run took 7.5 minutes producing partial answers.
_MAX_STEPS = 12
_OUTPUT_CHAR_LIMIT = 4000
_DB_ROW_LIMIT = 200

_DISALLOWED_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|grant|revoke|truncate|copy|create|call|vacuum|do)\b",
    re.IGNORECASE,
)

_PREAMBLE = (
    "You are a one-off fallback for a pet-care agent. A task came up that has no dedicated "
    "tool for it. Do the smallest amount of work needed to complete the task below, then stop.\n\n"
)

_RUN_ACTION = (
    '  {"action": "run", "command": "<shell command>"} — runs inside an isolated Docker '
    "container (python:3.12-slim). No network access, no database access.\n"
)

_QUERY_DB_ACTION = (
    '  {"action": "query_db", "sql": "<a single SELECT statement>"} — runs a READ-ONLY query '
    "against the pet_family_memory Postgres database, for data-analysis tasks. Only SELECT/WITH "
    "queries are permitted; results are capped and truncated.\n"
    "\nThe data is spread across FIVE schemas, and you can read all of them — always "
    "schema-qualify your tables:\n"
    "  public       — pets, households, and per-pet profile tables (pet_attributes, "
    "pet_allergies, pet_grooming_prefs, …)\n"
    "  food_orders  — orders, order_items (line_total is the money), products, customers\n"
    "  petshotel    — reservations (total_price is the money), packages, suites, slots\n"
    "  salon        — appointments, services (price is the money), groomers, calendar_slots\n"
    "  loyalty      — accounts, redemptions\n"
    "To explore, query information_schema.columns for a specific table, or "
    "information_schema.tables WHERE table_schema IN ('public','food_orders','petshotel',"
    "'salon','loyalty'). Don't restrict exploration to 'public' — every schema above is "
    "readable, and for anything about money the answer is in food_orders, petshotel or salon, "
    "NOT in public.\n"
    "\nOne trap to avoid: public.event_log is an audit log of tool calls the agent has already "
    "made, so the same reservation or order appears in it once per call and its JSON is a "
    "snapshot, not current state. Never compute totals from event_log — aggregate the real "
    "tables above instead, or you will double-count.\n"
)

_FINISH_ACTION = (
    '  {"action": "finish", "output": "<what you did and found>"} — reports the result and ends '
    "the task.\n\n"
)

_CLOSING = "Respond with ONLY one JSON object matching one of the shapes above — nothing else."


def _system_instructions(*, can_run: bool, can_query_db: bool) -> str:
    """Only advertise the actions this environment can actually service.
    Listing `run` where there is no Docker daemon (the containerized agent —
    see Dockerfile.agent) just invites the model to burn its step budget on
    an action that can only ever come back as an error."""
    actions = ""
    if can_run:
        actions += _RUN_ACTION
    if can_query_db:
        actions += _QUERY_DB_ACTION
    count = "two actions" if can_run and can_query_db else "one action"
    return f"{_PREAMBLE}You have {count} available, plus a way to finish:\n{actions}{_FINISH_ACTION}{_CLOSING}"


class SandboxUnavailable(RuntimeError):
    pass


class SandboxStepLimit(RuntimeError):
    """Ran out of steps without the model ever calling `finish`. Raised rather
    than returned as an output string: act.py records a raised error as a
    FAILED task carrying the message, which is what stops a half-finished
    exploration from being read downstream as a real finding. Run eea2e1e8
    is the case that proved it — four such tasks came back status=done with
    "last known state may be incomplete", and the totals in them reached the
    person as though they were answers."""


class SandboxExecutor:
    """Fallback for Pet Family Docs/inner-loop/05 - Fallback, Evidence, and
    The Boundary.md: "a sandbox — an isolated space where the agent can
    write and run a bit of code on the spot... a fallback for one-off
    situations, not a replacement for real tools." Act (src/loop/act.py)
    calls this only when Plan proposes a task with tool_name=None, meaning no
    registered MCP tool fits.

    A small local ReAct-style loop, not the OpenAI Agents SDK's SandboxAgent
    (which this replaced) — that package added an OpenAI-owned sandbox
    product/billing surface on top of a model call that was already going to
    be OpenAI. This keeps the model call (via the same ModelClient/
    ModelRouter every other stage uses — config/models.yaml's
    `sandbox_fallback` task) but runs the execution side locally: a Docker
    container for shell commands, and a direct read-only Postgres connection
    for data-analysis queries.

    Credential isolation is deliberate: the sandboxed container never sees
    database credentials at all. `query_db` is handled by this class itself,
    host-side, using a dedicated read-only DB role (see
    MemorySetup/alembic/versions/ac3dbabb0e93_sandbox_readonly_role.py) — so
    even a fully adversarial command running inside the container has no path
    to a write credential. The keyword check in `_reject_unsafe_sql` is a
    fast, clear error for the model's own mistakes; the read-only role's
    grants are the actual enforcement boundary.

    The two execution capabilities degrade independently (see is_available).
    Inside the containerized agent (Dockerfile.agent) there is no docker.sock
    by design, so `run` is unavailable and the sandbox operates in query-only
    mode — which is enough for the data-analysis tasks that are the realistic
    reason Plan emits a tool_name=None task in the first place.
    """

    @property
    def can_run_commands(self) -> bool:
        """Whether the `run` action has somewhere to execute. False inside the
        containerized agent (Dockerfile.agent), which deliberately does NOT
        mount the host's docker.sock — see that file's header."""
        try:
            import docker
        except ImportError:
            return False
        try:
            docker.from_env().ping()
        except Exception:  # noqa: BLE001 — any failure to reach the daemon means unavailable
            return False
        return True

    @property
    def can_query_db(self) -> bool:
        """Whether the `query_db` action has a credential. This one needs no
        Docker at all: the query runs host-side in THIS process against the
        read-only role, never inside the sandboxed container (see the class
        docstring on credential isolation)."""
        return sandbox_db_readonly_dsn() is not None

    @property
    def is_available(self) -> bool:
        """The sandbox needs a model key plus at least one way to do work.
        Docker and the read-only DB role are independent capabilities, not a
        single all-or-nothing precondition: a data-analysis task ("how much
        have we spent on the pets?") only ever needs query_db, and refusing
        it for want of a Docker daemon strands the entire fallback path in
        the one environment the agent actually runs in."""
        if not os.environ.get("OPENAI_API_KEY"):
            return False
        return self.can_run_commands or self.can_query_db

    async def run(self, task_description: str) -> dict:
        if not os.environ.get("OPENAI_API_KEY"):
            raise SandboxUnavailable("Sandbox is unavailable — OPENAI_API_KEY is not set. See src/.env.example.")

        can_run, can_query_db = self.can_run_commands, self.can_query_db
        if not (can_run or can_query_db):
            raise SandboxUnavailable(
                "Sandbox is unavailable — needs either a reachable Docker daemon (for shell "
                "commands) or SANDBOX_DB_RO_USER/SANDBOX_DB_RO_PASSWORD (for read-only "
                "queries), and has neither. See src/.env.example."
            )

        if not can_run:
            # Query-only mode: no container to create, nothing to tear down.
            return await self._loop(task_description, None, can_run=False, can_query_db=can_query_db)

        import docker as docker_sdk

        client = docker_sdk.from_env()
        container = client.containers.run(
            "python:3.12-slim",
            command="sleep infinity",
            detach=True,
            mem_limit="512m",
            network_disabled=True,
        )

        try:
            return await self._loop(task_description, container, can_run=True, can_query_db=can_query_db)
        finally:
            container.stop(timeout=2)
            container.remove(force=True)

    async def _loop(self, task_description: str, container, *, can_run: bool, can_query_db: bool) -> dict:
        router = ModelRouter()
        messages = [
            Message("system", _system_instructions(can_run=can_run, can_query_db=can_query_db)),
            Message("user", f"Task: {task_description}"),
        ]

        for _ in range(_MAX_STEPS):
            reply = await router.for_task("sandbox_fallback").complete(messages, json_mode=True)
            messages.append(Message("assistant", reply))

            try:
                action = json.loads(reply)
            except json.JSONDecodeError:
                messages.append(Message("user", "That wasn't valid JSON. Respond with only the JSON object."))
                continue

            kind = action.get("action")
            if kind == "finish":
                return {"output": action.get("output", "")}
            elif kind == "run":
                observation = (
                    self._run_command(container, action.get("command", ""))
                    if container is not None
                    else 'Shell commands are unavailable here. Use "query_db" or "finish".'
                )
            elif kind == "query_db":
                observation = await self._query_db(action.get("sql", ""))
            else:
                usable = ['"run"'] if can_run else []
                usable += ['"query_db"'] if can_query_db else []
                usable.append('"finish"')
                observation = f"Unknown action {kind!r}. Use {', '.join(usable)}."

            messages.append(Message("user", observation[:_OUTPUT_CHAR_LIMIT]))

        raise SandboxStepLimit(
            f"Sandbox stopped after {_MAX_STEPS} steps without reaching an answer — no result "
            "was produced. Don't retry the same task verbatim; narrow it to one specific "
            "question, or use a dedicated tool if one now fits."
        )

    def _run_command(self, container, command: str) -> str:
        if not command.strip():
            return "No command given."
        exit_code, output = container.exec_run(["sh", "-c", command], demux=True)
        stdout, stderr = output if isinstance(output, tuple) else (output, None)
        parts = [f"exit_code={exit_code}"]
        if stdout:
            parts.append(f"stdout:\n{stdout.decode(errors='replace')}")
        if stderr:
            parts.append(f"stderr:\n{stderr.decode(errors='replace')}")
        return "\n".join(parts)

    async def _query_db(self, sql: str) -> str:
        sql = sql.strip().rstrip(";")
        if not sql:
            return "No SQL given."
        if not re.match(r"(?is)^\s*(select|with)\b", sql):
            return "Rejected: only SELECT (or WITH ... SELECT) statements are permitted."
        if _DISALLOWED_SQL.search(sql):
            return "Rejected: query contains a disallowed keyword (only read-only SELECT queries are permitted)."
        if ";" in sql:
            return "Rejected: only a single statement is permitted."

        dsn = sandbox_db_readonly_dsn()
        if not dsn:
            return (
                "query_db unavailable — SANDBOX_DB_RO_USER/SANDBOX_DB_RO_PASSWORD aren't set. "
                "See src/.env.example."
            )

        import asyncpg

        if "limit" not in sql.lower():
            sql = f"{sql} LIMIT {_DB_ROW_LIMIT}"

        conn = await asyncpg.connect(dsn)
        try:
            rows = await conn.fetch(sql)
        except Exception as err:  # noqa: BLE001 — a bad/rejected query is a normal outcome to report back
            return f"Query failed: {err}"
        finally:
            await conn.close()

        return json.dumps([dict(row) for row in rows], default=str)
