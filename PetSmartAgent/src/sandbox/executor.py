import json
import os
import re

from config.settings import sandbox_db_readonly_dsn
from models.base import Message
from models.router import ModelRouter

_MAX_STEPS = 6
_OUTPUT_CHAR_LIMIT = 4000
_DB_ROW_LIMIT = 200

_DISALLOWED_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|grant|revoke|truncate|copy|create|call|vacuum|do)\b",
    re.IGNORECASE,
)

_SYSTEM_INSTRUCTIONS = (
    "You are a one-off fallback for a pet-care agent. A task came up that has no dedicated "
    "tool for it. Do the smallest amount of work needed to complete the task below, then stop.\n\n"
    "You have two actions available, plus a way to finish:\n"
    '  {"action": "run", "command": "<shell command>"} — runs inside an isolated Docker '
    "container (python:3.12-slim). No network access, no database access.\n"
    '  {"action": "query_db", "sql": "<a single SELECT statement>"} — runs a READ-ONLY query '
    "against the pet_family_memory Postgres database, for data-analysis tasks. You don't know "
    "the schema in advance — start with something like SELECT table_name FROM "
    "information_schema.tables WHERE table_schema = 'public' to explore it, or query "
    "information_schema.columns for a specific table. Only SELECT/WITH queries are permitted; "
    "results are capped and truncated.\n"
    '  {"action": "finish", "output": "<what you did and found>"} — reports the result and ends '
    "the task.\n\n"
    "Respond with ONLY one JSON object matching one of the shapes above — nothing else."
)


class SandboxUnavailable(RuntimeError):
    pass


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

    NOTE: wired up against the installed `docker` SDK and `asyncpg`, but not
    yet exercised end-to-end here — verify once both a local Docker daemon
    and the read-only DB role are actually available.
    """

    @property
    def is_available(self) -> bool:
        if not os.environ.get("OPENAI_API_KEY"):
            return False
        try:
            import docker  # noqa: F401
        except ImportError:
            return False
        try:
            docker.from_env().ping()
        except Exception:  # noqa: BLE001 — any failure to reach the daemon means unavailable
            return False
        return True

    async def run(self, task_description: str) -> dict:
        if not self.is_available:
            raise SandboxUnavailable(
                "Sandbox is unavailable — requires OPENAI_API_KEY plus a running local Docker "
                "daemon. See src/.env.example."
            )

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
            return await self._loop(task_description, container)
        finally:
            container.stop(timeout=2)
            container.remove(force=True)

    async def _loop(self, task_description: str, container) -> dict:
        router = ModelRouter()
        messages = [
            Message("system", _SYSTEM_INSTRUCTIONS),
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
                observation = self._run_command(container, action.get("command", ""))
            elif kind == "query_db":
                observation = await self._query_db(action.get("sql", ""))
            else:
                observation = f'Unknown action {kind!r}. Use "run", "query_db", or "finish".'

            messages.append(Message("user", observation[:_OUTPUT_CHAR_LIMIT]))

        return {"output": "Sandbox hit its step limit before finishing. Last known state may be incomplete."}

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
