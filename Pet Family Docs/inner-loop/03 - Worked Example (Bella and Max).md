# The Inner Loop — Worked Example

Walking through one real request, stage by stage, using the tools and memory design from the other folders. This is the same example we've used throughout — it's the clearest way to see the loop actually working.

---

**The request:**
> "Get us ready for the trip next week — Bella and Max."

---

### Goal
The agent now knows what's being asked, in plain language. Nothing more needed from the person yet.

### Context
It looks up both pets in one go:
- Bella → grain-free allergy flag
- Max → no boarding history on file

(This is `get_pet_allergies` and `get_pet_boarding_preferences` from the tools reference doc, both called as part of one context-lookup step.)

### Plan
The request gets broken into three separate tasks:
1. Top off Bella's Autoship order
2. Hold a Doggie Day Camp slot for Max
3. Pull Bella's vaccine record, for the sitter

### Act
Each task becomes a real tool call:
- `expedite_autoship_order` → Bella's food ships Thursday
- `hold_boarding_slot` → Max's Day Camp slot held, Mon–Wed
- `get_pet_vaccine_records` → read-only pull of Bella's vaccine info

### Observe
It checks the results: all three worked. But one of them — the Autoship top-off — costs $86, which crosses the approval threshold. So instead of just confirming everything silently, it holds that one action and asks the person first: *"Confirm the $86 Autoship top-off?"*

---

### Then it keeps going — a new task shows up mid-conversation

The person replies: *"Yes — and can she get a bath before we go?"*

This is a **new task**, not a new request from scratch. The loop goes back to Plan, adds "book grooming," and Acts on it the same way — calling the grooming-booking tool — without restarting the whole conversation.

**Final result:** food reordered, boarding held, vaccine record pulled, grooming booked, one approval given — and a new preference saved for later: *"Bella = grain-free, always."*

That last part — saving the preference — is the **skills** system from our earlier docs, kicking in automatically once the pattern is confirmed.
