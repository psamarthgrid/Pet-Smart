from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description=(
        "Get generic, low-stakes attributes for a pet — likes, dislikes, personality notes, nicknames. "
        "Optionally filter by category."
    ),
    meta={"risk_class": "read_only", "capability": "attributes"},
)
@logged_tool("get_pet_attributes", "Get pet attributes")
async def get_pet_attributes(pet_id: str, category: str | None = None) -> list:
    return await api.get(f"/pets/{pet_id}/attributes", {"category": category})


@mcp.tool(
    description=(
        "Record a generic attribute for a pet (category is a free-text label like 'like', 'dislike', 'note', "
        "'nickname', or any new category — nothing needs to be pre-registered)."
    ),
    meta={"risk_class": "write_low_risk", "capability": "attributes"},
)
@logged_tool("set_pet_attribute", "Set pet attribute")
async def set_pet_attribute(pet_id: str, category: str, value: str, key: str | None = None) -> dict:
    return await api.post(f"/pets/{pet_id}/attributes", {"category": category, "key": key, "value": value})
