from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description="Get a household's current Treats loyalty points balance.",
    meta={"risk_class": "read_only", "capability": "loyalty"},
)
@logged_tool("get_treats_points_balance", "Get Treats points balance")
async def get_treats_points_balance(household_id: str) -> dict:
    return await api.get(f"/loyalty/{household_id}/balance")


@mcp.tool(
    description="Redeem Treats points for a reward. Fails if the household's balance is lower than the requested points.",
    meta={"risk_class": "write_financial", "capability": "loyalty"},
)
@logged_tool("redeem_treats_points", "Redeem Treats points")
async def redeem_treats_points(
    household_id: str, points: int, reward_description: str, reference: dict | None = None
) -> dict:
    return await api.post(
        f"/loyalty/{household_id}/redeem",
        {"points": points, "reward_description": reward_description, "reference": reference},
    )
