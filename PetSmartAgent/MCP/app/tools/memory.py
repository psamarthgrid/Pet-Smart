from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description=(
        "Semantic recall over free-text memory (chat observations, vet narrative notes, conversation summaries) "
        "— for questions like 'anything related to Bella scratching?' that won't match an exact field. "
        "Always scoped to household_id."
    ),
    meta={"risk_class": "read_only", "capability": "memory"},
)
@logged_tool("search_pet_memory", "Search pet memory")
async def search_pet_memory(household_id: str, query: str, pet_id: str | None = None, top_k: int | None = None) -> list:
    return await api.get(
        "/memory/search", {"household_id": household_id, "query": query, "pet_id": pet_id, "top_k": top_k}
    )


@mcp.tool(
    description="Record a new free-text observation into semantic memory so a later question can recall it by meaning.",
    meta={"risk_class": "write_low_risk", "capability": "memory"},
)
@logged_tool("add_pet_memory", "Add pet memory")
async def add_pet_memory(
    household_id: str, source_type: str, text: str, pet_id: str | None = None, metadata: dict | None = None
) -> dict:
    return await api.post(
        "/memory",
        {"household_id": household_id, "pet_id": pet_id, "source_type": source_type, "text": text, "metadata": metadata},
    )
