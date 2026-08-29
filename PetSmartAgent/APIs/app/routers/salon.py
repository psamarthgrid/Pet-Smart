from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db, gateway
from app.auth import CurrentUser, get_current_user, require_household_match, require_pet_match
from app.errors import ApiError
from app.embeddings import embed_text, to_pg_vector

router = APIRouter()


@router.get("/salon/services")
async def list_services(species: str | None = None, user: CurrentUser = Depends(get_current_user)):
    return await db.fetch(
        """
        SELECT * FROM salon.services
        WHERE is_active = true AND ($1::text IS NULL OR $1 = ANY(species_compatibility))
        ORDER BY name
        """,
        species,
    )


@router.get("/salon/services/search")
async def search_services(q: str, limit: int | None = None, user: CurrentUser = Depends(get_current_user)):
    vec = to_pg_vector(await embed_text(q))
    return await db.fetch(
        """
        SELECT s.*, 1 - (se.embedding <=> $1::vector) AS similarity
        FROM salon.service_embeddings se
        JOIN salon.services s ON s.service_id = se.service_id
        WHERE s.is_active = true
        ORDER BY se.embedding <=> $1::vector
        LIMIT $2
        """,
        vec,
        limit or 10,
    )


def _as_utc(value: str) -> datetime:
    """Parse an ISO datetime and pin it to UTC when it carries no offset.

    asyncpg's timestamptz codec needs a real datetime, not an ISO string (an
    explicit ::timestamptz cast doesn't help). It also binds a NAIVE datetime
    in the server process's LOCAL timezone — so a model asking for
    "2026-09-02T09:00:00" on a host at UTC+5:30 was silently querying
    03:30-04:30 UTC and getting no rows back, while the same request written
    "...T09:00:00+00:00" worked. That mismatch was invisible for as long as an
    empty window just returned `[]`; the times in these results are all UTC,
    so an offsetless one means UTC here too.
    """
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@router.get("/salon/availability")
async def get_availability(
    from_date: str, to_date: str, groomer_id: str | None = None, user: CurrentUser = Depends(get_current_user)
):
    """Open grooming slots in a window, plus a plain-language `message`.

    The shape is a dict in BOTH the found and not-found cases, deliberately.
    An empty list is the single easiest thing for a planner to misread as
    success — verified from a real run where four availability checks each
    returned `[]` and the agent went on asking the household to pick a slot
    for three rounds. Saying "nothing available, nearest opening is X" in
    words is far harder to skip past, and hands over the alternative to offer
    instead of a dead end.

    Never varies its shape by outcome: `slot_id` (which
    book_grooming_appointment needs) always lives under `slots`, so the
    caller has one place to look rather than having to guess from whether
    anything was found. Matches petshotel's availability route, which already
    returns a dict.
    """
    start, end = _as_utc(from_date), _as_utc(to_date)
    # groomer_name is joined in so a "which groomer?" question can offer real
    # names. Without it the only groomer identifier on a slot is the raw
    # groomer_id, and the planner offered the household a choice between two
    # UUIDs.
    slots = await db.fetch(
        """
        SELECT cs.*, g.name AS groomer_name, g.store_location
        FROM salon.calendar_slots cs
        JOIN salon.groomers g ON g.groomer_id = cs.groomer_id
        WHERE cs.status = 'available'
          AND ($1::uuid IS NULL OR cs.groomer_id = $1)
          AND cs.slot_start >= $2 AND cs.slot_start <= $3
        ORDER BY cs.slot_start
        """,
        groomer_id,
        start,
        end,
    )

    # Report the times actually queried, not the caller's raw strings — an
    # offsetless input is normalized above, and echoing the original text
    # would let this message contradict its own results.
    window = f"{start.isoformat()} and {end.isoformat()}"

    if slots:
        return {
            "slots": [dict(s) for s in slots],
            "message": f"{len(slots)} open slot(s) between {window}.",
        }

    # Nothing in the window — look past it so "no" comes with a usable next
    # step rather than leaving the planner to guess another range.
    nearest = await db.fetchrow(
        """
        SELECT cs.*, g.name AS groomer_name, g.store_location
        FROM salon.calendar_slots cs
        JOIN salon.groomers g ON g.groomer_id = cs.groomer_id
        WHERE cs.status = 'available'
          AND ($1::uuid IS NULL OR cs.groomer_id = $1)
          AND cs.slot_start > $2
        ORDER BY cs.slot_start
        LIMIT 1
        """,
        groomer_id,
        end,
    )
    if nearest:
        message = (
            f"No open grooming slots between {window}. "
            f"The nearest opening after that is {nearest['slot_start'].isoformat()}. "
            "Offer that (or ask about another day) rather than asking which slot they want."
        )
    else:
        message = (
            f"No open grooming slots between {window}, and none at all after it. "
            "Do not ask which slot they want — there are none to choose from."
        )
    return {"slots": [], "message": message, "nearest_available": dict(nearest) if nearest else None}


class BookAppointment(BaseModel):
    household_id: str
    pet_id: str
    slot_id: str
    service_id: str


async def _service_price(service_id: str) -> float:
    service = await db.fetchrow("SELECT price FROM salon.services WHERE service_id = $1", service_id)
    if not service:
        raise ApiError(404, "Service not found")
    return float(service["price"])


# The write_financial executor — registered with the gateway so an approved
# pending action can re-run exactly this once a human signs off, per
# Pet Family Docs/outer-loop/gateway/00 - The Policy Engine and Human
# Approval.md ("that one specific action goes through"). Called directly by
# the route below when nothing needs gating, and by
# gateway.resolve_pending_action otherwise — either way, this is the only
# place the actual mutation happens.
async def _execute_book_appointment(tool_input: dict) -> dict:
    body = BookAppointment(**tool_input)
    async with db.transaction() as conn:
        slot = await conn.fetchrow(
            "SELECT * FROM salon.calendar_slots WHERE slot_id = $1 AND status = 'available' FOR UPDATE",
            body.slot_id,
        )
        if not slot:
            raise ApiError(409, "Slot is not available")

        await conn.execute(
            "UPDATE salon.calendar_slots SET status = 'booked', pet_id = $1 WHERE slot_id = $2",
            body.pet_id,
            body.slot_id,
        )

        row = await conn.fetchrow(
            """
            INSERT INTO salon.appointments (household_id, pet_id, slot_id, service_id, groomer_id, status)
            VALUES ($1, $2, $3, $4, $5, 'scheduled')
            RETURNING *
            """,
            body.household_id,
            body.pet_id,
            body.slot_id,
            body.service_id,
            slot["groomer_id"],
        )
        return dict(row)


gateway.register_executor("book_grooming_appointment", _execute_book_appointment)


@router.post("/salon/appointments", status_code=201)
async def book_appointment(body: BookAppointment, user: CurrentUser = Depends(get_current_user)):
    require_household_match(user, body.household_id)
    await require_pet_match(user, body.pet_id)

    amount = await _service_price(body.service_id)
    # Must happen BEFORE the mutation, not after — Pet Family Docs/outer-loop/
    # gateway/00: "no booking confirms until a real yes comes back." If this
    # raises PendingApproval, _execute_book_appointment below never runs.
    await gateway.gate_action(
        household_id=body.household_id, tool_name="book_grooming_appointment", tool_input=body.model_dump(), amount=amount
    )
    return await _execute_book_appointment(body.model_dump())


class Reschedule(BaseModel):
    new_slot_id: str


async def _require_appointment_owner(appointment_id: str, user: CurrentUser) -> dict:
    appt = await db.fetchrow("SELECT * FROM salon.appointments WHERE appointment_id = $1", appointment_id)
    if not appt:
        raise ApiError(404, "Appointment not found")
    if str(appt["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this appointment")
    return appt


@router.patch("/salon/appointments/{appointment_id}/reschedule")
async def reschedule_appointment(appointment_id: str, body: Reschedule, user: CurrentUser = Depends(get_current_user)):
    await _require_appointment_owner(appointment_id, user)
    async with db.transaction() as conn:
        appt = await conn.fetchrow(
            "SELECT * FROM salon.appointments WHERE appointment_id = $1 AND status = 'scheduled' FOR UPDATE",
            appointment_id,
        )
        if not appt:
            raise ApiError(404, "Scheduled appointment not found")

        new_slot = await conn.fetchrow(
            "SELECT * FROM salon.calendar_slots WHERE slot_id = $1 AND status = 'available' FOR UPDATE",
            body.new_slot_id,
        )
        if not new_slot:
            raise ApiError(409, "New slot is not available")

        await conn.execute(
            "UPDATE salon.calendar_slots SET status = 'available', pet_id = NULL WHERE slot_id = $1", appt["slot_id"]
        )
        await conn.execute(
            "UPDATE salon.calendar_slots SET status = 'booked', pet_id = $1 WHERE slot_id = $2",
            appt["pet_id"],
            body.new_slot_id,
        )
        row = await conn.fetchrow(
            """
            UPDATE salon.appointments
            SET slot_id = $1, groomer_id = $2, updated_at = now()
            WHERE appointment_id = $3
            RETURNING *
            """,
            body.new_slot_id,
            new_slot["groomer_id"],
            appointment_id,
        )
        return dict(row)


@router.post("/salon/appointments/{appointment_id}/cancel")
async def cancel_appointment(appointment_id: str, user: CurrentUser = Depends(get_current_user)):
    await _require_appointment_owner(appointment_id, user)

    # Held for a human every time — cancelling releases the calendar slot
    # below, so re-running this does not restore the appointment. Same
    # ordering rule as book_appointment: gate before mutating. See
    # gateway._DESTRUCTIVE_TOOLS.
    await gateway.gate_action(
        household_id=user.household_id,
        tool_name="cancel_grooming_appointment",
        tool_input={"appointment_id": appointment_id},
    )
    return await _execute_cancel_appointment({"appointment_id": appointment_id})


async def _execute_cancel_appointment(tool_input: dict) -> dict:
    """The real mutation, standalone so the gateway can run it after a human
    approves a held cancellation — same pattern as _execute_book_appointment."""
    appointment_id = tool_input["appointment_id"]
    async with db.transaction() as conn:
        appt = await conn.fetchrow(
            """
            UPDATE salon.appointments SET status = 'cancelled', updated_at = now()
            WHERE appointment_id = $1 AND status = 'scheduled'
            RETURNING *
            """,
            appointment_id,
        )
        if not appt:
            raise ApiError(404, "Scheduled appointment not found")
        await conn.execute(
            "UPDATE salon.calendar_slots SET status = 'available', pet_id = NULL WHERE slot_id = $1", appt["slot_id"]
        )
        return dict(appt)


gateway.register_executor("cancel_grooming_appointment", _execute_cancel_appointment)
