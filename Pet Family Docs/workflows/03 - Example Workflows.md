# Workflows — Examples, Late-Bound

Same three examples from earlier, rewritten with no tool names attached — each step is just an intent, resolved to a real tool only when it actually runs.

---

## Trip Prep (household-scoped, agent-proposed after a repeated request)

```json
{
  "workflow_id": "wf_trip_prep",
  "scope": "household",
  "created_by": "agent_proposed",
  "confirmed_by_user": true,
  "trigger": "on_request",
  "steps": [
    { "step": "check_food_supply" },
    { "step": "reorder_food_if_needed" },
    { "step": "check_medications" },
    { "step": "refill_medication_if_needed" },
    { "step": "hold_boarding_slot" },
    { "step": "pull_vaccine_record" },
    { "step": "confirm_with_parent" }
  ]
}
```

## Monthly Restock (broader pattern, human-reviewed template)

```json
{
  "workflow_id": "wf_monthly_restock",
  "scope": "household",
  "created_by": "petsmart_template",
  "trigger": "scheduled_monthly",
  "steps": [
    { "step": "check_food_level" },
    { "step": "check_medication_level" },
    { "step": "top_off_if_low" },
    { "step": "notify_parent" }
  ]
}
```

## Groom Prep (taught in natural language, no matching tool existed yet)

```json
{
  "workflow_id": "wf_groom_prep",
  "scope": "pet",
  "created_by": "pet_parent_taught",
  "trigger": "on_request",
  "steps": [
    { "step": "check_grooming_preferences" },
    { "step": "flag_any_skin_or_allergy_notes" },
    { "step": "book_grooming_appointment" }
  ]
}
```

---

## The pattern across all three

No step names a tool. Each one gets resolved by the ordinary planner, against whatever tools currently exist, every time the workflow runs. The only things that differ across these three are **scope** (household vs. pet) and **who created it** (agent-proposed + confirmed, a Petsmart-built template, or taught directly by a person) — not the mechanism that actually executes the steps.
