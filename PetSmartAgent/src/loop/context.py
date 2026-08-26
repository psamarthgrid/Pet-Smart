from collections import defaultdict

from mcp_client.client import MCPClient

# The representative set of read tools pulled for every pet, every run —
# matches the worked example ("Bella -> grain-free allergy flag, Max -> no
# boarding history on file", both pulled "in one go"). This is a deliberate
# simplification, not exhaustive context: it covers the categories most
# requests actually touch (allergies, boarding/grooming prefs, subscriptions,
# taught preferences). Plan can still have Act call any other read tool
# directly for something this didn't fetch — this just avoids firing all 20+
# read tools for every single request.
PET_CONTEXT_TOOLS = [
    "get_pet_allergies",
    "get_pet_boarding_preferences",
    "get_pet_grooming_preferences",
    "get_pet_active_subscriptions",
    "get_pet_attributes",
]


async def gather_context(mcp: MCPClient, household_id: str) -> dict:
    """Context stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'looks up what it already knows — which pets, what allergies, what
    preferences.' Everything here is a real MCP tool call, so the snapshot
    this returns is itself evidence (see the Fallback/Evidence/Boundary doc)
    — nothing in it is guessed.
    """
    pets = await mcp.call_tool("get_household_pets", {"household_id": household_id})

    # Tier 1 (doc 03): "loaded once per session, alongside the pet's other
    # facts... during the Context step." One call for the whole household,
    # not one per pet — list_skills already returns both household- and
    # pet-scope rows, and gather_context is already 1+5N calls per run.
    # These are advisory-only (see the Policy vs Skill split) — nothing
    # here is enforced by code, so this is genuinely best-effort, the same
    # way the docs describe it.
    all_skills = await mcp.call_tool("list_skills", {"household_id": household_id, "status": "active"})
    skills_by_pet = defaultdict(list)
    household_skills = []
    for s in all_skills:
        (skills_by_pet[s["pet_id"]] if s.get("scope") == "pet" else household_skills).append(s)

    pet_contexts = []
    for pet in pets:
        pet_id = pet["pet_id"]
        bundle = {"profile": pet}
        for tool_name in PET_CONTEXT_TOOLS:
            bundle[tool_name] = await mcp.call_tool(tool_name, {"pet_id": pet_id})
        bundle["skills"] = skills_by_pet.get(pet_id, [])
        pet_contexts.append(bundle)

    return {"household_id": household_id, "pets": pet_contexts, "skills": household_skills}
