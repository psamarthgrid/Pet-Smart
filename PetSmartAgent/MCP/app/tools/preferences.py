from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description="Get a pet's boarding preferences (preferred suite, notification style, anxiety/behavior notes).",
    meta={"risk_class": "read_only", "capability": "preferences"},
)
@logged_tool("get_pet_boarding_preferences", "Get boarding preferences")
async def get_pet_boarding_preferences(pet_id: str) -> dict:
    return await api.get(f"/pets/{pet_id}/boarding-preferences")


@mcp.tool(
    description=(
        "Update a pet's boarding preferences. Only provided fields are changed. This records the "
        "current default for this one pet's boarding and nothing more — it does not create a "
        "standing rule. Capturing a rule the household states is the learning layer's job "
        "(src/learn), not the caller's; use this only when setting the default is itself what was "
        "asked for."
    ),
    meta={"risk_class": "write_low_risk", "capability": "preferences"},
)
@logged_tool("update_boarding_preferences", "Update boarding preferences")
async def update_boarding_preferences(
    pet_id: str, preferred_suite: str | None = None, notify_style: str | None = None, notes: str | None = None
) -> dict:
    return await api.patch(
        f"/pets/{pet_id}/boarding-preferences",
        {"preferred_suite": preferred_suite, "notify_style": notify_style, "notes": notes},
    )


@mcp.tool(
    description="Get a pet's grooming preferences (preferred groomer, style notes, frequency).",
    meta={"risk_class": "read_only", "capability": "preferences"},
)
@logged_tool("get_pet_grooming_preferences", "Get grooming preferences")
async def get_pet_grooming_preferences(pet_id: str) -> dict:
    return await api.get(f"/pets/{pet_id}/grooming-preferences")


@mcp.tool(
    description=(
        "Update a pet's grooming preferences. Only provided fields are changed. This records the "
        "current default for this one pet's grooming and nothing more — it does not create a "
        "standing rule. Capturing a rule the household states is the learning layer's job "
        "(src/learn), not the caller's; use this only when setting the default is itself what was "
        "asked for."
    ),
    meta={"risk_class": "write_low_risk", "capability": "preferences"},
)
@logged_tool("update_grooming_preferences", "Update grooming preferences")
async def update_grooming_preferences(
    pet_id: str, preferred_groomer: str | None = None, style_notes: str | None = None, frequency: str | None = None
) -> dict:
    return await api.patch(
        f"/pets/{pet_id}/grooming-preferences",
        {"preferred_groomer": preferred_groomer, "style_notes": style_notes, "frequency": frequency},
    )
