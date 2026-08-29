"""Preference Extractor — the applier half.

A preference is a value for a slot that already exists, so applying one is an
overwrite and nothing more. There is no conflict case here by design: a slot
holding a different value is not a contradiction to resolve, it is simply an
old value, and the whole point of a slot is that the newest value wins. This
applier therefore never asks the household anything.
"""

import sys

# grooming/boarding take every slot in one PATCH; diet's tool takes one
# (pref_type, pref_value) pair per call — see MCP/app/tools/preferences.py and
# food_orders' update_dietary_preference.
_BULK_TOOLS = {
    "grooming": "update_grooming_preferences",
    "boarding": "update_boarding_preferences",
}


async def apply_preferences(preferences: list[dict], *, mcp, identity, pet_names: dict) -> list[str]:
    """Returns one human-readable line per slot actually written, for the
    chat's "Learned:" note. A failure on one preference never stops the
    others: these are independent single-slot writes, and half of them
    landing is strictly better than none."""
    learned = []
    for pref in preferences:
        pet_id, domain, fields = pref["pet_id"], pref["domain"], pref["fields"]
        # Same guard act.py applies before any tool call — the run's own
        # authorized pet list, not the model's word for it.
        try:
            identity.check(pet_id=pet_id)
        except PermissionError as err:
            print(f"[learn] refusing preference write: {err}", file=sys.stderr)
            continue

        name = pet_names.get(pet_id, "this pet")
        try:
            if domain in _BULK_TOOLS:
                await mcp.call_tool(_BULK_TOOLS[domain], {"pet_id": pet_id, **fields})
                learned += [f"{name}'s {_slot_label(slot)}: {value}" for slot, value in fields.items()]
            else:
                for slot, value in fields.items():
                    await mcp.call_tool(
                        "update_dietary_preference", {"pet_id": pet_id, "pref_type": slot, "pref_value": value}
                    )
                    learned.append(f"{name}'s {_slot_label(slot)}: {value}")
        except Exception as err:  # noqa: BLE001 — a failed learning write must not fail the run
            print(f"[learn] preference write failed for {domain}/{pet_id}: {err}", file=sys.stderr)
    return learned


def _slot_label(slot: str) -> str:
    return slot.replace("_", " ")
