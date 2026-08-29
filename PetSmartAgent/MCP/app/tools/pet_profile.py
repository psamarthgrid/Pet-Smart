from typing import Literal

from app.client import api
from app.server import mcp
from app.tool_helper import logged_tool


@mcp.tool(
    description="Get a pet basic profile: name, species, breed, DOB, weight, sex, spay/neuter status, microchip ID.",
    meta={"risk_class": "read_only", "capability": "pet_profile"},
)
@logged_tool("get_pet_profile", "Get pet profile")
async def get_pet_profile(pet_id: str) -> dict:
    return await api.get(f"/pets/{pet_id}")


@mcp.tool(
    description="Update basic profile fields for a pet. Only provided fields are changed.",
    meta={"risk_class": "write_low_risk", "capability": "pet_profile"},
)
@logged_tool("update_pet_profile", "Update pet profile")
async def update_pet_profile(
    pet_id: str,
    name: str | None = None,
    breed: str | None = None,
    dob: str | None = None,
    weight_kg: float | None = None,
    sex: str | None = None,
    spay_neuter_status: str | None = None,
    microchip_id: str | None = None,
) -> dict:
    body = {
        "name": name,
        "breed": breed,
        "dob": dob,
        "weight_kg": weight_kg,
        "sex": sex,
        "spay_neuter_status": spay_neuter_status,
        "microchip_id": microchip_id,
    }
    return await api.patch(f"/pets/{pet_id}", {k: v for k, v in body.items() if v is not None})


@mcp.tool(
    description="Get all known allergies for a pet, each tagged vet-confirmed or owner-reported.",
    meta={"risk_class": "read_only", "capability": "pet_profile"},
)
@logged_tool("get_pet_allergies", "Get pet allergies")
async def get_pet_allergies(pet_id: str) -> list:
    return await api.get(f"/pets/{pet_id}/allergies")


@mcp.tool(
    description="Record a new allergy for a pet. Use this before recommending or substituting any food/treat product.",
    meta={"risk_class": "write_low_risk", "capability": "pet_profile"},
)
@logged_tool("add_pet_allergy", "Add pet allergy")
async def add_pet_allergy(pet_id: str, allergen: str, source: Literal["vet-confirmed", "owner-reported"]) -> dict:
    return await api.post(f"/pets/{pet_id}/allergies", {"allergen": allergen, "source": source})


@mcp.tool(
    description="Get known medical conditions for a pet (e.g. diabetes, arthritis).",
    meta={"risk_class": "read_only", "capability": "pet_profile"},
)
@logged_tool("get_pet_medical_conditions", "Get pet medical conditions")
async def get_pet_medical_conditions(pet_id: str) -> list:
    return await api.get(f"/pets/{pet_id}/medical-conditions")


@mcp.tool(description="Record a medical condition for a pet.", meta={"risk_class": "write_low_risk", "capability": "pet_profile"})
@logged_tool("add_pet_medical_condition", "Add pet medical condition")
async def add_pet_medical_condition(pet_id: str, condition: str, source: str | None = None, notes: str | None = None) -> dict:
    return await api.post(f"/pets/{pet_id}/medical-conditions", {"condition": condition, "source": source, "notes": notes})


@mcp.tool(description="Get current/past medications and dosages for a pet.", meta={"risk_class": "read_only", "capability": "pet_profile"})
@logged_tool("get_pet_medications", "Get pet medications")
async def get_pet_medications(pet_id: str) -> list:
    return await api.get(f"/pets/{pet_id}/medications")


@mcp.tool(description="Record a medication for a pet.", meta={"risk_class": "write_low_risk", "capability": "pet_profile"})
@logged_tool("add_pet_medication", "Add pet medication")
async def add_pet_medication(
    pet_id: str, medication: str, dosage: str | None = None, frequency: str | None = None, source: str | None = None
) -> dict:
    return await api.post(
        f"/pets/{pet_id}/medications",
        {"medication": medication, "dosage": dosage, "frequency": frequency, "source": source},
    )


@mcp.tool(
    description=(
        "Get safety-relevant behavioral flags for a pet (e.g. 'reactive to other dogs', 'bites when nail-trimmed') "
        "— check before any grooming/boarding booking."
    ),
    meta={"risk_class": "read_only", "capability": "pet_profile"},
)
@logged_tool("get_pet_behavioral_flags", "Get pet behavioral flags")
async def get_pet_behavioral_flags(pet_id: str) -> list:
    return await api.get(f"/pets/{pet_id}/behavioral-flags")


@mcp.tool(description="Record a safety-relevant behavioral flag for a pet.", meta={"risk_class": "write_low_risk", "capability": "pet_profile"})
@logged_tool("add_pet_behavioral_flag", "Add pet behavioral flag")
async def add_pet_behavioral_flag(
    pet_id: str, flag_text: str, severity: Literal["low", "medium", "high"] | None = None, source: str | None = None
) -> dict:
    return await api.post(
        f"/pets/{pet_id}/behavioral-flags", {"flag_text": flag_text, "severity": severity, "source": source}
    )


@mcp.tool(
    description=(
        "Get vaccine/health records for a pet. Read-only — this is a mirror of vet-partner data (e.g. Banfield), "
        "not owned by this system."
    ),
    meta={"risk_class": "read_only", "capability": "pet_profile"},
)
@logged_tool("get_pet_vaccine_records", "Get pet vaccine/health records")
async def get_pet_vaccine_records(pet_id: str) -> list:
    return await api.get(f"/pets/{pet_id}/health-records")
