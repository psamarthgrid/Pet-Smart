import asyncio
from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel

from app import db
from app.embeddings import embed_text, to_pg_vector
from app.errors import ApiError

router = APIRouter()


@router.get("/petshotel/packages")
async def list_packages():
    return await db.fetch("SELECT * FROM petshotel.packages WHERE is_active = true ORDER BY daily_rate")


@router.get("/petshotel/packages/search")
async def search_packages(q: str, limit: int | None = None):
    vec = to_pg_vector(await embed_text(q))
    return await db.fetch(
        """
        SELECT pk.*, 1 - (pe.embedding <=> $1::vector) AS similarity
        FROM petshotel.package_embeddings pe
        JOIN petshotel.packages pk ON pk.package_id = pe.package_id
        WHERE pk.is_active = true
        ORDER BY pe.embedding <=> $1::vector
        LIMIT $2
        """,
        vec,
        limit or 10,
    )


# A date not yet present in petshotel.slots is treated as available (not yet
# inventoried = free) — consistent with how /petshotel/reservations creates
# rows on demand when a booking is made.
#
# asyncpg's `date` codec requires a real datetime.date — unlike its `uuid`
# codec, it will NOT parse an ISO string even with an explicit ::date cast in
# the SQL text, so callers must parse before binding.
async def nights_availability(suite_id: str, from_date: date, to_date: date) -> dict:
    rows = await db.fetch(
        "SELECT slot_date, status FROM petshotel.slots WHERE suite_id = $1 AND slot_date >= $2 AND slot_date < $3",
        suite_id,
        from_date,
        to_date,
    )
    available = all(r["status"] == "available" for r in rows)
    return {"suite_id": suite_id, "from": from_date, "to": to_date, "available": available, "nights": rows}


@router.get("/petshotel/availability")
async def get_availability(from_date: str, to_date: str, suite_id: str | None = None):
    parsed_from, parsed_to = date.fromisoformat(from_date), date.fromisoformat(to_date)
    if suite_id:
        return await nights_availability(suite_id, parsed_from, parsed_to)

    suites = await db.fetch("SELECT suite_id FROM petshotel.suites")
    return await asyncio.gather(*(nights_availability(s["suite_id"], parsed_from, parsed_to) for s in suites))


class HoldReservation(BaseModel):
    household_id: str
    pet_id: str
    suite_id: str
    package_id: str
    check_in_date: str
    check_out_date: str
    notes: str | None = None


@router.post("/petshotel/reservations", status_code=201)
async def hold_reservation(body: HoldReservation):
    pkg = await db.fetchrow("SELECT * FROM petshotel.packages WHERE package_id = $1", body.package_id)
    if not pkg:
        raise ApiError(404, "Package not found")

    check_in = date.fromisoformat(body.check_in_date)
    check_out = date.fromisoformat(body.check_out_date)

    async with db.transaction() as conn:
        # Ensure inventory rows exist for every night of the stay, then lock them.
        await conn.execute(
            """
            INSERT INTO petshotel.slots (suite_id, slot_date, status)
            SELECT $1, d::date, 'available'
            FROM generate_series($2::date, $3::date - interval '1 day', interval '1 day') AS d
            ON CONFLICT (suite_id, slot_date) DO NOTHING
            """,
            body.suite_id,
            check_in,
            check_out,
        )

        nights = await conn.fetch(
            "SELECT * FROM petshotel.slots WHERE suite_id = $1 AND slot_date >= $2 AND slot_date < $3 FOR UPDATE",
            body.suite_id,
            check_in,
            check_out,
        )
        if any(n["status"] != "available" for n in nights):
            raise ApiError(409, "Suite is not available for the full requested date range")

        await conn.execute(
            """
            UPDATE petshotel.slots SET status = 'booked', pet_id = $1
            WHERE suite_id = $2 AND slot_date >= $3 AND slot_date < $4
            """,
            body.pet_id,
            body.suite_id,
            check_in,
            check_out,
        )

        total_price = float(pkg["daily_rate"]) * len(nights)
        row = await conn.fetchrow(
            """
            INSERT INTO petshotel.reservations
              (household_id, pet_id, suite_id, package_id, check_in_date, check_out_date, status, total_price, notes)
            VALUES ($1, $2, $3, $4, $5, $6, 'reserved', $7, $8)
            RETURNING *
            """,
            body.household_id,
            body.pet_id,
            body.suite_id,
            body.package_id,
            check_in,
            check_out,
            total_price,
            body.notes,
        )
        return dict(row)


@router.post("/petshotel/reservations/{reservation_id}/cancel")
async def cancel_reservation(reservation_id: str):
    async with db.transaction() as conn:
        r = await conn.fetchrow(
            """
            UPDATE petshotel.reservations SET status = 'cancelled', updated_at = now()
            WHERE reservation_id = $1 AND status = 'reserved'
            RETURNING *
            """,
            reservation_id,
        )
        if not r:
            raise ApiError(404, "Reserved reservation not found")
        await conn.execute(
            """
            UPDATE petshotel.slots SET status = 'available', pet_id = NULL
            WHERE suite_id = $1 AND slot_date >= $2 AND slot_date < $3
            """,
            r["suite_id"],
            r["check_in_date"],
            r["check_out_date"],
        )
        return dict(r)
