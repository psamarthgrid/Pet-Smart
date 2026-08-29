"""Skill Learner — the applier half.

Unlike a preference, a skill is text that persists alongside every other
skill, so two contradictory rules can both be active at once and the planner
would be handed both. That is why this is the only applier that can interrupt
the household: a `conflict` verdict is never written, it is asked about.
"""

import sys

_DUPLICATE_MARKERS = ("duplicate key", "already exists", "unique constraint", "idx_skills_slug_unique")


def normalize_rule(text: str) -> str:
    """For comparing a candidate against what's already taught. Punctuation
    and case are noise here — "Bella = grain-free" and "bella grain free"
    are the same rule as far as not-teaching-it-twice goes.

    Apostrophes are DELETED rather than turned into a space, unlike every
    other separator: "doesn't" has to normalize to the same thing as
    "doesnt", or a rule the household typed one way and the model rephrased
    the other slips past both this check and the server's slug collision
    (the slug is derived from the first few words of rule_text) and lands as
    a near-duplicate row."""
    lowered = (text or "").lower().replace("'", "").replace("’", "")
    return " ".join("".join(c if c.isalnum() or c.isspace() else " " for c in lowered).split())


def existing_rule_texts(context: dict) -> set[str]:
    """Every active rule this household has, normalized. Mirrors how
    gather_context stores them: household-scope under "skills", pet-scope on
    each pet."""
    texts = {normalize_rule(s.get("rule_text", "")) for s in context.get("skills") or []}
    for pet in context.get("pets") or []:
        texts |= {normalize_rule(s.get("rule_text", "")) for s in pet.get("skills") or []}
    return {t for t in texts if t}


def _is_duplicate_error(err: Exception) -> bool:
    message = str(err).lower()
    return any(marker in message for marker in _DUPLICATE_MARKERS)


async def teach(skill: dict, *, mcp, household_id: str) -> str | None:
    """Writes one skill. Returns the "Learned:" line, or None if it was a
    no-op. A duplicate-slug rejection counts as a no-op rather than an error:
    skills.skills has a unique index on
    (scope, coalesce(pet_id, household_id), skill_slug) and the slug is
    derived from rule_text server-side, so a rule whose wording differs only
    cosmetically from an existing one collides — which is the right outcome,
    just reached at the DB rather than by the text check above."""
    payload = {
        "household_id": household_id,
        "scope": skill["scope"],
        "domain": skill["domain"],
        "rule_text": skill["rule_text"],
        "pet_id": skill["pet_id"],
    }
    try:
        await mcp.call_tool("teach_skill", payload)
    except Exception as err:  # noqa: BLE001 — a failed learning write must not fail the run
        if _is_duplicate_error(err):
            print(f"[learn] skill already taught (slug collision), skipping: {skill['rule_text']!r}", file=sys.stderr)
            return None
        print(f"[learn] teach_skill failed for {skill['rule_text']!r}: {err}", file=sys.stderr)
        return None
    return skill["rule_text"]


async def apply_skills(skills: list[dict], *, mcp, identity, household_id: str, context: dict):
    """Returns (learned_lines, conflicts). Conflicts are returned rather than
    handled here — whether the run is in a position to ask a question right
    now is the layer's call, not this module's."""
    already = existing_rule_texts(context)
    learned, conflicts = [], []

    for skill in skills:
        if skill["scope"] == "pet":
            try:
                identity.check(pet_id=skill["pet_id"])
            except PermissionError as err:
                print(f"[learn] refusing skill write: {err}", file=sys.stderr)
                continue

        if skill["verdict"] == "duplicate" or normalize_rule(skill["rule_text"]) in already:
            continue

        if skill["verdict"] == "conflict":
            conflicts.append(skill)
            continue

        line = await teach(skill, mcp=mcp, household_id=household_id)
        if line:
            learned.append(line)
            already.add(normalize_rule(line))

    return learned, conflicts
