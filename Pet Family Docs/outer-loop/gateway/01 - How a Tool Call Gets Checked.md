# The Gateway — How a Tool Call Actually Gets Checked

The inner loop never calls a real system directly. Every tool call passes through the **Tool Gateway** first, and the gateway runs it through checks before deciding whether the action is allowed to actually happen.

---

## The flow

```
Inner loop wants to call a tool
        │
        ▼
   Tool Gateway intercepts the call
        │
        ▼
  1. Identity & Authorization check   ← ALWAYS runs, no exceptions
        │
        ▼
  2. Policy / Approval check          ← only runs if the tool needs it
        │
        ▼
   Allowed → action executes for real
   Blocked → paused, waits for a human's approval
```

## Two contrasting examples

**`get_pet_allergies` (a read)**
1. Identity check: is this session really this household's own? → yes → proceed
2. Policy check: skipped — nothing to threshold-check on a read
3. Result: executes immediately

**`expedite_autoship_order` (a $86 charge)**
1. Identity check: is this session really this household's own? → yes → proceed
2. Policy check: does $86 cross this household's threshold (baseline + any tightened skill)? → yes → **paused**
3. Result: held until a human approves, *then* executes

Same gateway, same two-step check — the only difference is whether step 2 has anything to actually check.

---

## Why this matters

The inner loop doesn't decide any of this itself — it just calls the tool and gets back either "done" or "pending." All of the actual judgment — who's allowed to see what, and which actions need a human — is enforced by the gateway, every single time, regardless of what the model was thinking when it made the call.
