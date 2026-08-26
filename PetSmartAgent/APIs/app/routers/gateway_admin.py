from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db, gateway
from app.auth import CurrentUser, get_current_user, require_household_match, require_human_actor
from app.errors import ApiError

router = APIRouter()


# --- Policy (human-only writes; see the Policy vs Skill split) --------------


@router.get("/gateway/tool-risk-classes")
async def list_tool_risk_classes(user: CurrentUser = Depends(get_current_user)):
    """Read-only, any logged-in user — not household-scoped data, just the
    static tool/risk-class list. Exists for the Policy tab's forbid_tool
    rule form (web/src/pages/PolicyPage.jsx): the browser has no MCP
    connection, so this is the only way it can list tool names for a
    multi-select without hardcoding them."""
    return await db.fetch("SELECT tool_name, risk_class FROM gateway.tool_risk_classes ORDER BY tool_name")


@router.get("/gateway/policy")
async def get_policy(user: CurrentUser = Depends(get_current_user)):
    policy = await db.fetchrow("SELECT * FROM gateway.household_policy WHERE household_id = $1", user.household_id)
    rules = await db.fetch(
        "SELECT * FROM gateway.policy_rules WHERE household_id = $1 AND enabled ORDER BY rule_type", user.household_id
    )
    return {
        "approval_threshold_usd": float(policy["approval_threshold_usd"]) if policy else 50.0,
        "approval_threshold_points": policy["approval_threshold_points"] if policy else 500,
        "auto_adapt_skills": bool(policy["auto_adapt_skills"]) if policy else False,
        "rules": [dict(r) for r in rules],
    }


class UpdatePolicy(BaseModel):
    approval_threshold_usd: float | None = None
    approval_threshold_points: int | None = None
    auto_adapt_skills: bool | None = None


@router.put("/gateway/policy")
async def update_policy(body: UpdatePolicy, user: CurrentUser = Depends(get_current_user)):
    # The only write path to gateway.household_policy other than signup's
    # own default-row insert (APIs/app/routers/auth.py) — and the only one
    # gated by require_human_actor. No MCP tool reaches this; an agent
    # token gets a 403 naming exactly why (see require_human_actor's own
    # docstring), independent of whatever an agent might argue for in chat.
    require_human_actor(user)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise ApiError(400, "No updatable fields provided")

    existing = await db.fetchrow("SELECT * FROM gateway.household_policy WHERE household_id = $1", user.household_id)
    async with db.transaction() as conn:
        sets = [f"{key} = ${i + 1}" for i, key in enumerate(fields)]
        values = list(fields.values())
        values.append(user.household_id)
        updated = await conn.fetchrow(
            f"UPDATE gateway.household_policy SET {', '.join(sets)}, updated_at = now() WHERE household_id = ${len(values)} RETURNING *",
            *values,
        )
        for key, new_value in fields.items():
            old_value = existing[key] if existing else None
            await conn.execute(
                "INSERT INTO gateway.policy_revisions (household_id, field, old_value, new_value, actor_user_id) VALUES ($1, $2, $3, $4, $5)",
                user.household_id,
                key,
                {"value": old_value} if old_value is not None else None,
                {"value": new_value},
                user.user_id,
            )
        return dict(updated)


class CreatePolicyRule(BaseModel):
    rule_type: Literal["forbid_ingredient", "require_species_match", "require_vaccination", "gate_behavioral_flag", "booking_horizon", "forbid_tool"]
    pet_id: str | None = None
    config: dict = {}


@router.post("/gateway/policy/rules", status_code=201)
async def create_policy_rule(body: CreatePolicyRule, user: CurrentUser = Depends(get_current_user)):
    require_human_actor(user)
    async with db.transaction() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO gateway.policy_rules (household_id, pet_id, rule_type, config, created_by)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING *
            """,
            user.household_id,
            body.pet_id,
            body.rule_type,
            body.config,
            user.user_id,
        )
        await conn.execute(
            "INSERT INTO gateway.policy_revisions (household_id, field, old_value, new_value, actor_user_id) VALUES ($1, 'policy_rules', NULL, $2, $3)",
            user.household_id,
            {"policy_rule_id": str(row["policy_rule_id"]), "rule_type": body.rule_type},
            user.user_id,
        )
        return dict(row)


@router.delete("/gateway/policy/rules/{policy_rule_id}")
async def delete_policy_rule(policy_rule_id: str, user: CurrentUser = Depends(get_current_user)):
    require_human_actor(user)
    existing = await db.fetchrow("SELECT * FROM gateway.policy_rules WHERE policy_rule_id = $1", policy_rule_id)
    if not existing:
        raise ApiError(404, "Policy rule not found")
    require_household_match(user, str(existing["household_id"]))

    async with db.transaction() as conn:
        row = await conn.fetchrow(
            "UPDATE gateway.policy_rules SET enabled = false, updated_at = now() WHERE policy_rule_id = $1 RETURNING *",
            policy_rule_id,
        )
        await conn.execute(
            "INSERT INTO gateway.policy_revisions (household_id, field, old_value, new_value, actor_user_id) VALUES ($1, 'policy_rules', $2, NULL, $3)",
            user.household_id,
            {"policy_rule_id": policy_rule_id, "rule_type": existing["rule_type"]},
            user.user_id,
        )
        return dict(row)


@router.get("/gateway/pending-actions")
async def list_pending_actions(status: str | None = None, user: CurrentUser = Depends(get_current_user)):
    return await db.fetch(
        """
        SELECT * FROM gateway.pending_actions
        WHERE household_id = $1 AND ($2::text IS NULL OR status = $2)
        ORDER BY requested_at DESC
        """,
        user.household_id,
        status,
    )


class ResolvePendingAction(BaseModel):
    status: Literal["approved", "rejected"]


@router.post("/gateway/pending-actions/{pending_action_id}/resolve")
async def resolve_pending_action(pending_action_id: str, body: ResolvePendingAction, user: CurrentUser = Depends(get_current_user)):
    action = await db.fetchrow("SELECT * FROM gateway.pending_actions WHERE pending_action_id = $1", pending_action_id)
    if not action:
        raise ApiError(404, "Pending action not found")
    require_household_match(user, str(action["household_id"]))
    if action["status"] != "pending":
        raise ApiError(409, f"Action already {action['status']}")

    resolved = await gateway.resolve_pending_action(
        pending_action_id, approve=(body.status == "approved"), resolved_by=user.user_id
    )
    return resolved
