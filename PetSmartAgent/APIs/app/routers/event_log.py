from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app import db

router = APIRouter()


class LogEvent(BaseModel):
    household_id: str | None = None
    pet_id: str | None = None
    actor: str
    tool_name: str | None = None
    action: str
    input: Any | None = None
    output: Any | None = None
    status: Literal["success", "failed", "rolled_back"] = "success"


# The MCP server calls this once per tool invocation so every agent action is
# replayable/auditable per public.event_log's design intent — see
# MemorySetup/schema-design-orders-salon-petshotel.md and
# Pet Family Docs/memory/Pet Family - Memory & Context Data Model.md §3.4.
@router.post("/event-log", status_code=201)
async def log_event(body: LogEvent):
    return await db.fetchrow(
        """
        INSERT INTO public.event_log (household_id, pet_id, actor, tool_name, action, input, output, status)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        RETURNING *
        """,
        body.household_id,
        body.pet_id,
        body.actor,
        body.tool_name,
        body.action,
        body.input if body.input is not None else {},
        body.output if body.output is not None else {},
        body.status,
    )


@router.get("/event-log")
async def list_events(household_id: str | None = None, limit: int | None = None):
    return await db.fetch(
        """
        SELECT * FROM public.event_log
        WHERE ($1::uuid IS NULL OR household_id = $1)
        ORDER BY created_at DESC
        LIMIT $2
        """,
        household_id,
        limit or 50,
    )
