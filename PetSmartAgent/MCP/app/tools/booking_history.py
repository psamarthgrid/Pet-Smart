from typing import Literal

from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description=(
        "Get a pet's generic booking history summary (grooming/boarding), e.g. to check whether a pet has "
        "'no boarding history'. Optionally filter by booking_type."
    ),
    meta={"risk_class": "read_only", "capability": "booking_history"},
)
@logged_tool("get_pet_booking_history", "Get pet booking history")
async def get_pet_booking_history(pet_id: str, booking_type: Literal["grooming", "boarding"] | None = None) -> list:
    return await api.get(f"/pets/{pet_id}/booking-history", {"booking_type": booking_type})


@mcp.tool(
    description="Get a pet's grooming appointments with full detail (service, groomer, slot time, rating). Optionally filter by status.",
    meta={"risk_class": "read_only", "capability": "booking_history"},
)
@logged_tool("get_pet_grooming_appointments", "Get pet grooming appointments")
async def get_pet_grooming_appointments(
    pet_id: str, status: Literal["scheduled", "completed", "cancelled", "no_show"] | None = None
) -> list:
    return await api.get(f"/pets/{pet_id}/grooming-appointments", {"status": status})


@mcp.tool(
    description="Get a pet's boarding reservations with full detail (suite, package tier, dates). Optionally filter by status.",
    meta={"risk_class": "read_only", "capability": "booking_history"},
)
@logged_tool("get_pet_boarding_reservations", "Get pet boarding reservations")
async def get_pet_boarding_reservations(
    pet_id: str, status: Literal["reserved", "checked_in", "checked_out", "cancelled", "no_show"] | None = None
) -> list:
    return await api.get(f"/pets/{pet_id}/boarding-reservations", {"status": status})
