import asyncio
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db, gateway
from app.auth import CurrentUser, get_current_user, require_household_match, require_pet_match
from app.embeddings import embed_text, to_pg_vector
from app.errors import ApiError

router = APIRouter()


@router.get("/petshotel/packages")
async def list_packages(user: CurrentUser = Depends(get_current_user)):
    return await db.fetch("SELECT * FROM petshotel.packages WHERE is_active = true ORDER BY daily_rate")


@router.get("/petshotel/packages/search")
async def search_packages(q: str, limit: int | None = None, user: CurrentUser = Depends(get_current_user)):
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
async def get_availability(
    from_date: str, to_date: str, suite_id: str | None = None, user: CurrentUser = Depends(get_current_user)
):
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


async def _package_daily_rate(package_id: str) -> float:
    pkg = await db.fetchrow("SELECT daily_rate FROM petshotel.packages WHERE package_id = $1", package_id)
    if not pkg:
        raise ApiError(404, "Package not found")
    return float(pkg["daily_rate"])


# The write_financial executor — see salon.py's _execute_book_appointment for
# why this is a standalone function registered with the gateway rather than
# inline in the route: it's what actually runs, either immediately (under
# threshold) or later once a human approves a held one.
async def _execute_hold_reservation(tool_input: dict) -> dict:
    body = HoldReservation(**tool_input)
    daily_rate = await _package_daily_rate(body.package_id)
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

        total_price = daily_rate * len(nights)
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


gateway.register_executor("hold_boarding_slot", _execute_hold_reservation)


@router.post("/petshotel/reservations", status_code=201)
async def hold_reservation(body: HoldReservation, user: CurrentUser = Depends(get_current_user)):
    require_household_match(user, body.household_id)
    await require_pet_match(user, body.pet_id)

    # Hard refusal, before anything else — Pet Family Docs/outer-loop/
    # gateway/01's "identity always, policy conditionally" ordering doesn't
    # cover this case explicitly, but the same principle applies: check the
    # thing that can't have a legitimate exception before spending any
    # effort on pricing/availability. No-op if this household has no
    # require_vaccination policy_rule for this pet.
    await gateway.check_vaccination_requirement(household_id=body.household_id, pet_id=body.pet_id, tool_name="hold_boarding_slot")

    daily_rate = await _package_daily_rate(body.package_id)
    nights_count = (date.fromisoformat(body.check_out_date) - date.fromisoformat(body.check_in_date)).days
    amount = daily_rate * nights_count

    # Must happen BEFORE the mutation — see salon.py's book_appointment for
    # the same note. If this raises PendingApproval, _execute_hold_reservation
    # never runs, so no slots get locked and no reservation row is created.
    await gateway.gate_action(
        household_id=body.household_id, tool_name="hold_boarding_slot", tool_input=body.model_dump(), amount=amount
    )
    return await _execute_hold_reservation(body.model_dump())


@router.post("/petshotel/reservations/{reservation_id}/cancel")
async def cancel_reservation(reservation_id: str, user: CurrentUser = Depends(get_current_user)):
    existing = await db.fetchrow("SELECT household_id FROM petshotel.reservations WHERE reservation_id = $1", reservation_id)
    if not existing:
        raise ApiError(404, "Reservation not found")
    if str(existing["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this reservation")

    # Held for a human every time — cancelling frees the suite/date inventory
    # below, so it is not undone by re-running it. Must be BEFORE the
    # mutation, same ordering rule as hold_reservation: if this raises
    # PendingApproval, _execute_cancel_reservation never runs and nothing is
    # released. See gateway._DESTRUCTIVE_TOOLS.
    await gateway.gate_action(
        household_id=str(existing["household_id"]),
        tool_name="cancel_boarding_hold",
        tool_input={"reservation_id": reservation_id},
    )
    return await _execute_cancel_reservation({"reservation_id": reservation_id})


async def _execute_cancel_reservation(tool_input: dict) -> dict:
    """The real mutation, standalone so the gateway can run it later once a
    human approves a held cancellation — same pattern as
    _execute_hold_reservation above."""
    reservation_id = tool_input["reservation_id"]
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


gateway.register_executor("cancel_boarding_hold", _execute_cancel_reservation)
