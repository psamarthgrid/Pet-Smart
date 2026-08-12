from fastapi import APIRouter

from app import db
from app.errors import ApiError

router = APIRouter()


# Entry point for resolving a household from an external identifier — the
# deck's "one lookup" resolution starts here before any pet-scoped data can
# be pulled.
@router.get("/households")
async def resolve_household(treats_loyalty_id: str | None = None, email: str | None = None):
    if not treats_loyalty_id and not email:
        raise ApiError(400, "Provide treats_loyalty_id or email as a query param")
    household = (
        await db.fetchrow("SELECT * FROM public.households WHERE treats_loyalty_id = $1", treats_loyalty_id)
        if treats_loyalty_id
        else await db.fetchrow("SELECT * FROM public.households WHERE contact_email = $1", email)
    )
    if not household:
        raise ApiError(404, "Household not found")
    return household


@router.get("/households/{household_id}")
async def get_household(household_id: str):
    household = await db.fetchrow("SELECT * FROM public.households WHERE household_id = $1", household_id)
    if not household:
        raise ApiError(404, "Household not found")
    return household


@router.get("/households/{household_id}/pets")
async def get_household_pets(household_id: str):
    return await db.fetch("SELECT * FROM public.pets WHERE household_id = $1 ORDER BY name", household_id)
