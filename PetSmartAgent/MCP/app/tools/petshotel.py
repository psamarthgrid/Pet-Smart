from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description="List PetsHotel boarding packages (bronze, silver, gold, platinum) with daily rate and perks.",
    meta={"risk_class": "read_only", "capability": "boarding"},
)
@logged_tool("get_boarding_packages", "List boarding packages")
async def get_boarding_packages() -> list:
    return await api.get("/petshotel/packages")


@mcp.tool(
    description="Semantic search over boarding package descriptions/perks (e.g. 'a package with a daily photo update').",
    meta={"risk_class": "read_only", "capability": "boarding"},
)
@logged_tool("search_boarding_packages", "Search boarding packages")
async def search_boarding_packages(q: str, limit: int | None = None) -> list:
    return await api.get("/petshotel/packages/search", {"q": q, "limit": limit})


@mcp.tool(
    description=(
        "Check suite availability for a date range (ISO dates). Pass suite_id to check one suite, or omit it "
        "to check every suite."
    ),
    meta={"risk_class": "read_only", "capability": "boarding"},
)
@logged_tool("get_boarding_availability", "Get boarding availability")
async def get_boarding_availability(from_date: str, to_date: str, suite_id: str | None = None):
    return await api.get("/petshotel/availability", {"from_date": from_date, "to_date": to_date, "suite_id": suite_id})


@mcp.tool(
    description=(
        "Reserve a boarding stay for a pet in a suite for a date range and package tier. Creates inventory rows "
        "on demand if the dates are beyond current inventory, then fails if any night in the range is unavailable."
    ),
    meta={"risk_class": "write_financial", "capability": "boarding"},
)
@logged_tool("hold_boarding_slot", "Hold boarding slot")
async def hold_boarding_slot(
    household_id: str,
    pet_id: str,
    suite_id: str,
    package_id: str,
    check_in_date: str,
    check_out_date: str,
    notes: str | None = None,
) -> dict:
    return await api.post(
        "/petshotel/reservations",
        {
            "household_id": household_id,
            "pet_id": pet_id,
            "suite_id": suite_id,
            "package_id": package_id,
            "check_in_date": check_in_date,
            "check_out_date": check_out_date,
            "notes": notes,
        },
    )


@mcp.tool(
    description="Cancel a reserved boarding reservation and free its suite/date inventory.",
    meta={"risk_class": "write_operational", "capability": "boarding"},
)
@logged_tool("cancel_boarding_hold", "Cancel boarding hold")
async def cancel_boarding_hold(reservation_id: str) -> dict:
    return await api.post(f"/petshotel/reservations/{reservation_id}/cancel")
