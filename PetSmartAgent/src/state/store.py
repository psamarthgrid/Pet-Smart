import sys

import httpx

from config.settings import api_base_url


def _clean(params: dict | None) -> dict | None:
    if not params:
        return None
    return {k: v for k, v in params.items() if v is not None}


class StateStore:
    """Thin HTTP client to the APIs service's /agent/* (and, for approve/
    reject, /gateway/*) endpoints. This is the ONLY thing in src/ that's
    allowed to persist run/task/approval state — every mutating method on
    RunState goes through here, so "added to state" and "added to the DB"
    can never drift apart.

    Every one of those routes now requires a bearer token (see
    APIs/app/auth.py) — this class carries one for its whole lifetime, same
    pattern as MCPClient. There is deliberately no way to construct this
    without one; the earlier version of this file predated real auth and
    called these routes unauthenticated, which stopped working the moment
    the routes were retrofitted (see GATEWAY.md).
    """

    def __init__(self, access_token: str):
        self._access_token = access_token

    async def _request(self, method: str, path: str, *, params: dict | None = None, json: dict | None = None):
        headers = {"Authorization": f"Bearer {self._access_token}"}
        async with httpx.AsyncClient(base_url=api_base_url(), timeout=30.0) as client:
            res = await client.request(method, path, params=_clean(params), headers=headers, json=json)
            data = res.json() if res.content else None
            if res.is_error:
                message = data.get("error") if isinstance(data, dict) else res.text
                raise RuntimeError(f"{method} {path} failed ({res.status_code}): {message}")
            return data

    async def create_run(self, *, household_id, goal, trigger_type, trigger_source=None, context=None) -> dict:
        return await self._request(
            "POST",
            "/agent/runs",
            json={
                "household_id": household_id,
                "goal": goal,
                "trigger_type": trigger_type,
                "trigger_source": trigger_source,
                "context": context,
            },
        )

    async def notify_run(self, run_id: str) -> None:
        """Tells the API to broadcast this run's current state to any
        WebSocket clients watching it. Best-effort: a dropped notification
        just means the frontend's next poll/reconnect catches up instead of
        seeing it live — it must never fail the actual mutation it follows.

        It reports to stderr rather than discarding, though. Every incremental
        update the chat window shows depends on these landing, so a
        *systematically* broken notify (wrong API_BASE_URL from inside a
        container, say) is the difference between the UI streaming and the UI
        appearing to do nothing until the run ends — and swallowing it
        silently made that failure indistinguishable from success."""
        try:
            await self._request("POST", f"/agent/runs/{run_id}/notify")
        except Exception as err:  # noqa: BLE001 — must never fail the mutation it follows
            print(f"[notify] run {run_id} broadcast failed: {err}", file=sys.stderr)

    async def record_llm_call(self, run_id: str, **fields) -> None:
        """Appends one row to agent.llm_calls — the audit trail of what each
        model was actually asked and what it answered (models/tracing.py).

        Best-effort, same as notify_run above: a trace is diagnostic, and
        losing one must never fail the run it was describing. Unlike
        notify_run this does not swallow silently — the caller
        (TracedClient._record) reports to stderr, because a trace that is
        both broken and quiet looks exactly like one that works."""
        await self._request("POST", f"/agent/runs/{run_id}/llm-calls", json=fields)

    async def get_run(self, run_id: str) -> dict:
        return await self._request("GET", f"/agent/runs/{run_id}")

    async def list_runs(self, *, status=None, limit=None) -> list[dict]:
        # Always the caller's own household now — the API scopes this from
        # the token, not a parameter (see APIs/app/routers/agent_runs.py).
        return await self._request("GET", "/agent/runs", params={"status": status, "limit": limit})

    async def update_run(self, run_id: str, **fields) -> dict:
        return await self._request("PATCH", f"/agent/runs/{run_id}", json=fields)

    async def create_task(self, run_id: str, *, description, tool_name=None, tool_input=None, pet_id=None, sequence=0) -> dict:
        return await self._request(
            "POST",
            f"/agent/runs/{run_id}/tasks",
            json={
                "description": description,
                "tool_name": tool_name,
                "tool_input": tool_input,
                "pet_id": pet_id,
                "sequence": sequence,
            },
        )

    async def update_task(self, task_id: str, **fields) -> dict:
        return await self._request("PATCH", f"/agent/tasks/{task_id}", json=fields)

    async def create_approval(self, run_id: str, *, task_id, reason) -> dict:
        return await self._request("POST", f"/agent/runs/{run_id}/approvals", json={"task_id": task_id, "reason": reason})

    async def resolve_approval(self, approval_id: str, *, status) -> dict:
        """Resolves THIS run's own bookkeeping row — resolved_by is always
        the token's own user now (see agent_runs.py), not a caller-supplied
        string. This does not, by itself, execute or reject the real
        action — that's resolve_gateway_pending_action, below. cli.py's
        approve/reject commands call both."""
        return await self._request("PATCH", f"/agent/approvals/{approval_id}", json={"status": status})

    async def resolve_gateway_pending_action(self, pending_action_id: str, *, status) -> dict:
        """The real thing: POST /gateway/pending-actions/{id}/resolve —
        APIs/app/gateway.py either performs the held mutation (approved) or
        just marks it resolved with nothing executed (rejected). See
        Pet Family Docs/outer-loop/gateway/00 - The Policy Engine and Human
        Approval.md."""
        return await self._request("POST", f"/gateway/pending-actions/{pending_action_id}/resolve", json={"status": status})

    async def create_message(self, run_id: str, *, role: str, content: str) -> dict:
        """Record one conversational turn (see the be71c4d9f2a0 migration).
        Only the loop's own follow-up turns need this explicitly — the goal and
        each final response are recorded by the create-run and update-run
        routes, which every entry point already goes through."""
        return await self._request("POST", f"/agent/runs/{run_id}/messages", json={"role": role, "content": content})

    async def create_question(self, run_id: str, *, question_text, options=None) -> dict:
        return await self._request(
            "POST",
            f"/agent/runs/{run_id}/questions",
            json={"question_text": question_text, "options": options or []},
        )

    async def resolve_question(self, question_id: str, *, answer_text) -> dict:
        """Bookkeeping only, same shape as resolve_approval — there is no
        gateway-side counterpart to resolve here, since a question never
        gated a mutation in the first place."""
        return await self._request("PATCH", f"/agent/questions/{question_id}", json={"answer_text": answer_text})
