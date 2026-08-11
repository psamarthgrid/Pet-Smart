# The Outer Loop — Identity, Observability, Replay and Rollback

Three pieces that go together: **who's allowed to see what**, and **what gets recorded once they act**.

---

## Identity & fine-grained authorization

Every single action runs *as the specific person who asked* — never with broader access. In practice, that means:

- A pet parent's session can only ever see their own household's pets, orders, and payment methods
- An internal employee's session can only do what their specific role allows — broader tool access, but tighter policy, and still never another customer's data

This is enforced at the data layer, not just assumed — it's the same idea from the memory docs where BigQuery/Bigtable lookups are scoped so one household's information can never leak into another's session, even by accident.

**One rule, same for everyone:** it doesn't matter if the session belongs to a customer on the app or a merchandiser at a terminal — isolation is decided by *who this is*, not by *which app they're using*.

---

## Observability — logging every action individually

Here's the detail that matters most: the system doesn't just log "a conversation happened." It logs **each tool call on its own** — the food reorder, the boarding hold, the vaccine pull, each as a separate entry.

---

## Rollback — undoing one thing, not everything

Because each action is logged separately, any **single** action can be undone later without unwinding the whole conversation. If the boarding hold turns out to be wrong, it gets reversed on its own — the food reorder and the vaccine pull stay untouched.

---

## Replay — understanding what happened, after the fact

The same per-action log doubles as a way to look back and reconstruct exactly what the agent did and why — which ties back to the "evidence & grounding" idea from the inner-loop docs. Every answer the agent gave should trace back to something real it actually did, and that trail is what gets replayed when someone needs to check.

---

## Why this combination matters

Identity decides *what's visible*. Observability decides *what gets remembered*. Rollback decides *what can be undone*. Together, they're what makes "the agent can act on real systems" survivable — because nothing it does is invisible, unscoped, or permanent-by-accident.
