import asyncio
import sys
from collections import defaultdict

from loop import context_cache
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
    # A snapshot this household took moments ago, if one is still valid. Worth
    # having only because the agent is now a long-running process: under the
    # old container-per-message model every run started with an empty world.
    # The cache invalidates itself on any write that touches what this
    # function reads, so a run that books something never plans against a
    # snapshot taken before it. See loop/context_cache.py.
    cached = context_cache.get(household_id)
    if cached is not None:
        print(f"[context-cache] reusing snapshot for {household_id}", file=sys.stderr)
        return cached

    # The pet list has to land first — every call below is keyed on a pet_id
    # it returns. list_skills doesn't depend on it, so the two go together.
    pets, all_skills = await asyncio.gather(
        mcp.call_tool("get_household_pets", {"household_id": household_id}),
        # Tier 1 (doc 03): "loaded once per session, alongside the pet's other
        # facts... during the Context step." One call for the whole household,
        # not one per pet — list_skills already returns both household- and
        # pet-scope rows. These are advisory-only (see the Policy vs Skill
        # split) — nothing here is enforced by code, so this is genuinely
        # best-effort, the same way the docs describe it.
        mcp.call_tool("list_skills", {"household_id": household_id, "status": "active"}),
    )

    skills_by_pet = defaultdict(list)
    household_skills = []
    for s in all_skills:
        (skills_by_pet[s["pet_id"]] if s.get("scope") == "pet" else household_skills).append(s)

    # One wave instead of 5N sequential round trips. Every one of these is an
    # independent read keyed on a different (pet_id, tool) pair, so there is
    # no ordering between them — and this whole function sits on the critical
    # path ahead of the first LLM call, so the serialization was pure dead
    # time (12 round trips for a 2-pet household, 17 for 3).
    #
    # Safe to fire concurrently over one MCP session, verified against the SDK
    # rather than assumed: BaseSession.send_request assigns each request a
    # monotonic id with no await between read and increment, registers its own
    # response stream, and a single reader task demuxes replies back by id;
    # the stdio transport's writer is a single consumer draining one whole
    # JSON line at a time, so concurrent sends can't interleave on the pipe.
    # Server-side, FastMCP dispatches each incoming request with start_soon,
    # so these genuinely run in parallel rather than merely not colliding.
    async def _pet_bundle(pet: dict) -> dict:
        pet_id = pet["pet_id"]
        results = await asyncio.gather(
            *(mcp.call_tool(tool_name, {"pet_id": pet_id}) for tool_name in PET_CONTEXT_TOOLS)
        )
        return {
            "profile": pet,
            **dict(zip(PET_CONTEXT_TOOLS, results)),
            "skills": skills_by_pet.get(pet_id, []),
        }

    # gather preserves input order, so pets stay in the household's own order
    # rather than whichever bundle happened to finish first.
    pet_contexts = list(await asyncio.gather(*(_pet_bundle(pet) for pet in pets)))

    context = {"household_id": household_id, "pets": pet_contexts, "skills": household_skills}
    context_cache.put(household_id, context)
    return context
