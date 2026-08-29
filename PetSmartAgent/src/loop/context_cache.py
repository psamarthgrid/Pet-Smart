"""Per-household cache for the Context stage.

gather_context fires 12 tool calls for a two-pet household (17 for three)
before the first LLM call of a run, and it is on the critical path. Under the
old one-container-per-message model there was nothing to cache into; the
long-running service (service.py) makes the second run for a household able to
skip that entirely.

## What it is keyed by, and why that matters more than the speed

household_id, always. This process serves every household at once, so a cache
that could return one household's pets to another is the single worst bug this
whole architecture can have. Two rules make that structural rather than
careful:

  - Entries are keyed by household_id and looked up by nothing else.
  - `get` returns a DEEP COPY. Callers hand the result straight to
    RunState.set_context, plan() receives it by reference, and summarize()
    reads it again later in the same turn — so a shared dict could be mutated
    by one run and observed by another. Copying costs microseconds against the
    12 round trips it replaces.

## Staleness

Two independent limits, because they fail differently:

  - A TTL, for changes this process cannot see at all — the household editing
    a pet in another app, an associate updating records in store.
  - Write invalidation, for changes the agent itself makes. Driven by the same
    capability map the tool gate already uses (loop/tool_gate.py) so there is
    ONE staleness model in this codebase rather than two that can disagree.

Both are needed. Write invalidation alone would happily serve a week-old
snapshot to a household that only ever reads; a TTL alone would let a run book
a grooming appointment and then plan against context that predates it.
"""

import sys
import time
from copy import deepcopy

from loop.tool_gate import INVALIDATE_ALL

# Which capabilities gather_context's own reads come from — get_household_pets
# (household), list_skills (skills), and PET_CONTEXT_TOOLS, which spans
# pet_profile, preferences, subscriptions and attributes. A write is only
# interesting here if it dirties one of these; booking a grooming appointment
# changes nothing this snapshot contains.
CONTEXT_CAPABILITIES = frozenset(
    {"household", "skills", "pet_profile", "preferences", "subscriptions", "attributes"}
)

# Deliberately short. The win being bought is a household's NEXT run, usually
# seconds to minutes later in the same conversation; nothing here needs to
# survive longer than that, and a short ceiling bounds how wrong an
# externally-changed snapshot can be without anyone noticing.
TTL_SECONDS = 60.0

_entries: dict[str, tuple[float, dict]] = {}
hits = 0
misses = 0
invalidations = 0


def get(household_id: str) -> dict | None:
    global hits, misses
    entry = _entries.get(household_id)
    if entry is None:
        misses += 1
        return None
    stored_at, context = entry
    if time.monotonic() - stored_at > TTL_SECONDS:
        del _entries[household_id]
        misses += 1
        return None
    hits += 1
    # Deep copy — see the module docstring. Never hand out the stored object.
    return deepcopy(context)


def put(household_id: str, context: dict) -> None:
    # Copy on the way in as well: the caller keeps using its own reference and
    # would otherwise be mutating what the next run reads.
    _entries[household_id] = (time.monotonic(), deepcopy(context))


def invalidate(household_id: str, reason: str = "") -> None:
    global invalidations
    if _entries.pop(household_id, None) is not None:
        invalidations += 1
        print(f"[context-cache] dropped {household_id}{f' ({reason})' if reason else ''}", file=sys.stderr)


def on_write(household_id: str | None, dirty) -> None:
    """Called by MCPClient after a write it recorded. `dirty` is whatever
    tool_gate.record returned — a set of capabilities, or INVALIDATE_ALL.

    A missing household_id drops nothing rather than dropping everything: an
    MCPClient built without one (cli.py, a test) has no way to say whose
    context changed, and clearing every household's entry on its behalf would
    make one untracked caller a cache-wide denial of service.
    """
    if not dirty or household_id is None:
        return
    if dirty == INVALIDATE_ALL or (set(dirty) & CONTEXT_CAPABILITIES):
        invalidate(household_id, "write")


def stats() -> dict:
    return {"hits": hits, "misses": misses, "invalidations": invalidations, "held": len(_entries)}


def clear() -> None:
    """Tests only."""
    global hits, misses, invalidations
    _entries.clear()
    hits = misses = invalidations = 0
