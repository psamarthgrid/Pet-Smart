import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, Header

from app import db
from app.errors import ApiError

JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = 24


def _jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET is not set — see .env.example")
    return secret


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def create_access_token(*, user_id: str, household_id: str, email: str, role: str, actor: str = "human") -> str:
    """actor distinguishes a token minted for a real login (POST /auth/login,
    always "human") from one minted for the spawned inner-loop process
    (agent_runs.py, always "agent" — see mint_agent_token below). This is
    what makes 'the agent may not touch policy' (Pet Family Docs/outer-loop/
    gateway/00's tighten-only rule, reworked in this project's Policy vs
    Skill split) an enforceable server-side check instead of just 'we didn't
    give the agent that tool' — see require_human_actor.

    Defaulting to "human" is deliberately permissive: every token in
    circulation today comes from a real login, so this preserves existing
    behavior for every caller that doesn't pass actor explicitly. This is
    only safe because token minting is entirely under this module's control
    — there's no path for a caller to request a "human" actor claim without
    actually being the login/signup flow.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "user_id": user_id,
        "household_id": household_id,
        "email": email,
        "role": role,
        "actor": actor,
        "iat": now,
        "exp": now + timedelta(hours=JWT_EXPIRY_HOURS),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)


def mint_agent_token(user: "CurrentUser") -> str:
    """Called only from agent_runs.py, right before spawning the inner loop
    — never in response to a request the agent itself could trigger. Carries
    the same user/household/role as the human's own session (every existing
    identity check keeps working unchanged) but actor="agent", so
    require_human_actor rejects it. This is what closes the gap that the
    actor claim alone doesn't: POST /auth/login itself is unauthenticated by
    design and always mints actor="human" — if a credential ever reached the
    agent's context (pasted in chat, stored as a pet attribute, carried in a
    run summary), the agent could otherwise log in as the household and mint
    itself a fully human-actor token. Closing that path is Phase 3
    (containerizing the agent with an egress rule excluding /auth/*) — this
    claim and that network boundary are two separate, deliberately redundant
    layers, not substitutes for each other.
    """
    return create_access_token(user_id=user.user_id, household_id=user.household_id, email=user.email, role=user.role, actor="agent")


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    household_id: str
    email: str
    role: str
    actor: str = "human"


# The Identity & Authorization check — Pet Family Docs/outer-loop/gateway/
# 01 and 03: this dependency runs on every protected route with no
# risk_class exception, because unlike the policy/approval check, identity
# is never conditional. A missing/invalid/expired token always fails here,
# before any handler logic runs.
async def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "Missing bearer token — log in via POST /auth/login first")
    token = authorization.split(" ", 1)[1]
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as err:
        raise ApiError(401, f"Invalid or expired token: {err}")
    return CurrentUser(
        user_id=payload["user_id"],
        household_id=payload["household_id"],
        email=payload["email"],
        role=payload["role"],
        # .get(..., "human"), not ["actor"] — a token minted before this
        # field existed has no "actor" claim at all, and it was always a
        # real login, so absence means human, not an error.
        actor=payload.get("actor", "human"),
    )


def require_human_actor(user: CurrentUser) -> None:
    """The other half of mint_agent_token: routes the agent must never be
    able to affect — policy, and revoking/locking a skill — call this first,
    explicitly, the same way require_household_match is called explicitly
    for a body-supplied id. Pet Family Docs/outer-loop/gateway/00's
    tighten-only rule, reworked here as Policy vs Skill: the agent has no
    verb that reaches a policy route at all, and this is what happens if it
    somehow issues the HTTP call anyway (a hallucinated request, a bug in
    what's exposed via MCP, a future tool that forgets the boundary).

    The 403 message is written to be relayed back to the person verbatim —
    it's the concrete instance of 'if the user argues with a policy in
    chat, the agent explains and points them at the policy UI' from the
    plan, not just an internal error string.
    """
    if user.actor != "human":
        raise ApiError(
            403,
            "This is a policy your household set. I can't change it — you can update it in Settings → Policy.",
        )


# Returns the raw bearer token string rather than the decoded CurrentUser —
# needed wherever a route hands the token to a spawned process (see
# /agent/chat) that must itself call back into this API as this user, not
# just know who the user is.
async def get_raw_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "Missing bearer token — log in via POST /auth/login first")
    return authorization.split(" ", 1)[1]


# Use as a route dependency wherever the path has a {household_id} segment —
# FastAPI resolves `household_id` from the path automatically since the
# parameter name matches.
async def require_household(household_id: str, user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if household_id != user.household_id:
        raise ApiError(403, "Not authorized for this household")
    return user


# Use wherever the path has a {pet_id} segment instead. Needs a DB lookup
# (pets don't carry their owning household in the token) — this is the same
# check that makes "it's just a read" unsafe to skip, per doc 03.
async def require_pet(pet_id: str, user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    pet = await db.fetchrow("SELECT household_id FROM public.pets WHERE pet_id = $1", pet_id)
    if not pet or str(pet["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this pet")
    return user


def require_household_match(user: CurrentUser, household_id: str) -> None:
    """For routes where household_id arrives in the request body/query
    rather than the path, so it can't be wired up as a FastAPI Depends()
    parameter — call this explicitly inside the handler instead."""
    if household_id != user.household_id:
        raise ApiError(403, "Not authorized for this household")


async def require_pet_match(user: CurrentUser, pet_id: str) -> None:
    """Same as require_household_match, for a pet_id arriving in a body."""
    pet = await db.fetchrow("SELECT household_id FROM public.pets WHERE pet_id = $1", pet_id)
    if not pet or str(pet["household_id"]) != user.household_id:
        raise ApiError(403, "Not authorized for this pet")


def get_current_user_sync(token: str) -> CurrentUser:
    """Decode a token string directly (for WebSocket, which can't use FastAPI dependencies).
    Expects a token *without* the "Bearer " prefix."""
    if not token:
        raise ApiError(401, "Missing token")
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as err:
        raise ApiError(401, f"Invalid or expired token: {err}")
    return CurrentUser(
        user_id=payload["user_id"],
        household_id=payload["household_id"],
        email=payload["email"],
        role=payload["role"],
        actor=payload.get("actor", "human"),
    )
