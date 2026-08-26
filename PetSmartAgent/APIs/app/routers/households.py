from fastapi import APIRouter, Depends

from app import db
from app.auth import CurrentUser, get_current_user, require_household, require_household_match
from app.errors import ApiError

router = APIRouter()


# Entry point for resolving a household from an external identifier — the
# deck's "one lookup" resolution starts here before any pet-scoped data can
# be pulled. Now that real login exists (app/auth.py), this can only ever
# resolve to the CALLER's own household — Pet Family Docs/outer-loop/gateway/
# 03: identity is never conditional, so a bare loyalty ID/email lookup can
# no longer return someone else's household just because you know it.
@router.get("/households")
async def resolve_household(
    treats_loyalty_id: str | None = None, email: str | None = None, user: CurrentUser = Depends(get_current_user)
):
    if not treats_loyalty_id and not email:
        raise ApiError(400, "Provide treats_loyalty_id or email as a query param")
    household = (
        await db.fetchrow("SELECT * FROM public.households WHERE treats_loyalty_id = $1", treats_loyalty_id)
        if treats_loyalty_id
        else await db.fetchrow("SELECT * FROM public.households WHERE contact_email = $1", email)
    )
    if not household:
        raise ApiError(404, "Household not found")
    require_household_match(user, str(household["household_id"]))
    return household


@router.get("/households/{household_id}")
async def get_household(household_id: str, user: CurrentUser = Depends(require_household)):
    household = await db.fetchrow("SELECT * FROM public.households WHERE household_id = $1", household_id)
    if not household:
        raise ApiError(404, "Household not found")
    return household


@router.get("/households/{household_id}/pets")
async def get_household_pets(household_id: str, user: CurrentUser = Depends(require_household)):
    return await db.fetch("SELECT * FROM public.pets WHERE household_id = $1 ORDER BY name", household_id)
