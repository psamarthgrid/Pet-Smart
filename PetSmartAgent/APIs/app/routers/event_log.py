from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db
from app.auth import CurrentUser, get_current_user, require_household_match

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
# household_id is optional (some events aren't household-scoped at all), so
# this only checks it against the caller when one is actually present.
@router.post("/event-log", status_code=201)
async def log_event(body: LogEvent, user: CurrentUser = Depends(get_current_user)):
    if body.household_id is not None:
        require_household_match(user, body.household_id)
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


# Always scoped to the caller's own household — previously this accepted an
# arbitrary household_id (or none, returning every household's log) with no
# check at all, which is exactly the "quiet leak" Pet Family Docs/outer-loop/
# gateway/03 - Why Identity Check Never Gets Skipped.md warns about for reads.
@router.get("/event-log")
async def list_events(limit: int | None = None, user: CurrentUser = Depends(get_current_user)):
    return await db.fetch(
        "SELECT * FROM public.event_log WHERE household_id = $1 ORDER BY created_at DESC LIMIT $2",
        user.household_id,
        limit or 50,
    )
