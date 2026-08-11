# The Sandbox — What It Can and Cannot Touch

The single most important thing to get right about the sandbox: **it is not a backdoor around the outer loop.** Isolation cuts both ways — it protects the rest of the system from the sandbox, but it also means the sandbox has no more power than any other piece of code calling tools normally.

---

## What it can do

- Run computation or logic over data it's already been handed (math, string parsing, combining a few already-fetched facts in a new way)
- Call the *same* tools any normal Act step would call — through the *same* Tool Gateway, with the *same* checks

## What it cannot do

- **Cannot reach a real system directly.** If sandboxed code needs Bella's allergy data, it still has to call `get_pet_allergies` through the gateway — it can't reach into BigQuery or Bigtable on its own. The sandbox has no special access; it has to ask, like everything else.
- **Cannot skip the identity check.** Every tool call it makes still runs as the specific person whose session triggered it — no exceptions, same as the rule from `outer-loop/gateway/03`.
- **Cannot skip the policy/approval gate.** If code running in the sandbox ends up calling `expedite_autoship_order`, that call still gets checked against the spending threshold like any other. Running inside a sandbox doesn't make an action any less real.
- **Cannot make arbitrary outbound network calls.** No reaching out to anything not explicitly provided.

## Why this matters

If the sandbox *could* bypass the gateway, it would quietly undo everything the outer loop is built to guarantee — one loophole would be enough. Keeping it strictly inside the same tool-calling path means the sandbox only ever expands *what kind of logic* the agent can run, never *what it's allowed to actually do* to a real system.
