"""The gate every tool call passes through before it reaches the MCP server.

Three outcomes, decided per call:

- a call this entry hasn't made before   -> allow
- an identical call already made         -> suppress, reuse the first result
- an identical call, but something has
  changed since that could alter it      -> allow

The third case is the whole point, and it's what the guard this replaces
(act._prior_read_only_result) got wrong: it reused a read forever once cached,
so booking a reservation and then re-reading reservations served the stale
pre-booking list, and the run summarized from a world-state that predated its
own booking.

Only read_only calls are ever suppressed. Suppressing a repeated write could
silently drop a mutation the household actually asked for; a repeated read is
pure waste.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


def attempt_key(tool_name: str | None, tool_input: dict | None) -> tuple | None:
    """A tool call's identity, independent of how Plan worded the task around
    it. None for a no-tool task — those are compared on description only (see
    orchestrator._all_already_attempted), since there's no call here to key on.

    Empty-valued keys are dropped before hashing so a task_id/pet_id filled
    in one attempt and omitted (or explicitly null) in another still counts
    as the same attempt. This intentionally does NOT catch two attempts that
    differ in a real, non-empty argument (a different guessed slot_id, say)
    — that's arguably new information, not a repeat, and this key is meant
    to be conservative about what it calls a duplicate.

    Lives here rather than in act.py because both this module's suppression
    and orchestrator's retry-detection key calls the same way, and this is the
    lower of the two in the import graph — mcp_client can reach it without
    importing the loop package.
    """
    if not tool_name:
        return None
    normalized = {k: v for k, v in (tool_input or {}).items() if v not in (None, "")}
    return (tool_name, json.dumps(normalized, sort_keys=True, default=str))


# Which cached reads a successful write makes untrustworthy, keyed by the
# WRITING tool's capability. A capability always invalidates itself; the extra
# entries are the cross-capability edges, and they are load-bearing rather than
# speculative — hold_boarding_slot is capability `boarding` while
# get_pet_boarding_reservations is capability `booking_history`, so
# same-capability-only invalidation would miss the single most obvious case
# this gate exists for.
#
# `loyalty` hangs off every capability that can charge or earn, because points
# balance and money spent move on any booking, not just an explicit redeem.
_INVALIDATES: dict[str, set[str]] = {
    "grooming": {"grooming", "booking_history", "loyalty"},
    "boarding": {"boarding", "booking_history", "loyalty"},
    "subscriptions": {"subscriptions", "food_orders", "loyalty"},
    "loyalty": {"loyalty"},
    "pet_profile": {"pet_profile", "attributes"},
    "attributes": {"attributes", "pet_profile"},
    "preferences": {"preferences"},
    "memory": {"memory"},
    "skills": {"skills"},
}

# Sentinel meaning "clear everything", used when a write's capability isn't in
# the map above. Fail open: a tool added tomorrow, or one whose meta never got
# filled in, costs a redundant read rather than serving a stale answer.
INVALIDATE_ALL = "*"


def is_write(risk_class: str | None) -> bool:
    """Anything not confirmed read_only is treated as a write. A tool whose
    risk class we can't confirm must never have its result reused — same
    fail-closed reasoning as gateway.get_risk_class defaulting an unknown tool
    to write_financial."""
    return risk_class != "read_only"


def invalidated_by(capability: str | None, risk_class: str | None) -> set[str] | str:
    """The capabilities whose cached reads this write invalidates, or
    INVALIDATE_ALL."""
    if capability not in _INVALIDATES:
        return INVALIDATE_ALL
    dirty = set(_INVALIDATES[capability])
    if risk_class == "write_financial":
        # Money moved. Whatever else this booked, the balance is now stale.
        dirty.add("loyalty")
    return dirty


def is_pending_approval(result) -> bool:
    """The gateway held the mutation instead of performing it (see
    APIs/app/gateway.py's PendingApproval). Nothing changed in the world yet,
    so this must not invalidate anything."""
    return isinstance(result, dict) and result.get("status") == "pending_approval"


@dataclass
class GateDecision:
    allow: bool
    reason: str
    result: object = None
    # Which earlier call (0-based, in call order) this reuses. None when allowed.
    source: int | None = None


@dataclass
class _Entry:
    capability: str | None
    index: int
    result: object


@dataclass
class ToolGate:
    """One entry's worth of call history.

    Deliberately scoped to a single MCPClient lifetime — one `async with
    MCPClient(...)` block, i.e. one run()/continue_run()/resume() entry — not
    to the whole run. A new household message re-reads the world from scratch,
    because between turns the household may have changed something outside the
    agent entirely. _all_already_attempted's docstring in orchestrator.py
    records a real bug caused by treating a prior turn's work as still current.
    All the measured waste (the same service list fetched three times) happens
    within one turn, so this keeps the win and drops the staleness risk.

    That scoping also handles approvals for free: the mutation held by the
    gateway is performed server-side in resolve_pending_action, and the run
    picks back up through orchestrator.resume(), which builds a fresh client
    with an empty gate.
    """

    _reads: dict[tuple, _Entry] = field(default_factory=dict)
    calls: int = 0
    suppressed: int = 0
    invalidated: int = 0

    def decide(self, tool_name: str, args: dict | None, *, risk_class: str | None, capability: str | None) -> GateDecision:
        if is_write(risk_class):
            return GateDecision(True, f"write ({risk_class or 'unknown risk class'}) — never suppressed")

        key = attempt_key(tool_name, args)
        if key is None:
            return GateDecision(True, "no tool name to key on")

        hit = self._reads.get(key)
        if hit is None:
            return GateDecision(True, "first call with these arguments this entry")

        return GateDecision(
            False,
            "identical read already made this entry, with no change since that could affect it",
            result=hit.result,
            source=hit.index,
        )

    def record(
        self,
        tool_name: str,
        args: dict | None,
        *,
        risk_class: str | None,
        capability: str | None,
        result: object = None,
        failed: bool = False,
    ) -> set[str] | str | None:
        """Note that a call actually happened. Returns what it invalidated (for
        logging), or None.

        A failed write still invalidates. A booking that raised may have left a
        partial hold behind, and a redundant read costs far less than a wrong
        one. A failed read records nothing — there's no result worth reusing.
        """
        self.calls += 1
        key = attempt_key(tool_name, args)
        if key is None:
            return None

        if not is_write(risk_class):
            if not failed:
                self._reads[key] = _Entry(capability=capability, index=self.calls - 1, result=result)
            return None

        if not failed and is_pending_approval(result):
            return None  # held, not performed — the world is unchanged

        dirty = invalidated_by(capability, risk_class)
        cleared = [k for k, e in self._reads.items() if dirty == INVALIDATE_ALL or e.capability in dirty]
        for k in cleared:
            del self._reads[k]
        self.invalidated += len(cleared)
        return dirty

    def note_suppressed(self) -> None:
        self.suppressed += 1

    def stats(self) -> dict:
        return {"calls": self.calls, "suppressed": self.suppressed, "invalidated": self.invalidated}
