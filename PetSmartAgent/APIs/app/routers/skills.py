import re
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db
from app.auth import CurrentUser, get_current_user, require_human_actor, require_household_match, require_pet_match
from app.errors import ApiError
from app.skills_policy import assert_agent_may_edit, validate_scope_and_domain

router = APIRouter()


def _slug(domain: str, rule_text: str) -> str:
    """Derives the docs' outer-loop/skills/04 sk_<scope>_<domain>_<slug>
    convention from rule_text when the caller doesn't supply skill_slug —
    display-only (skill_id is the real primary key; see
    247f6a4b829d_skills_schema.py's own comment on why), so a rough slug is
    fine here."""
    words = re.findall(r"[a-z0-9]+", rule_text.lower())[:4]
    return f"sk_{domain}_" + "_".join(words) if words else f"sk_{domain}_untitled"


class TeachSkill(BaseModel):
    scope: Literal["pet", "household"]
    domain: str
    rule_text: str
    pet_id: str | None = None
    skill_slug: str | None = None


@router.post("/skills", status_code=201)
async def teach_skill(body: TeachSkill, user: CurrentUser = Depends(get_current_user)):
    validate_scope_and_domain(scope=body.scope, domain=body.domain, pet_id=body.pet_id)
    if body.pet_id:
        await require_pet_match(user, body.pet_id)

    # Human-authored rows default immutable=true (the household's own
    # wording is protected until THEY unlock it); agent-authored default
    # immutable=false (no human wording to protect yet) — see
    # skills.skills.immutable's own comment.
    immutable = user.actor == "human"
    slug = body.skill_slug or _slug(body.domain, body.rule_text)

    async with db.transaction() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO skills.skills
              (skill_slug, scope, household_id, pet_id, domain, rule_text, immutable, created_by_actor, created_by_user_id)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            RETURNING *
            """,
            slug,
            body.scope,
            user.household_id,
            body.pet_id,
            body.domain,
            body.rule_text,
            immutable,
            user.actor,
            user.user_id,
        )
        await conn.execute(
            "INSERT INTO skills.skill_revisions (skill_id, action, rule_text, actor, actor_user_id) VALUES ($1, 'taught', $2, $3, $4)",
            row["skill_id"],
            body.rule_text,
            user.actor,
            user.user_id,
        )
        return dict(row)


@router.get("/skills")
async def list_skills(
    pet_id: str | None = None,
    domain: str | None = None,
    status: str = "active",
    user: CurrentUser = Depends(get_current_user),
):
    # household_id is always the token's own — never a caller-supplied
    # filter — same isolation rule every other list route in this API
    # follows (see event_log.py, agent_runs.py's list_runs).
    return await db.fetch(
        """
        SELECT * FROM skills.skills
        WHERE household_id = $1
          AND ($2::uuid IS NULL OR pet_id = $2)
          AND ($3::text IS NULL OR domain = $3)
          AND ($4::text IS NULL OR status = $4)
        ORDER BY created_at DESC
        """,
        user.household_id,
        pet_id,
        domain,
        status,
    )


async def _require_skill(skill_id: str, user: CurrentUser) -> dict:
    row = await db.fetchrow("SELECT * FROM skills.skills WHERE skill_id = $1", skill_id)
    if not row:
        raise ApiError(404, "Skill not found")
    require_household_match(user, str(row["household_id"]))
    return row


class UpdateSkill(BaseModel):
    rule_text: str


@router.patch("/skills/{skill_id}")
async def update_skill(skill_id: str, body: UpdateSkill, user: CurrentUser = Depends(get_current_user)):
    existing = await _require_skill(skill_id, user)

    if user.actor == "human":
        # A human editing their own household's skill always applies —
        # there's no auditability concern to protect a human FROM their own
        # edit, and require_household_match above already confirmed it's
        # their own household's skill.
        action, rule_text_to_store = "updated", body.rule_text
    else:
        policy = await db.fetchrow("SELECT auto_adapt_skills FROM gateway.household_policy WHERE household_id = $1", user.household_id)
        auto_adapt = bool(policy["auto_adapt_skills"]) if policy else False
        decision = assert_agent_may_edit(existing=dict(existing), auto_adapt=auto_adapt)
        action = "updated" if decision.apply else "proposed"
        rule_text_to_store = body.rule_text if decision.apply else existing["rule_text"]

    async with db.transaction() as conn:
        if action != "proposed":
            row = await conn.fetchrow(
                "UPDATE skills.skills SET rule_text = $1, updated_at = now() WHERE skill_id = $2 RETURNING *",
                rule_text_to_store,
                skill_id,
            )
        else:
            row = existing
        await conn.execute(
            "INSERT INTO skills.skill_revisions (skill_id, action, rule_text, actor, actor_user_id) VALUES ($1, $2, $3, $4, $5)",
            skill_id,
            action,
            body.rule_text,  # the PROPOSED text, even when not applied — see skills.skill_revisions' own comment
            user.actor,
            user.user_id,
        )
        return dict(row) | {"edit_action": action}


@router.post("/skills/{skill_id}/revoke")
async def revoke_skill(skill_id: str, user: CurrentUser = Depends(get_current_user)):
    # No agent path here at all — MCP/app/tools/skills.py deliberately does
    # not implement revoke_skill (see the plan's Phase 6 and
    # 247f6a4b829d_skills_schema.py's comment on gateway.tool_risk_classes).
    # This check is defense-in-depth for the same route being reachable
    # directly, not the only thing standing between an agent and revocation.
    require_human_actor(user)
    existing = await _require_skill(skill_id, user)

    async with db.transaction() as conn:
        row = await conn.fetchrow(
            "UPDATE skills.skills SET status = 'revoked', revoked_at = now(), revoked_by = $1 WHERE skill_id = $2 RETURNING *",
            user.user_id,
            skill_id,
        )
        await conn.execute(
            "INSERT INTO skills.skill_revisions (skill_id, action, rule_text, actor, actor_user_id) VALUES ($1, 'revoked', $2, 'human', $3)",
            skill_id,
            existing["rule_text"],
            user.user_id,
        )
        return dict(row)


class SetImmutable(BaseModel):
    immutable: bool


@router.patch("/skills/{skill_id}/immutable")
async def set_immutable(skill_id: str, body: SetImmutable, user: CurrentUser = Depends(get_current_user)):
    """Human-only, either direction — the household is the only party who
    gets to decide whether their own skill is protected from the agent's
    later refinements. There is no MCP tool for this at all."""
    require_human_actor(user)
    await _require_skill(skill_id, user)
    return await db.fetchrow(
        "UPDATE skills.skills SET immutable = $1, updated_at = now() WHERE skill_id = $2 RETURNING *", body.immutable, skill_id
    )


@router.get("/skills/{skill_id}/revisions")
async def get_skill_revisions(skill_id: str, user: CurrentUser = Depends(get_current_user)):
    await _require_skill(skill_id, user)
    return await db.fetch("SELECT * FROM skills.skill_revisions WHERE skill_id = $1 ORDER BY created_at DESC", skill_id)
