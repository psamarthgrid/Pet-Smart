"""Validation tests for the per-household Context cache.

The isolation cases here are the point. This cache lives in a process serving
every household at once, so "household B sees household A's pets" is the worst
bug the persistent-service architecture can produce, and it must be provable
rather than argued.

Run from src/:  ./.venv/bin/python -m loop.tests_context_cache
"""

import asyncio

from loop import context_cache
from loop.tool_gate import INVALIDATE_ALL

H1 = "11111111-1111-1111-1111-111111111111"
H2 = "22222222-2222-2222-2222-222222222222"

CTX1 = {"household_id": H1, "pets": [{"profile": {"name": "Bella"}}], "skills": []}
CTX2 = {"household_id": H2, "pets": [{"profile": {"name": "Rex"}}], "skills": []}

checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))


def names(ctx):
    return [p["profile"]["name"] for p in (ctx or {}).get("pets", [])]


# --- basic hit/miss ----------------------------------------------------------

context_cache.clear()
check("cold lookup misses", context_cache.get(H1) is None)
context_cache.put(H1, CTX1)
check("warm lookup hits", names(context_cache.get(H1)) == ["Bella"])

# --- isolation ---------------------------------------------------------------

context_cache.put(H2, CTX2)
check("each household gets its own snapshot", names(context_cache.get(H2)) == ["Rex"])
check("and the first is untouched", names(context_cache.get(H1)) == ["Bella"])
check("an unknown household gets nothing", context_cache.get("99999999-9999-9999-9999-999999999999") is None)

# The aliasing case. Callers hand this straight to RunState.set_context, plan()
# holds it by reference and summarize() reads it again later in the same turn,
# so a shared dict would let one run corrupt what another observes.
got = context_cache.get(H1)
got["pets"].append({"profile": {"name": "INJECTED"}})
got["household_id"] = "tampered"
check("mutating a returned snapshot cannot corrupt the cache", names(context_cache.get(H1)) == ["Bella"])
check("...including scalar fields", context_cache.get(H1)["household_id"] == H1)

# ...and the same on the way in.
source = {"household_id": H2, "pets": [{"profile": {"name": "Rex"}}], "skills": []}
context_cache.put(H2, source)
source["pets"].append({"profile": {"name": "LATER"}})
check("mutating the source after put cannot corrupt the cache", names(context_cache.get(H2)) == ["Rex"])

# --- write invalidation ------------------------------------------------------

context_cache.clear()
context_cache.put(H1, CTX1)
context_cache.put(H2, CTX2)

context_cache.on_write(H1, {"grooming", "booking_history", "loyalty"})
check(
    "a booking does not invalidate context",
    names(context_cache.get(H1)) == ["Bella"],
    "nothing gather_context reads lives in those capabilities",
)

context_cache.on_write(H1, {"pet_profile", "attributes"})
check("a pet_profile write invalidates context", context_cache.get(H1) is None)
check("...and only for that household", names(context_cache.get(H2)) == ["Rex"])

context_cache.put(H1, CTX1)
context_cache.on_write(H1, INVALIDATE_ALL)
check("an unmapped write invalidates context", context_cache.get(H1) is None)

for capability in sorted(context_cache.CONTEXT_CAPABILITIES):
    context_cache.put(H1, CTX1)
    context_cache.on_write(H1, {capability})
    check(f"a {capability} write invalidates context", context_cache.get(H1) is None)

context_cache.put(H1, CTX1)
context_cache.on_write(None, {"pet_profile"})
check(
    "a write with no household drops nothing",
    names(context_cache.get(H1)) == ["Bella"],
    "one untracked caller must not be able to clear every household",
)
context_cache.on_write(H1, None)
check("a read (no dirty set) drops nothing", names(context_cache.get(H1)) == ["Bella"])

# --- TTL ---------------------------------------------------------------------

context_cache.clear()
original_ttl = context_cache.TTL_SECONDS
context_cache.TTL_SECONDS = 0.05
context_cache.put(H1, CTX1)
check("fresh entry is served", names(context_cache.get(H1)) == ["Bella"])


async def _wait():
    await asyncio.sleep(0.1)


asyncio.run(_wait())
check("expired entry is not served", context_cache.get(H1) is None, "TTL covers changes made outside this process")
context_cache.TTL_SECONDS = original_ttl

# --- concurrency -------------------------------------------------------------
# Two households interleaving through the cache the way two turns do in the
# service. Fails loudly if a lookup ever returns the other household's data.


async def _churn(household_id, ctx, expected, rounds=200):
    for _ in range(rounds):
        context_cache.put(household_id, ctx)
        await asyncio.sleep(0)
        got = context_cache.get(household_id)
        if got is not None and names(got) != [expected]:
            return f"{household_id} saw {names(got)}"
        await asyncio.sleep(0)
        context_cache.on_write(household_id, {"pet_profile"})
    return None


async def _race():
    return await asyncio.gather(_churn(H1, CTX1, "Bella"), _churn(H2, CTX2, "Rex"))


context_cache.clear()
leaks = [r for r in asyncio.run(_race()) if r]
check("no cross-household leak under interleaved access", not leaks, str(leaks))

# --- stats -------------------------------------------------------------------

context_cache.clear()
context_cache.get(H1)
context_cache.put(H1, CTX1)
context_cache.get(H1)
context_cache.on_write(H1, {"skills"})
s = context_cache.stats()
check("stats track hits/misses/invalidations", (s["hits"], s["misses"], s["invalidations"]) == (1, 1, 1), s)
check("stats track entries held", s["held"] == 0, s)


def main():
    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))
    print(f"\n{len(checks) - len(failed)}/{len(checks)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
