# The Sandbox — What It Actually Is

Mentioned briefly elsewhere as a fallback for when no existing tool fits. Worth going through properly, since "run some code" sounds vague until you pin down exactly when it's used and what boundary it runs inside.

---

## When it actually gets used

The planner's normal move is to match an intent ("check grooming preferences") to a tool by reading tool descriptions in the registry — the same matching step behind both dynamic planning and the late-bound workflow steps from the `workflows` folder. The sandbox is the fallback for the specific case where **that matching fails** — nothing in the registry covers what's needed, and the request can't just be dropped.

Example: someone asks for something that needs combining several already-fetched pieces of information in a one-off way no tool was built for — say, a quick calculation across a pet's weight history that no `get_pet_weight_trend` tool exists for yet. Rather than failing outright, the planner can generate a small piece of code, on the spot, to work it out.

## The isolation it runs inside

The sandbox runs in a fully isolated container (gVisor) — no ambient network access, no filesystem access beyond what it's explicitly handed, and nothing it does persists once it finishes. It's a scratch space for computation, not a general-purpose shell into the rest of the system.

## Why this is a *narrow* fallback, not a general escape hatch

It exists for genuinely one-off logic — not as a way around building a proper tool. The next doc covers the boundary in more detail: what it can and can't reach while running.
