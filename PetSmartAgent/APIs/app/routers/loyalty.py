from fastapi import APIRouter
from pydantic import BaseModel

from app import db
from app.errors import ApiError

router = APIRouter()


@router.get("/loyalty/{household_id}/balance")
async def get_balance(household_id: str):
    account = await db.fetchrow("SELECT * FROM loyalty.accounts WHERE household_id = $1", household_id)
    if not account:
        raise ApiError(404, "No loyalty account for this household")
    return account


class Redeem(BaseModel):
    points: int
    reward_description: str
    reference: dict | None = None


@router.post("/loyalty/{household_id}/redeem", status_code=201)
async def redeem_points(household_id: str, body: Redeem):
    if body.points <= 0:
        raise ApiError(400, "points must be positive")

    async with db.transaction() as conn:
        account = await conn.fetchrow("SELECT * FROM loyalty.accounts WHERE household_id = $1 FOR UPDATE", household_id)
        if not account:
            raise ApiError(404, "No loyalty account for this household")
        if account["points_balance"] < body.points:
            raise ApiError(409, f"Insufficient points: balance is {account['points_balance']}, requested {body.points}")

        updated_account = await conn.fetchrow(
            """
            UPDATE loyalty.accounts
            SET points_balance = points_balance - $1,
                lifetime_points_redeemed = lifetime_points_redeemed + $1,
                updated_at = now()
            WHERE household_id = $2
            RETURNING *
            """,
            body.points,
            household_id,
        )

        redemption = await conn.fetchrow(
            """
            INSERT INTO loyalty.redemptions (household_id, points_redeemed, reward_description, reference, status)
            VALUES ($1, $2, $3, $4, 'fulfilled')
            RETURNING *
            """,
            household_id,
            body.points,
            body.reward_description,
            body.reference or {},
        )

        return {"account": dict(updated_account), "redemption": dict(redemption)}
