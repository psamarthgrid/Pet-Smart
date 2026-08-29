"""Validation tests for the learning layer. No services needed — everything
here exercises the code that stands between model output and a write.

Run from src/:  ./.venv/bin/python -m learn.tests_learn
"""

import asyncio
import inspect

from learn.extract import (
    PREFERENCE_SLOTS,
    SKILL_DOMAINS_BY_SCOPE,
    validate_memories,
    validate_preferences,
    validate_skills,
)
from learn.layer import _pet_names, _user_messages
from learn.skills import apply_skills, existing_rule_texts, normalize_rule
from loop.plan import _LEARNING_OWNED_TOOLS, _condensed_tools

BELLA = "22222222-2222-2222-2222-222222222222"
MAX = "33333333-3333-3333-3333-333333333333"
PET_IDS = {BELLA, MAX}

CONTEXT = {
    "household_id": "11111111-1111-1111-1111-111111111111",
    "skills": [{"domain": "food", "rule_text": "Bella doesnt eat grains"}],
    "pets": [
        {"profile": {"pet_id": BELLA, "name": "Bella"}, "skills": []},
        {"profile": {"pet_id": MAX, "name": "Max"}, "skills": [{"domain": "grooming", "rule_text": "Max hates dryers"}]},
    ],
}

checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))


# --- the schema constraints this layer restates -----------------------------

check(
    "slot list matches the MCP preference tools",
    PREFERENCE_SLOTS
    == {
        "grooming": ("preferred_groomer", "style_notes", "frequency"),
        "boarding": ("preferred_suite", "notify_style", "notes"),
        "diet": ("formula", "flavor", "brand"),
    },
)
check(
    "skills_domain_fits_scope is mirrored correctly",
    SKILL_DOMAINS_BY_SCOPE["household"] == ("food", "communication")
    and "grooming" in SKILL_DOMAINS_BY_SCOPE["pet"]
    and "communication" not in SKILL_DOMAINS_BY_SCOPE["pet"],
)

# --- skill validation ------------------------------------------------------

kept, dropped = validate_skills(
    [
        {"scope": "pet", "pet_id": MAX, "domain": "grooming", "rule_text": "Always use Priya", "verdict": "new"},
        {"scope": "household", "pet_id": None, "domain": "communication", "rule_text": "Split costs per pet", "verdict": "new"},
        # household + grooming violates skills_domain_fits_scope
        {"scope": "household", "pet_id": None, "domain": "grooming", "rule_text": "quiet room", "verdict": "new"},
        # a pet_id from another household
        {"scope": "pet", "pet_id": "99999999-9999-9999-9999-999999999999", "domain": "food", "rule_text": "x", "verdict": "new"},
        # a pet's NAME where a pet_id belongs — the asyncpg.DataError case
        {"scope": "pet", "pet_id": "Bella", "domain": "food", "rule_text": "y", "verdict": "new"},
        {"scope": "pet", "pet_id": MAX, "domain": "food", "rule_text": "   ", "verdict": "new"},
    ],
    valid_pet_ids=PET_IDS,
)
check("valid skills kept", len(kept) == 2, [k["rule_text"] for k in kept])
check("invalid scope/domain, bad pet_ids and empty text all dropped", len(dropped) == 4, dropped)
check("household-scope skill has pet_id forced to None", kept[1]["pet_id"] is None)

# An unknown verdict must not silently become a conflict (which would ask the
# household a question) — it defaults to the safe, applying case.
kept_v, _ = validate_skills(
    [{"scope": "pet", "pet_id": MAX, "domain": "food", "rule_text": "z", "verdict": "banana"}], valid_pet_ids=PET_IDS
)
check("unknown verdict defaults to 'new'", kept_v[0]["verdict"] == "new")

# --- preference validation -------------------------------------------------

kept_p, dropped_p = validate_preferences(
    [
        {"pet_id": MAX, "domain": "grooming", "fields": {"preferred_groomer": "Priya", "nonsense_slot": "x"}},
        {"pet_id": BELLA, "domain": "diet", "fields": {"formula": "grain-free"}},
        {"pet_id": MAX, "domain": "telepathy", "fields": {"a": "b"}},
        {"pet_id": "Bella", "domain": "grooming", "fields": {"preferred_groomer": "Priya"}},
        {"pet_id": MAX, "domain": "boarding", "fields": {}},
    ],
    valid_pet_ids=PET_IDS,
)
check("valid preferences kept", len(kept_p) == 2, kept_p)
check("hallucinated slot stripped but entry survives", kept_p[0]["fields"] == {"preferred_groomer": "Priya"})
check("unknown domain, bad pet_id and empty fields dropped", len(dropped_p) == 4, dropped_p)

# --- memory validation -----------------------------------------------------

kept_m, dropped_m = validate_memories(
    [
        {"pet_id": BELLA, "text": "Scratched a lot after her last groom"},
        {"pet_id": None, "text": "House move in October"},
        {"pet_id": "not-a-pet", "text": "Kept, but household-level"},
        {"pet_id": BELLA, "text": ""},
    ],
    valid_pet_ids=PET_IDS,
)
check("memories kept, including the demoted one", len(kept_m) == 3, kept_m)
check("bad pet_id demoted to household-level, observation not lost", kept_m[2]["pet_id"] is None)
check("empty memory text dropped", len(dropped_m) == 2, dropped_m)

# --- dedup against what's already taught -----------------------------------

check(
    "existing rules read from both household and pet scope",
    existing_rule_texts(CONTEXT) == {normalize_rule("Bella doesnt eat grains"), normalize_rule("Max hates dryers")},
)
check(
    "normalize_rule ignores punctuation and case",
    normalize_rule("Bella = grain-free!") == normalize_rule("bella grain free"),
)
check(
    "normalize_rule collapses apostrophe variants",
    normalize_rule("Bella doesn't eat grains") == normalize_rule("Bella doesnt eat grains")
    == normalize_rule("Bella doesn’t eat grains"),
)


class FakeMCP:
    def __init__(self):
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return {"ok": True}


class FakeIdentity:
    def check(self, *, household_id=None, pet_id=None):
        if pet_id is not None and pet_id not in PET_IDS:
            raise PermissionError(f"not this household's pet: {pet_id}")


async def _skill_cases():
    mcp, identity = FakeMCP(), FakeIdentity()
    learned, conflicts = await apply_skills(
        [
            {"scope": "pet", "pet_id": MAX, "domain": "grooming", "rule_text": "Always use Priya", "verdict": "new", "conflicts_with": None},
            # verdict says new, but this is the household's existing rule
            # reworded with an apostrophe — skip anyway
            {"scope": "pet", "pet_id": BELLA, "domain": "food", "rule_text": "Bella doesn't eat grains", "verdict": "new", "conflicts_with": None},
            {"scope": "household", "pet_id": None, "domain": "food", "rule_text": "Buy grain formula", "verdict": "conflict", "conflicts_with": "Bella doesnt eat grains"},
            {"scope": "pet", "pet_id": MAX, "domain": "food", "rule_text": "dup", "verdict": "duplicate", "conflicts_with": None},
        ],
        mcp=mcp,
        identity=identity,
        household_id=CONTEXT["household_id"],
        context=CONTEXT,
    )
    check("only the genuinely new skill was taught", [c[0] for c in mcp.calls] == ["teach_skill"], mcp.calls)
    check("taught skill carried the run's household_id, not the model's", mcp.calls[0][1]["household_id"] == CONTEXT["household_id"])
    check("one learned line", learned == ["Always use Priya"], learned)
    check("conflict returned unwritten, not applied", len(conflicts) == 1 and conflicts[0]["verdict"] == "conflict")

    # A duplicate-slug rejection from the API is a no-op, not an error.
    class DupMCP(FakeMCP):
        async def call_tool(self, name, arguments):
            raise RuntimeError('duplicate key value violates unique constraint "idx_skills_slug_unique"')

    learned2, _ = await apply_skills(
        [{"scope": "pet", "pet_id": MAX, "domain": "grooming", "rule_text": "Some new rule", "verdict": "new", "conflicts_with": None}],
        mcp=DupMCP(),
        identity=identity,
        household_id=CONTEXT["household_id"],
        context=CONTEXT,
    )
    check("duplicate-slug rejection is a silent no-op", learned2 == [], learned2)


asyncio.run(_skill_cases())

# --- turn boundary ---------------------------------------------------------


class FakeRun:
    goal = "Book a grooming appointment"
    context = {"follow_up_messages": ["Max", "Always use Priya"], "pets": CONTEXT["pets"], "skills": CONTEXT["skills"]}


check(
    "goal counts as the first user message",
    _user_messages(FakeRun()) == ["Book a grooming appointment", "Max", "Always use Priya"],
)
check("pet names resolved for the Learned line", _pet_names(CONTEXT) == {BELLA: "Bella", MAX: "Max"})

# --- the planner really cannot see the write tools --------------------------

TOOLS = [
    {"name": "teach_skill", "description": "d", "input_schema": {"properties": {}}},
    {"name": "update_skill", "description": "d", "input_schema": {"properties": {}}},
    {"name": "list_skills", "description": "d", "input_schema": {"properties": {}}},
    {"name": "book_grooming_appointment", "description": "d", "input_schema": {"properties": {}}},
]
visible = {t["name"] for t in _condensed_tools(TOOLS)}
check("teach_skill and update_skill withheld from the planner", visible == {"list_skills", "book_grooming_appointment"}, visible)
check("_LEARNING_OWNED_TOOLS is exactly the two write tools", set(_LEARNING_OWNED_TOOLS) == {"teach_skill", "update_skill"})
check("standing_rule_notice is gone from plan.py", not hasattr(inspect.getmodule(_condensed_tools), "standing_rule_notice"))

# --- report ----------------------------------------------------------------

failed = [(n, d) for n, ok, d in checks if not ok]
for name, ok, detail in checks:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if not ok and detail else ""))
print(f"\n{len(checks) - len(failed)}/{len(checks)} passed")
raise SystemExit(1 if failed else 0)
