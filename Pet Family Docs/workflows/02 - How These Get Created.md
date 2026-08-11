# Workflows — How They Actually Get Created

The interesting design decision here isn't the mechanics — it's *who's allowed to save one*, and whether the agent can do it on its own. Short answer: it depends on the blast radius.

---

## Why "the agent creates it on its own" is more defensible here than it was elsewhere

Earlier — for new data categories, new tools — we established a hard rule: promotion is always human-led, never something the agent decides on its own. The reasoning doesn't fully carry over here, and it's worth saying why: **every step in a late-bound workflow still passes through the same per-action gateway checks** (identity always, policy conditionally) regardless of who authored the sequence. The safety of any given step never depended on a human having reviewed the workflow's existence — it's enforced one level down, at the tool-call level, every time. So a workflow being agent-suggested doesn't weaken anything that was actually protecting the household.

## But scope still matters — split the bar by blast radius

| Scope | Who can initiate it | Why |
|---|---|---|
| **Household-scoped** — a personal shortcut for one family | Agent may *propose* it after noticing a repeated pattern; a lightweight yes/no from the person confirms it | Fully reversible, affects only this household, low stakes if it's slightly wrong |
| **Broad / template-level** — something Petsmart would roll out across many households | Stays human-initiated, reviewed like any other product decision | A subtly wrong sequence, multiplied across many households, is a much bigger mistake than one household's shortcut being off |

## What "agent-proposed" actually looks like

Not a silent, fully autonomous save. Something like:

> "I've done this same sequence for you three times now — reorder food, hold boarding, pull the vaccine record. Want me to save this as a shortcut called 'Trip Prep' so I don't have to ask each time?"

The person says yes or no. This is the same spirit as how a Skill gets taught — conversational, confirmed, visible afterward — just triggered by the agent noticing recurrence instead of the person stating a preference outright.

## What never changes, regardless of who initiated it

- Every step still resolves to a tool at runtime, through the ordinary planner.
- Every actual tool call still crosses the identity check and, where relevant, the policy/approval gate.
- The workflow is visible and revocable afterward — same as a skill, nothing hidden.

The only thing that's shifted from the earlier "always human-led" rule is *who gets to suggest* a household-scoped workflow exists. Everything that actually keeps an action safe is unchanged.
