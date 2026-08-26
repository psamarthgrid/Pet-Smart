from datetime import datetime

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


# asyncpg's timestamptz codec needs a real datetime, same as `date` needs a
# real date — an ISO string won't bind even with an explicit ::timestamptz cast.
@router.get("/salon/availability")
async def get_availability(
    from_date: str, to_date: str, groomer_id: str | None = None, user: CurrentUser = Depends(get_current_user)
):
    return await db.fetch(
        """
        SELECT * FROM salon.calendar_slots
        WHERE status = 'available'
          AND ($1::uuid IS NULL OR groomer_id = $1)
          AND slot_start >= $2 AND slot_start <= $3
        ORDER BY slot_start
        """,
        groomer_id,
        datetime.fromisoformat(from_date),
        datetime.fromisoformat(to_date),
    )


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
