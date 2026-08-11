# The Inner Loop — The Five Stages

**In one line:** the inner loop is the "figure it out and do it" part of the agent. It doesn't decide what it's *allowed* to do — that's the outer loop's job (separate doc, coming later). The inner loop just runs, over and over, until the goal is done.

It always follows the same five steps:

**Goal → Context → Plan → Act → Observe → (repeat if needed)**

---

## The five steps, plainly

| Step | In plain words | What it's backed by |
|---|---|---|
| **Goal** | Someone asks for something — "get us ready for the trip." Just a sentence, nothing structured needed. | The app, website, or chat/voice interface |
| **Context** | Before doing anything, it looks up what it already knows — which pets, what allergies, what preferences. This is everything from our memory docs. | BigQuery + Vector Search |
| **Plan** | Breaks the one sentence into a short list of concrete tasks. | The planner (Google's Vertex AI Agent Engine) |
| **Act** | Actually does the tasks, by calling the tools we designed — `expedite_autoship_order`, `hold_boarding_slot`, etc. | The Tool Gateway (MCP) |
| **Observe** | Checks whether each action actually worked, and decides if more needs to happen. | Grounding / evidence checking |

If Observe finds there's more to do, it loops back to Plan and keeps going — it doesn't stop after one pass.

---

## Not all one model — a mini "call center"

A useful way to think about it: this isn't one AI doing everything. It's more like a call center where the request gets routed to whoever's right for the job:

- **Gemini Flash** — the front desk. Fast and cheap, handles simple routing ("which kind of request is this").
- **Gemini Pro** — the regular staff. Handles the actual planning — breaking a sentence into tasks.
- **Claude Sonnet/Opus** — the senior specialist. Only called in for genuinely hard, multi-step reasoning.

The point of splitting it this way: easy requests stay fast and cheap, and only the hard ones cost more — the difficulty of the request decides the cost, not a flat rate per conversation.
