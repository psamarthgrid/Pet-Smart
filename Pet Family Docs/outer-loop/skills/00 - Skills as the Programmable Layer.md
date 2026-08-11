# The Outer Loop — Skills as the Programmable Layer

Skills got introduced in the `tools` folder as a data/tool mechanism. Here's the other half of that story: skills are also **how a regular person, not an engineer, actually programs the outer loop.**

---

## The core idea, restated simply

Normally, "programming" something means an engineer writes code and ships an update. A skill skips that entirely — someone just *says* a rule out loud, in conversation, and it becomes a permanent part of how the agent behaves for them from then on.

*"Bella gets grain-free, always"* isn't a request. It's a rule that gets saved and applied automatically, forever, without being asked again.

---

## Three different people can do this, not just customers

| Who | Example skill |
|---|---|
| Pet parent | "Bella gets grain-free, always — never suggest a substitute with grain." |
| Merchandiser | "Never include Autoship SKUs in flash promotions." |
| Ops associate | "For this exception type, always route to the regional fulfillment center first." |

Same mechanism, three different roles, each shaping the agent's behavior within their own scope — a pet parent's skill only affects their own household; a merchandiser's only affects their own promotions.

---

## Why this is more than a nice feature — it's a moat

Every skill a pet parent teaches is time invested that doesn't transfer anywhere else. If they switched to a competitor, that competitor starts from zero — it has no memory of six months of "how this family likes things done." The value compounds the longer someone uses it, and it can't be copied by matching a price or a coupon.

The same logic works inside Petsmart's own teams: institutional knowledge (like the ops-routing example above) gets captured as a reusable skill instead of staying in one person's head.

---

## The guardrail, one more time

Programmable doesn't mean unlimited. Every skill still runs inside the same Policy Engine from the previous doc — it can only make a rule *stricter*, never looser. So this self-serve power doesn't come at the cost of safety; it's bounded by the same rules everything else follows.
