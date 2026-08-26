from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db
from app.auth import CurrentUser, create_access_token, get_current_user, hash_password, verify_password
from app.errors import ApiError

router = APIRouter()


class Signup(BaseModel):
    email: str
    password: str
    contact_name: str | None = None
    # Link to an existing household via its Treats membership if one
    # matches; otherwise a brand-new household is created for this signup.
    treats_loyalty_id: str | None = None


@router.post("/auth/signup", status_code=201)
async def signup(body: Signup):
    existing = await db.fetchrow("SELECT user_id FROM auth.users WHERE email = $1", body.email)
    if existing:
        raise ApiError(409, "An account with this email already exists")

    household = None
    if body.treats_loyalty_id:
        household = await db.fetchrow(
            "SELECT * FROM public.households WHERE treats_loyalty_id = $1", body.treats_loyalty_id
        )

    async with db.transaction() as conn:
        if not household:
            household = await conn.fetchrow(
                "INSERT INTO public.households (treats_loyalty_id, contact_name, contact_email) VALUES ($1, $2, $3) RETURNING *",
                body.treats_loyalty_id,
                body.contact_name,
                body.email,
            )
            household = dict(household)
            # A household needs a default policy row before any write_financial
            # tool can be gated for it — see app/gateway.py.
            await conn.execute(
                "INSERT INTO gateway.household_policy (household_id) VALUES ($1) ON CONFLICT DO NOTHING",
                household["household_id"],
            )

        user = await conn.fetchrow(
            "INSERT INTO auth.users (household_id, email, password_hash) VALUES ($1, $2, $3) RETURNING *",
            household["household_id"],
            body.email,
            hash_password(body.password),
        )

    token = create_access_token(
        user_id=str(user["user_id"]), household_id=str(user["household_id"]), email=user["email"], role=user["role"]
    )
    return {"access_token": token, "user_id": user["user_id"], "household_id": user["household_id"]}


class Login(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
async def login(body: Login):
    user = await db.fetchrow("SELECT * FROM auth.users WHERE email = $1", body.email)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise ApiError(401, "Incorrect email or password")

    await db.execute("UPDATE auth.users SET last_login_at = now() WHERE user_id = $1", user["user_id"])

    token = create_access_token(
        user_id=str(user["user_id"]), household_id=str(user["household_id"]), email=user["email"], role=user["role"]
    )
    return {"access_token": token, "user_id": user["user_id"], "household_id": user["household_id"]}


@router.get("/auth/me")
async def me(user: CurrentUser = Depends(get_current_user)):
    return {
        "user_id": user.user_id,
        "household_id": user.household_id,
        "email": user.email,
        "role": user.role,
        "actor": user.actor,
    }
