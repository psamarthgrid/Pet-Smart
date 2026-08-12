from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app import db
from app.embeddings import embed_text, to_pg_vector
from app.errors import ApiError

router = APIRouter()


@router.get("/salon/services")
async def list_services(species: str | None = None):
    return await db.fetch(
        """
        SELECT * FROM salon.services
        WHERE is_active = true AND ($1::text IS NULL OR $1 = ANY(species_compatibility))
        ORDER BY name
        """,
        species,
    )


@router.get("/salon/services/search")
async def search_services(q: str, limit: int | None = None):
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
async def get_availability(from_date: str, to_date: str, groomer_id: str | None = None):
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


@router.post("/salon/appointments", status_code=201)
async def book_appointment(body: BookAppointment):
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


class Reschedule(BaseModel):
    new_slot_id: str


@router.patch("/salon/appointments/{appointment_id}/reschedule")
async def reschedule_appointment(appointment_id: str, body: Reschedule):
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
async def cancel_appointment(appointment_id: str):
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
