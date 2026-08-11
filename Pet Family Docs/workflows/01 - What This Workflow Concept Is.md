# Workflows — Late-Bound Steps, Not Hardcoded Tool Calls

This is the refined version of the Workflow concept — same category as before, better designed. Worth being precise about how it differs from both the earlier draft of "Workflow" and from "Skill," so the terms stay clean.

---

## The definition

A Workflow is a **saved, named sequence of plain-language steps.** Each step describes an *intent* — "check food supply," "reorder if needed," "hold the boarding slot" — with **no tool name attached.** Which actual tool satisfies a step gets decided at the moment the step runs, not when the workflow was written.

```json
{
  "workflow_id": "wf_trip_prep",
  "name": "Trip Prep",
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

No `"tool": "..."` field anywhere. That's the whole point.

---

## Why this isn't new infrastructure

Resolving "reorder_food_if_needed" to the actual tool `expedite_autoship_order` uses the **exact same planner mechanism** already used for a brand-new, never-seen-before request — matching a plain-language intent to a tool by its description. A Workflow, under this design, is really just **a saved list of goals fed through the ordinary planner one at a time**, instead of the planner inventing the whole list from a raw sentence. Nothing new has to be built to support this.

## What this fixes

If a tool gets renamed, replaced, or a second tool becomes available for the same job, **the workflow definition never needs to change.** It never named a tool in the first place — it only named an intent.

## How this differs from a Skill — still true, still worth restating

A Skill is one condition → one behavioral tweak ("never suggest grain"). A Workflow, even written this loosely, is a multi-step sequence. Late-binding changes *how* a workflow resolves its steps — it doesn't turn a workflow into a skill. Keep using "Skill" only for single-rule preferences, and "Workflow" for anything that's a sequence, however it's authored.

## The one trade-off, carried over from the earlier discussion

Late-binding is right for low-stakes steps. For anything financial or safety-relevant within a workflow, pin the exact tool rather than letting it re-resolve every run — otherwise a workflow could silently start using a different tool than the one that was ever actually reviewed.
