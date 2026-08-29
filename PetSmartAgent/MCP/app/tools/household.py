from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description=(
        "Resolve a household from an external identifier (Treats loyalty ID or contact email). "
        "Entry point for any session — call this first to get household_id before pulling pet-scoped data."
    ),
    meta={"risk_class": "read_only", "capability": "household"},
)
@logged_tool("resolve_household", "Resolve household by loyalty ID or email")
async def resolve_household(treats_loyalty_id: str | None = None, email: str | None = None) -> dict:
    return await api.get("/households", {"treats_loyalty_id": treats_loyalty_id, "email": email})


@mcp.tool(
    description="List all pets belonging to a household — the deck's 'one lookup' pet resolution.",
    meta={"risk_class": "read_only", "capability": "household"},
)
@logged_tool("get_household_pets", "List pets for household")
async def get_household_pets(household_id: str) -> list:
    return await api.get(f"/households/{household_id}/pets")
