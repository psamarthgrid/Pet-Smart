"""Pure validation for skill writes — no HTTP, no DB, no route imports, so
app/routers/skills.py can import this without any circular-import risk (the
same discipline app/gateway.py's register_executor indirection exists for).

Skills are advisory-only now (see the Policy vs Skill split in
MemorySetup/alembic/versions/ff30597409d4_..._and_auto_adapt_toggle.py's
docstring) — nothing here enforces a safety property. What this module
enforces is auditability: whether an agent's edit to a skill may apply
immediately, or must land as 'proposed' instead. See skills.skills.immutable
and gateway.household_policy.auto_adapt_skills.
"""

from dataclasses import dataclass

DOMAINS_BY_SCOPE = {
    "pet": {"food", "boarding", "grooming", "behavior"},
    "household": {"food", "communication"},
}


class SkillValidationError(Exception):
    """Raised for a malformed skill write — not a safety boundary (skills
    have none to enforce), just input validation ahead of the DB's own
    CHECK constraints, so a bad request gets a clear message instead of a
    raw asyncpg error."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def validate_scope_and_domain(*, scope: str, domain: str, pet_id: str | None) -> None:
    if scope not in DOMAINS_BY_SCOPE:
        raise SkillValidationError(f"Unknown scope '{scope}' — must be 'pet' or 'household'")
    if domain not in DOMAINS_BY_SCOPE[scope]:
        raise SkillValidationError(f"Domain '{domain}' doesn't apply to scope '{scope}' — see skills_domain_fits_scope")
    if scope == "pet" and not pet_id:
        raise SkillValidationError("scope='pet' requires pet_id")
    if scope == "household" and pet_id:
        raise SkillValidationError("scope='household' skills don't carry a pet_id")


@dataclass(frozen=True)
class EditDecision:
    apply: bool  # True: write lands on skills.skills now. False: 'proposed' only.
    reason: str  # for the skill_revisions row and the tool's own return value


def assert_agent_may_edit(*, existing: dict, auto_adapt: bool) -> EditDecision:
    """The 'refine-only, never weaken' rule from the plan's grilling
    session, as a deterministic check — no model judgment anywhere in this
    path:

      - existing['status'] is never something an agent write can change —
        there is no revoke_skill MCP tool at all (see MCP/app/tools/
        skills.py) for this to even guard against; PATCH /skills/{id} on
        the API side simply has no `status` field an agent token can set
        (see routers/skills.py's TeachSkill/UpdateSkill models).
      - existing['immutable'] = True -> the household said "this is my own
        wording, don't touch it" (see skills.skills.immutable's own
        comment) — the edit is recorded as 'proposed', never applied,
        regardless of auto_adapt.
      - immutable itself is never something an agent write can set — only
        PATCH /skills/{id}/immutable, gated by require_human_actor, can
        flip it either direction.
      - auto_adapt False -> every agent write is 'proposed', never applied,
        even to a mutable (agent-authored) skill — the household has to
        opt in before any unattended edit lands.
    """
    if existing["immutable"]:
        return EditDecision(apply=False, reason="This skill is marked immutable — the household protected their own wording.")
    if not auto_adapt:
        return EditDecision(apply=False, reason="Auto-adapt is off for this household — the edit is proposed, not applied.")
    return EditDecision(apply=True, reason="Auto-adapt is on and this skill isn't immutable.")
