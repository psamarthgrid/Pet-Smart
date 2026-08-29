from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description="List available grooming services, optionally filtered by species compatibility.",
    meta={"risk_class": "read_only", "capability": "grooming"},
)
@logged_tool("get_grooming_services", "List grooming services")
async def get_grooming_services(species: str | None = None) -> list:
    return await api.get("/salon/services", {"species": species})


@mcp.tool(
    description="Semantic search over grooming service descriptions (e.g. 'something for a shedding double coat').",
    meta={"risk_class": "read_only", "capability": "grooming"},
)
@logged_tool("search_grooming_services", "Search grooming services")
async def search_grooming_services(q: str, limit: int | None = None) -> list:
    return await api.get("/salon/services/search", {"q": q, "limit": limit})


@mcp.tool(
    description=(
        "List available grooming calendar slots in a time range (ISO datetimes), optionally for one groomer. "
        "Returns {slots, message}: each entry in `slots` carries the slot_id needed to book, and `message` "
        "says in words how many were found — or, when none were, names the nearest opening afterwards so you "
        "can offer that instead. An empty `slots` means there is genuinely nothing to choose from in that "
        "window: report it and suggest the alternative rather than asking which slot the household wants."
    ),
    meta={"risk_class": "read_only", "capability": "grooming"},
)
@logged_tool("get_grooming_availability", "Get grooming availability")
async def get_grooming_availability(from_date: str, to_date: str, groomer_id: str | None = None) -> dict:
    return await api.get("/salon/availability", {"from_date": from_date, "to_date": to_date, "groomer_id": groomer_id})


@mcp.tool(
    description="Book a grooming appointment for a pet into an available calendar slot.",
    meta={"risk_class": "write_financial", "capability": "grooming"},
)
@logged_tool("book_grooming_appointment", "Book grooming appointment")
async def book_grooming_appointment(household_id: str, pet_id: str, slot_id: str, service_id: str) -> dict:
    return await api.post(
        "/salon/appointments",
        {"household_id": household_id, "pet_id": pet_id, "slot_id": slot_id, "service_id": service_id},
    )


@mcp.tool(
    description="Move a scheduled grooming appointment to a different available slot.",
    meta={"risk_class": "write_operational", "capability": "grooming"},
)
@logged_tool("reschedule_grooming_appointment", "Reschedule grooming appointment")
async def reschedule_grooming_appointment(appointment_id: str, new_slot_id: str) -> dict:
    return await api.patch(f"/salon/appointments/{appointment_id}/reschedule", {"new_slot_id": new_slot_id})


@mcp.tool(
    description="Cancel a scheduled grooming appointment and free its calendar slot.",
    meta={"risk_class": "write_operational", "capability": "grooming"},
)
@logged_tool("cancel_grooming_appointment", "Cancel grooming appointment")
async def cancel_grooming_appointment(appointment_id: str) -> dict:
    return await api.post(f"/salon/appointments/{appointment_id}/cancel")
