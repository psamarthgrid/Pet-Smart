from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db
from app.auth import CurrentUser, require_pet
from app.errors import ApiError

router = APIRouter()

# Every route below takes `user: CurrentUser = Depends(require_pet)` — that
# dependency (app/auth.py) both confirms pet_id exists AND belongs to the
# caller's own household in one DB lookup, so a route body never needs its
# own separate existence check anymore. Pet Family Docs/outer-loop/gateway/
# 03 - Why Identity Check Never Gets Skipped.md: this runs on every single
# one of these, reads included — there is no risk_class that exempts it.

# --- Profile -----------------------------------------------------------------


@router.get("/pets/{pet_id}")
async def get_pet(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow("SELECT * FROM public.pets WHERE pet_id = $1", pet_id)


class UpdatePetProfile(BaseModel):
    name: str | None = None
    breed: str | None = None
    dob: str | None = None
    weight_kg: float | None = None
    sex: str | None = None
    spay_neuter_status: str | None = None
    microchip_id: str | None = None


@router.patch("/pets/{pet_id}")
async def update_pet(pet_id: str, body: UpdatePetProfile, user: CurrentUser = Depends(require_pet)):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise ApiError(400, f"No updatable fields provided (allowed: {', '.join(UpdatePetProfile.model_fields)})")
    sets = [f"{key} = ${i + 1}" for i, key in enumerate(fields)]
    values = list(fields.values())
    values.append(pet_id)
    return await db.fetchrow(
        f"UPDATE public.pets SET {', '.join(sets)}, updated_at = now() WHERE pet_id = ${len(values)} RETURNING *",
        *values,
    )


# --- Allergies -----------------------------------------------------------------


@router.get("/pets/{pet_id}/allergies")
async def get_allergies(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetch("SELECT * FROM public.pet_allergies WHERE pet_id = $1 ORDER BY added_on DESC", pet_id)


class AddAllergy(BaseModel):
    allergen: str
    source: Literal["vet-confirmed", "owner-reported"]


@router.post("/pets/{pet_id}/allergies", status_code=201)
async def add_allergy(pet_id: str, body: AddAllergy, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        "INSERT INTO public.pet_allergies (pet_id, allergen, source) VALUES ($1, $2, $3) RETURNING *",
        pet_id,
        body.allergen,
        body.source,
    )


# --- Medical conditions ---------------------------------------------------------


@router.get("/pets/{pet_id}/medical-conditions")
async def get_medical_conditions(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetch("SELECT * FROM public.pet_medical_conditions WHERE pet_id = $1 ORDER BY added_on DESC", pet_id)


class AddMedicalCondition(BaseModel):
    condition: str
    source: str | None = None
    notes: str | None = None


@router.post("/pets/{pet_id}/medical-conditions", status_code=201)
async def add_medical_condition(pet_id: str, body: AddMedicalCondition, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        "INSERT INTO public.pet_medical_conditions (pet_id, condition, source, notes) VALUES ($1, $2, $3, $4) RETURNING *",
        pet_id,
        body.condition,
        body.source,
        body.notes,
    )


# --- Medications -----------------------------------------------------------------


@router.get("/pets/{pet_id}/medications")
async def get_medications(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetch("SELECT * FROM public.pet_medications WHERE pet_id = $1 ORDER BY added_on DESC", pet_id)


class AddMedication(BaseModel):
    medication: str
    dosage: str | None = None
    frequency: str | None = None
    source: str | None = None


@router.post("/pets/{pet_id}/medications", status_code=201)
async def add_medication(pet_id: str, body: AddMedication, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        "INSERT INTO public.pet_medications (pet_id, medication, dosage, frequency, source) VALUES ($1, $2, $3, $4, $5) RETURNING *",
        pet_id,
        body.medication,
        body.dosage,
        body.frequency,
        body.source,
    )


# --- Behavioral flags -----------------------------------------------------------


@router.get("/pets/{pet_id}/behavioral-flags")
async def get_behavioral_flags(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetch("SELECT * FROM public.pet_behavioral_flags WHERE pet_id = $1 ORDER BY added_on DESC", pet_id)


class AddBehavioralFlag(BaseModel):
    flag_text: str
    severity: Literal["low", "medium", "high"] | None = None
    source: str | None = None


@router.post("/pets/{pet_id}/behavioral-flags", status_code=201)
async def add_behavioral_flag(pet_id: str, body: AddBehavioralFlag, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        "INSERT INTO public.pet_behavioral_flags (pet_id, flag_text, severity, source) VALUES ($1, $2, $3, $4) RETURNING *",
        pet_id,
        body.flag_text,
        body.severity,
        body.source,
    )


# --- Health records (read-only vet-partner cache) ------------------------------


@router.get("/pets/{pet_id}/health-records")
async def get_health_records(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetch("SELECT * FROM public.pet_health_records WHERE pet_id = $1 ORDER BY record_date DESC", pet_id)


# --- Boarding preferences (1:1) ---------------------------------------------------


@router.get("/pets/{pet_id}/boarding-preferences")
async def get_boarding_preferences(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow("SELECT * FROM public.pet_boarding_prefs WHERE pet_id = $1", pet_id)


class BoardingPrefs(BaseModel):
    preferred_suite: str | None = None
    notify_style: str | None = None
    notes: str | None = None


@router.patch("/pets/{pet_id}/boarding-preferences")
async def update_boarding_preferences(pet_id: str, body: BoardingPrefs, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        """
        INSERT INTO public.pet_boarding_prefs (pet_id, preferred_suite, notify_style, notes)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (pet_id) DO UPDATE SET
          preferred_suite = COALESCE(EXCLUDED.preferred_suite, public.pet_boarding_prefs.preferred_suite),
          notify_style = COALESCE(EXCLUDED.notify_style, public.pet_boarding_prefs.notify_style),
          notes = COALESCE(EXCLUDED.notes, public.pet_boarding_prefs.notes),
          updated_at = now()
        RETURNING *
        """,
        pet_id,
        body.preferred_suite,
        body.notify_style,
        body.notes,
    )


# --- Grooming preferences (1:1) ---------------------------------------------------


@router.get("/pets/{pet_id}/grooming-preferences")
async def get_grooming_preferences(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow("SELECT * FROM public.pet_grooming_prefs WHERE pet_id = $1", pet_id)


class GroomingPrefs(BaseModel):
    preferred_groomer: str | None = None
    style_notes: str | None = None
    frequency: str | None = None


@router.patch("/pets/{pet_id}/grooming-preferences")
async def update_grooming_preferences(pet_id: str, body: GroomingPrefs, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        """
        INSERT INTO public.pet_grooming_prefs (pet_id, preferred_groomer, style_notes, frequency)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (pet_id) DO UPDATE SET
          preferred_groomer = COALESCE(EXCLUDED.preferred_groomer, public.pet_grooming_prefs.preferred_groomer),
          style_notes = COALESCE(EXCLUDED.style_notes, public.pet_grooming_prefs.style_notes),
          frequency = COALESCE(EXCLUDED.frequency, public.pet_grooming_prefs.frequency),
          updated_at = now()
        RETURNING *
        """,
        pet_id,
        body.preferred_groomer,
        body.style_notes,
        body.frequency,
    )


# --- Subscriptions / dietary preference (Autoship) --------------------------------


@router.get("/pets/{pet_id}/subscriptions")
async def get_subscriptions(pet_id: str, user: CurrentUser = Depends(require_pet)):
    return await db.fetch("SELECT * FROM public.pet_subscriptions WHERE pet_id = $1 ORDER BY created_at DESC", pet_id)


@router.post("/pets/{pet_id}/subscriptions/{subscription_id}/expedite")
async def expedite_subscription(pet_id: str, subscription_id: str, user: CurrentUser = Depends(require_pet)):
    row = await db.fetchrow(
        """
        UPDATE public.pet_subscriptions
        SET next_ship_date = CURRENT_DATE + 1, updated_at = now()
        WHERE id = $1 AND pet_id = $2 AND status = 'active'
        RETURNING *
        """,
        subscription_id,
        pet_id,
    )
    if not row:
        raise ApiError(404, "Active subscription not found for this pet")
    return row


@router.post("/pets/{pet_id}/subscriptions/{subscription_id}/pause")
async def pause_subscription(pet_id: str, subscription_id: str, user: CurrentUser = Depends(require_pet)):
    row = await db.fetchrow(
        """
        UPDATE public.pet_subscriptions
        SET status = 'paused', updated_at = now()
        WHERE id = $1 AND pet_id = $2
        RETURNING *
        """,
        subscription_id,
        pet_id,
    )
    if not row:
        raise ApiError(404, "Subscription not found for this pet")
    return row


class DietaryPref(BaseModel):
    pref_type: Literal["formula", "flavor", "brand"]
    pref_value: str


@router.patch("/pets/{pet_id}/dietary-preference")
async def update_dietary_preference(pet_id: str, body: DietaryPref, user: CurrentUser = Depends(require_pet)):
    async with db.transaction() as conn:
        await conn.execute(
            "DELETE FROM public.pet_dietary_prefs WHERE pet_id = $1 AND pref_type = $2", pet_id, body.pref_type
        )
        row = await conn.fetchrow(
            "INSERT INTO public.pet_dietary_prefs (pet_id, pref_type, pref_value) VALUES ($1, $2, $3) RETURNING *",
            pet_id,
            body.pref_type,
            body.pref_value,
        )
        return dict(row)


# --- Booking history (generic, cross-domain summary) -------------------------------


@router.get("/pets/{pet_id}/booking-history")
async def get_booking_history(pet_id: str, booking_type: str | None = None, user: CurrentUser = Depends(require_pet)):
    return await db.fetch(
        """
        SELECT * FROM public.pet_booking_history
        WHERE pet_id = $1 AND ($2::text IS NULL OR booking_type = $2)
        ORDER BY booking_date DESC
        """,
        pet_id,
        booking_type,
    )


# --- Generic attribute bucket (likes/dislikes/notes/nicknames) ---------------------


@router.get("/pets/{pet_id}/attributes")
async def get_attributes(pet_id: str, category: str | None = None, user: CurrentUser = Depends(require_pet)):
    return await db.fetch(
        """
        SELECT * FROM public.pet_attributes
        WHERE pet_id = $1 AND ($2::text IS NULL OR category = $2)
        ORDER BY created_at DESC
        """,
        pet_id,
        category,
    )


class SetAttribute(BaseModel):
    category: str
    key: str | None = None
    value: str


@router.post("/pets/{pet_id}/attributes", status_code=201)
async def set_attribute(pet_id: str, body: SetAttribute, user: CurrentUser = Depends(require_pet)):
    return await db.fetchrow(
        "INSERT INTO public.pet_attributes (pet_id, category, key, value) VALUES ($1, $2, $3, $4) RETURNING *",
        pet_id,
        body.category,
        body.key,
        body.value,
    )


# --- Cross-domain booking views (salon / petshotel) ---------------------------------


@router.get("/pets/{pet_id}/grooming-appointments")
async def get_grooming_appointments(pet_id: str, status: str | None = None, user: CurrentUser = Depends(require_pet)):
    return await db.fetch(
        """
        SELECT a.*, s.name AS service_name, g.name AS groomer_name, cs.slot_start, cs.slot_end
        FROM salon.appointments a
        JOIN salon.services s ON s.service_id = a.service_id
        JOIN salon.groomers g ON g.groomer_id = a.groomer_id
        JOIN salon.calendar_slots cs ON cs.slot_id = a.slot_id
        WHERE a.pet_id = $1 AND ($2::text IS NULL OR a.status = $2)
        ORDER BY cs.slot_start DESC
        """,
        pet_id,
        status,
    )


@router.get("/pets/{pet_id}/boarding-reservations")
async def get_boarding_reservations(pet_id: str, status: str | None = None, user: CurrentUser = Depends(require_pet)):
    return await db.fetch(
        """
        SELECT r.*, su.suite_name, pk.tier, pk.name AS package_name
        FROM petshotel.reservations r
        JOIN petshotel.suites su ON su.suite_id = r.suite_id
        JOIN petshotel.packages pk ON pk.package_id = r.package_id
        WHERE r.pet_id = $1 AND ($2::text IS NULL OR r.status = $2)
        ORDER BY r.check_in_date DESC
        """,
        pet_id,
        status,
    )
