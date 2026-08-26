from dotenv import load_dotenv

load_dotenv()

from app.server import mcp  # noqa: E402
from app.tools import (  # noqa: E402,F401 — imported for @mcp.tool registration side effects
    attributes,
    booking_history,
    food_orders,
    household,
    loyalty,
    memory,
    pet_profile,
    petshotel,
    preferences,
    salon,
    skills,
    subscriptions,
)

if __name__ == "__main__":
    mcp.run(transport="stdio")
