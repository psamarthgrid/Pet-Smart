from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db, gateway
from app.auth import CurrentUser, require_household
from app.errors import ApiError

router = APIRouter()


@router.get("/loyalty/{household_id}/balance")
async def get_balance(household_id: str, user: CurrentUser = Depends(require_household)):
    account = await db.fetchrow("SELECT * FROM loyalty.accounts WHERE household_id = $1", household_id)
    if not account:
        raise ApiError(404, "No loyalty account for this household")
    return account


class Redeem(BaseModel):
    points: int
    reward_description: str
    reference: dict | None = None


# tool_input carries household_id explicitly (unlike the live route, where
# it's a path param) so this stays self-contained for gateway.resolve_pending_action
# to call later with nothing but the stored input dict.
async def _execute_redeem(tool_input: dict) -> dict:
    household_id = tool_input["household_id"]
    points = tool_input["points"]
    async with db.transaction() as conn:
        account = await conn.fetchrow("SELECT * FROM loyalty.accounts WHERE household_id = $1 FOR UPDATE", household_id)
        if not account:
            raise ApiError(404, "No loyalty account for this household")
        if account["points_balance"] < points:
            raise ApiError(409, f"Insufficient points: balance is {account['points_balance']}, requested {points}")

        updated_account = await conn.fetchrow(
            """
            UPDATE loyalty.accounts
            SET points_balance = points_balance - $1,
                lifetime_points_redeemed = lifetime_points_redeemed + $1,
                updated_at = now()
            WHERE household_id = $2
            RETURNING *
            """,
            points,
            household_id,
        )

        redemption = await conn.fetchrow(
            """
            INSERT INTO loyalty.redemptions (household_id, points_redeemed, reward_description, reference, status)
            VALUES ($1, $2, $3, $4, 'fulfilled')
            RETURNING *
            """,
            household_id,
            points,
            tool_input["reward_description"],
            tool_input.get("reference") or {},
        )

        return {"account": dict(updated_account), "redemption": dict(redemption)}


gateway.register_executor("redeem_treats_points", _execute_redeem)


@router.post("/loyalty/{household_id}/redeem", status_code=201)
async def redeem_points(household_id: str, body: Redeem, user: CurrentUser = Depends(require_household)):
    if body.points <= 0:
        raise ApiError(400, "points must be positive")

    tool_input = {**body.model_dump(), "household_id": household_id}
    # Must happen BEFORE the deduction — see salon.py's book_appointment for
    # the same note. If this raises PendingApproval, _execute_redeem never
    # runs, so the balance is untouched until a human approves it.
    await gateway.gate_action(
        household_id=household_id, tool_name="redeem_treats_points", tool_input=tool_input, amount=body.points, currency="points"
    )
    return await _execute_redeem(tool_input)
