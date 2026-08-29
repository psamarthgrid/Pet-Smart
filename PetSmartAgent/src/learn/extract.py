"""The one model call the learning layer makes, plus the validation that
stands between its output and any write.

Everything here is deliberately suspicious of the model's reply: a pet_id it
invented, a scope/domain pair the DB constraint forbids, a slot name that
doesn't exist. Each of those is dropped locally with a reason rather than
allowed to surface as a 400 from the API or an asyncpg error mid-run.
"""

from loop.llm_json import parse_json_response
from prompt_loader import render, system_boundary
from models.base import Message

# The complete slot list, mirrored from the three MCP preference tools
# (MCP/app/tools/preferences.py and food_orders' update_dietary_preference).
# Mirrored rather than introspected because it is also the *definition* of
# "is there a slot for this?" — the question the whole preference-vs-skill
# split turns on. A slot added to a tool must be added here too, and the
# test in tests_learn.py fails loudly if the two drift.
PREFERENCE_SLOTS = {
    "grooming": ("preferred_groomer", "style_notes", "frequency"),
    "boarding": ("preferred_suite", "notify_style", "notes"),
    "diet": ("formula", "flavor", "brand"),
}

# skills.skills' own skills_domain_fits_scope CHECK constraint, restated so an
# invalid pair is discarded here instead of coming back as a 400.
SKILL_DOMAINS_BY_SCOPE = {
    "pet": ("food", "boarding", "grooming", "behavior"),
    "household": ("food", "communication"),
}

VERDICTS = ("new", "duplicate", "conflict")

_MAX_RULE_CHARS = 300
_MAX_MEMORY_CHARS = 500


def _clean_text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:limit] if text else None


def validate_skills(raw, *, valid_pet_ids: set[str]) -> tuple[list[dict], list[str]]:
    """Returns (kept, dropped_reasons). A dropped entry is never silently
    lost — the reason goes to stderr via the caller, because "the model
    proposed a skill and it vanished" is exactly the failure this layer was
    built to stop happening quietly."""
    kept, dropped = [], []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            dropped.append(f"skill entry was {type(item).__name__}, not an object")
            continue

        scope = item.get("scope")
        domain = item.get("domain")
        rule_text = _clean_text(item.get("rule_text"), _MAX_RULE_CHARS)
        pet_id = item.get("pet_id") or None
        verdict = item.get("verdict") if item.get("verdict") in VERDICTS else "new"

        if not rule_text:
            dropped.append("skill had no usable rule_text")
            continue
        if domain not in SKILL_DOMAINS_BY_SCOPE.get(scope, ()):
            dropped.append(f"skill scope/domain pair {scope!r}/{domain!r} is not allowed by the schema")
            continue
        # scope and pet_id have to agree, per skills_scope_pet.
        if scope == "pet":
            if pet_id not in valid_pet_ids:
                dropped.append(f"skill named pet_id {pet_id!r}, which is not one of this household's pets")
                continue
        else:
            pet_id = None

        kept.append(
            {
                "scope": scope,
                "pet_id": pet_id,
                "domain": domain,
                "rule_text": rule_text,
                "verdict": verdict,
                "conflicts_with": _clean_text(item.get("conflicts_with"), _MAX_RULE_CHARS),
            }
        )
    return kept, dropped


def validate_preferences(raw, *, valid_pet_ids: set[str]) -> tuple[list[dict], list[str]]:
    """Same contract as validate_skills. Unknown slot names are stripped from
    `fields` individually rather than failing the whole entry — a reply with
    one good slot and one hallucinated one is still worth the good slot."""
    kept, dropped = [], []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            dropped.append(f"preference entry was {type(item).__name__}, not an object")
            continue

        domain = item.get("domain")
        pet_id = item.get("pet_id") or None
        allowed = PREFERENCE_SLOTS.get(domain)

        if allowed is None:
            dropped.append(f"preference domain {domain!r} has no slots")
            continue
        if pet_id not in valid_pet_ids:
            dropped.append(f"preference named pet_id {pet_id!r}, which is not one of this household's pets")
            continue

        raw_fields = item.get("fields") if isinstance(item.get("fields"), dict) else {}
        fields = {}
        for name, value in raw_fields.items():
            if name not in allowed:
                dropped.append(f"{domain} has no slot named {name!r}")
                continue
            text = _clean_text(value, _MAX_RULE_CHARS)
            if text:
                fields[name] = text

        if not fields:
            dropped.append(f"preference for {domain} had no usable slot values")
            continue
        kept.append({"pet_id": pet_id, "domain": domain, "fields": fields})
    return kept, dropped


def validate_memories(raw, *, valid_pet_ids: set[str]) -> tuple[list[dict], list[str]]:
    kept, dropped = [], []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            dropped.append(f"memory entry was {type(item).__name__}, not an object")
            continue
        text = _clean_text(item.get("text"), _MAX_MEMORY_CHARS)
        if not text:
            dropped.append("memory had no usable text")
            continue
        pet_id = item.get("pet_id") or None
        # A household-level observation is legitimate, but a *wrong* pet_id
        # is not — drop the id rather than the observation.
        if pet_id is not None and pet_id not in valid_pet_ids:
            dropped.append(f"memory named pet_id {pet_id!r}; recording it household-level instead")
            pet_id = None
        kept.append({"pet_id": pet_id, "text": text})
    return kept, dropped


def _pets_digest(context: dict) -> list[dict]:
    """Just enough per pet for the model to pick the right pet_id and to see
    which slots are already set — not the full context dump, which for this
    stage is mostly noise (vaccine records, booking history)."""
    digest = []
    for pet in context.get("pets") or []:
        profile = pet.get("profile") or {}
        digest.append(
            {
                "pet_id": profile.get("pet_id"),
                "name": profile.get("name"),
                "grooming": pet.get("get_pet_grooming_preferences") or {},
                "boarding": pet.get("get_pet_boarding_preferences") or {},
            }
        )
    return digest


async def extract(*, new_messages: list[str], prior_messages: list[str], context: dict, existing_skills: str, router):
    """One call on the `extract_learnings` task. Returns the validated
    (skills, preferences, memories, dropped) tuple — never raw model output."""
    prompt = render(
        "learn",
        new_messages=new_messages,
        prior_messages=prior_messages or "(none — this is the first turn)",
        pets=_pets_digest(context),
        existing_skills=existing_skills,
    )
    reply = await router.for_task("extract_learnings").complete(
        [Message("system", system_boundary()), Message("user", prompt)], json_mode=True
    )
    parsed = parse_json_response(reply)

    valid_pet_ids = {p["pet_id"] for p in _pets_digest(context) if p.get("pet_id")}
    skills, dropped_s = validate_skills(parsed.get("skills"), valid_pet_ids=valid_pet_ids)
    prefs, dropped_p = validate_preferences(parsed.get("preferences"), valid_pet_ids=valid_pet_ids)
    memories, dropped_m = validate_memories(parsed.get("memories"), valid_pet_ids=valid_pet_ids)
    return skills, prefs, memories, dropped_s + dropped_p + dropped_m
