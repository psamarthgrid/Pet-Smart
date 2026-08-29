from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description=(
        "List this household's taught skills — standing preferences like 'Bella = grain-free' or "
        "'text, don't call'. These are ADVISORY: honor every one unless truly impossible, but they are "
        "not enforced by code. Spending limits, allergen rules, vaccination requirements, and other "
        "safety/financial rules are POLICY, not skills — you cannot see or change them here, and if the "
        "user asks you to change one, tell them to use Settings → Policy instead."
    ),
    meta={"risk_class": "read_only", "capability": "skills"},
)
@logged_tool("list_skills", "List skills")
async def list_skills(household_id: str, pet_id: str | None = None, domain: str | None = None, status: str = "active") -> list:
    return await api.get("/skills", {"pet_id": pet_id, "domain": domain, "status": status})


@mcp.tool(
    description=(
        "Teach a new preference for this household or one of its pets — e.g. 'Max is always groomed by "
        "Priya', 'quiet room for grooming', or 'text, don't call'. Called by the learning layer "
        "(src/learn/skills.py) after a turn finishes, not by the planner, which is not shown this "
        "tool at all — see loop/plan.py's _LEARNING_OWNED_TOOLS. "
        "For preferences only. Never use this for spending limits, allergen rules, or "
        "booking requirements — those are policy, which you cannot create or change; tell the user to use "
        "Settings → Policy if they ask. scope='pet' requires pet_id; scope='household' must not include one. "
        "A taught skill you create here is NOT protected from your own later refinements unless the "
        "household locks it — that's expected."
    ),
    meta={"risk_class": "write_low_risk", "capability": "skills"},
)
@logged_tool("teach_skill", "Teach skill")
async def teach_skill(household_id: str, scope: str, domain: str, rule_text: str, pet_id: str | None = None) -> dict:
    return await api.post("/skills", {"scope": scope, "domain": domain, "rule_text": rule_text, "pet_id": pet_id})


@mcp.tool(
    description=(
        "Refine the wording of a skill you or the household previously taught. If the household marked it "
        "immutable (their own wording, protected), or hasn't turned on auto-adapt, your edit is recorded as "
        "a proposal rather than applied — you'll get edit_action back in the result telling you which "
        "happened. There is no tool to revoke a skill: only the household can do that, in the Skills UI."
    ),
    meta={"risk_class": "write_low_risk", "capability": "skills"},
)
@logged_tool("update_skill", "Update skill")
async def update_skill(skill_id: str, household_id: str, rule_text: str) -> dict:
    return await api.patch(f"/skills/{skill_id}", {"rule_text": rule_text})
