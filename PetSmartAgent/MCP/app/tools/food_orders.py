from typing import Literal

from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description=(
        "Search the food/treat catalog. With a query, ranks by semantic similarity (e.g. 'grain-free food' matches "
        "the right SKU even without an exact keyword match); without one, a plain filtered list."
    ),
    meta={"risk_class": "read_only", "capability": "food_orders"},
)
@logged_tool("search_products", "Search food/treat products")
async def search_products(
    q: str | None = None, category: str | None = None, species: str | None = None, limit: int | None = None
) -> list:
    return await api.get("/food-orders/products", {"q": q, "category": category, "species": species, "limit": limit})


@mcp.tool(
    description="Get order history for a household (optionally filtered to one pet or a status) — one-time and Autoship orders.",
    meta={"risk_class": "read_only", "capability": "food_orders"},
)
@logged_tool("get_pet_food_orders", "Get food orders")
async def get_pet_food_orders(
    household_id: str,
    pet_id: str | None = None,
    status: Literal["placed", "processing", "shipped", "delivered", "cancelled", "returned"] | None = None,
) -> list:
    return await api.get("/food-orders/orders", {"household_id": household_id, "pet_id": pet_id, "status": status})
