# The Gateway — Risk Class: Marking a Tool Safe or Not

Each tool's definition can carry a flag that tells the gateway whether it even needs to run the policy/approval check. This is what lets a read skip straight through while a charge gets stopped and checked.

---

## The flag

```json
{
  "name": "get_pet_allergies",
  "risk_class": "read_only",
  "...": "..."
}
```

## Risk classes, applied to tools we've already defined

| Tool | Risk class | Needs approval check? |
|---|---|---|
| `get_pet_allergies` | `read_only` | No |
| `get_pet_vaccine_records` | `read_only` | No |
| `list_skills` | `read_only` | No |
| `add_pet_allergy` | `write_low_risk` | No threshold, but still validated (taxonomy check) |
| `hold_boarding_slot` | `write_operational` | Only if it involves a cost above threshold |
| `expedite_autoship_order` | `write_financial` | Yes — checked against the spending threshold every time |
| `book_grooming_appointment` | `write_financial` or `write_operational`, depending on cost | Same logic — checked against the amount |

## Why this is useful

Without a flag like this, the gateway would have to guess, per call, whether to bother asking the Policy Engine anything. With it, the decision is explicit and sits right in the tool's own definition — a `read_only` tool is *declared* safe to skip the approval step, rather than the gateway inferring it. It also makes it obvious, just by looking at the tool list, which tools carry real consequence and which don't.
