# The Outer Loop — The Policy Engine and Human Approval

These two pieces work as a pair: the policy engine decides *what needs a human*, and the approval gate is *how* that human gets asked.

---

## What the policy engine actually does

Every action the inner loop wants to take gets checked against a rulebook before it's allowed to happen. Simple example rule: *"any charge over $50 needs a person's sign-off first."*

It doesn't block the action outright — it just decides whether a human needs to say yes first.

---

## The $86 example, plainly

In the trip-prep example (see the `inner-loop` folder), three things happened:
1. Reorder Bella's food — **$86 charge**
2. Hold Max's boarding slot — no charge
3. Pull Bella's vaccine record — read-only, nothing to approve

Only the first one crosses the $50 threshold. So instead of interrupting the person three times, the policy engine flags **just that one action**, and it gets batched into a single question: *"Confirm the $86 Autoship top-off?"*

That's the whole point of having a policy engine instead of asking permission for everything, or nothing: it interrupts exactly as often as it needs to, and no more.

---

## How the approval gate works

Once something's flagged, the request doesn't just sit there waiting — it **pauses itself** (same idea as the "pause and resume" mechanic from the inner-loop workflows doc) until the person actually responds. No charge fires, no booking confirms, until a real "yes" comes back. Once it does, that one specific action goes through.

---

## The safety rail on skills: "tighten only, never loosen"

Remember from the tools docs: a pet parent can teach a skill like *"always ask before any charge, even under $50."* That's allowed — it makes the policy stricter.

What's **not** allowed: teaching a skill that tries to *remove* a required approval — like "never ask me about charges." The policy engine enforces a simple rule: a taught skill can only add caution, never take it away. This matters because it means the approval gate can't accidentally (or deliberately) be talked out of existing.
