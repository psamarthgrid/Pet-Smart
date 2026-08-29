from typing import Literal

from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description="Get a pet's Autoship subscriptions (SKU, next ship date, status).",
    meta={"risk_class": "read_only", "capability": "subscriptions"},
)
@logged_tool("get_pet_active_subscriptions", "Get active subscriptions")
async def get_pet_active_subscriptions(pet_id: str) -> list:
    return await api.get(f"/pets/{pet_id}/subscriptions")


@mcp.tool(
    description="Move a pet's active Autoship subscription's next ship date up to tomorrow.",
    meta={"risk_class": "write_operational", "capability": "subscriptions"},
)
@logged_tool("expedite_autoship_order", "Expedite autoship order")
async def expedite_autoship_order(pet_id: str, subscription_id: str) -> dict:
    return await api.post(f"/pets/{pet_id}/subscriptions/{subscription_id}/expedite")


@mcp.tool(description="Pause a pet's Autoship subscription.", meta={"risk_class": "write_operational", "capability": "subscriptions"})
@logged_tool("pause_autoship_subscription", "Pause autoship subscription")
async def pause_autoship_subscription(pet_id: str, subscription_id: str) -> dict:
    return await api.post(f"/pets/{pet_id}/subscriptions/{subscription_id}/pause")


@mcp.tool(
    description=(
        "Update a pet's dietary preference (formula, flavor, or brand) — the value that drives what an "
        "Autoship reorder actually contains."
    ),
    meta={"risk_class": "write_low_risk", "capability": "subscriptions"},
)
@logged_tool("update_dietary_preference", "Update dietary preference")
async def update_dietary_preference(pet_id: str, pref_type: Literal["formula", "flavor", "brand"], pref_value: str) -> dict:
    return await api.patch(f"/pets/{pet_id}/dietary-preference", {"pref_type": pref_type, "pref_value": pref_value})
