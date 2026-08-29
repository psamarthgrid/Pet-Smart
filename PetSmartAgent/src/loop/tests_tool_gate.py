"""Validation tests for the tool gate. No services needed — the gate is pure,
synchronous bookkeeping, so everything here runs against it directly.

Run from src/:  ./.venv/bin/python -m loop.tests_tool_gate
"""

from loop.tool_gate import INVALIDATE_ALL, ToolGate, attempt_key, invalidated_by

BELLA = "22222222-2222-2222-2222-222222222222"
MAX = "33333333-3333-3333-3333-333333333333"

# The real capability/risk pairs, read off MCP/app/tools/*.py.
RESERVATIONS = {"tool": "get_pet_boarding_reservations", "risk_class": "read_only", "capability": "booking_history"}
HOLD_SLOT = {"tool": "hold_boarding_slot", "risk_class": "write_financial", "capability": "boarding"}
BOOK_GROOM = {"tool": "book_grooming_appointment", "risk_class": "write_financial", "capability": "grooming"}
ALLERGIES = {"tool": "get_pet_allergies", "risk_class": "read_only", "capability": "pet_profile"}
POINTS = {"tool": "get_treats_points_balance", "risk_class": "read_only", "capability": "loyalty"}
AVAILABILITY = {"tool": "get_grooming_availability", "risk_class": "read_only", "capability": "grooming"}

checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))


def call(gate, spec, args, result=None, failed=False):
    """Ask the gate, then record the outcome exactly as MCPClient does."""
    decision = gate.decide(spec["tool"], args, risk_class=spec["risk_class"], capability=spec["capability"])
    if not decision.allow:
        gate.note_suppressed()
        return decision
    gate.record(
        spec["tool"], args, risk_class=spec["risk_class"], capability=spec["capability"], result=result, failed=failed
    )
    return decision


# --- 1-2: the basic duplicate ------------------------------------------------

gate = ToolGate()
first = call(gate, RESERVATIONS, {"pet_id": BELLA}, result=[{"id": "r1"}, {"id": "r2"}])
check("first read is allowed", first.allow, first.reason)

second = call(gate, RESERVATIONS, {"pet_id": BELLA})
check("identical read is suppressed", not second.allow, second.reason)
check("suppressed read reuses the first result", second.result == [{"id": "r1"}, {"id": "r2"}])

# --- 3: arguments are part of call identity ----------------------------------

other_pet = call(gate, RESERVATIONS, {"pet_id": MAX})
check("same tool, different pet_id is a different call", other_pet.allow, other_pet.reason)

friday = call(gate, AVAILABILITY, {"pet_id": BELLA, "date": "2026-09-04"}, result=["9am"])
saturday = call(gate, AVAILABILITY, {"pet_id": BELLA, "date": "2026-09-05"})
check("same tool, different date is a different call", saturday.allow, saturday.reason)

# --- 4: the scenario this whole gate exists for ------------------------------

gate = ToolGate()
call(gate, RESERVATIONS, {"pet_id": BELLA}, result=[{"id": "r1"}, {"id": "r2"}])
dup = call(gate, RESERVATIONS, {"pet_id": BELLA})
check("read -> repeat read: suppressed", not dup.allow)

booked = call(gate, HOLD_SLOT, {"pet_id": BELLA, "slot_id": "s9"}, result={"reservation_id": "r3"})
check("the booking itself is allowed", booked.allow, booked.reason)

after = call(gate, RESERVATIONS, {"pet_id": BELLA})
check(
    "read -> write -> same read: ALLOWED, not served stale",
    after.allow,
    "boarding write must invalidate booking_history reads",
)

# --- 5: writes are never suppressed ------------------------------------------

again = call(gate, HOLD_SLOT, {"pet_id": BELLA, "slot_id": "s9"}, result={"reservation_id": "r4"})
check("an identical repeated write is still allowed", again.allow, again.reason)

# --- 6: invalidation is scoped, not blanket ----------------------------------

gate = ToolGate()
call(gate, ALLERGIES, {"pet_id": BELLA}, result=["chicken"])
call(gate, BOOK_GROOM, {"pet_id": BELLA, "slot_id": "g1"}, result={"appointment_id": "a1"})
allergies_after = call(gate, ALLERGIES, {"pet_id": BELLA})
check(
    "a grooming write leaves an unrelated pet_profile read cached",
    not allergies_after.allow,
    "grooming must not invalidate pet_profile",
)

# --- 7: money moving invalidates the balance ---------------------------------

gate = ToolGate()
call(gate, POINTS, {"household_id": "h1"}, result={"points": 400})
call(gate, BOOK_GROOM, {"pet_id": BELLA, "slot_id": "g1"}, result={"appointment_id": "a1"})
points_after = call(gate, POINTS, {"household_id": "h1"})
check(
    "a write_financial booking invalidates the loyalty balance",
    points_after.allow,
    "money spent moves the balance regardless of which capability booked it",
)

# --- 8: an unmapped capability fails open ------------------------------------

check("unknown capability invalidates everything", invalidated_by("brand_new_thing", "write_low_risk") == INVALIDATE_ALL)
check("missing capability invalidates everything", invalidated_by(None, "write_low_risk") == INVALIDATE_ALL)

gate = ToolGate()
call(gate, ALLERGIES, {"pet_id": BELLA}, result=["chicken"])
call(gate, POINTS, {"household_id": "h1"}, result={"points": 400})
call(gate, {"tool": "do_new_thing", "risk_class": "write_low_risk", "capability": "brand_new_thing"}, {"x": 1})
check("unmapped write clears an unrelated cached read", call(gate, ALLERGIES, {"pet_id": BELLA}).allow)
check("unmapped write clears every cached read", call(gate, POINTS, {"household_id": "h1"}).allow)

# --- 9: a held mutation changed nothing --------------------------------------

gate = ToolGate()
call(gate, RESERVATIONS, {"pet_id": BELLA}, result=[{"id": "r1"}])
call(gate, HOLD_SLOT, {"pet_id": BELLA, "slot_id": "s9"}, result={"status": "pending_approval", "reason": "over $50"})
held = call(gate, RESERVATIONS, {"pet_id": BELLA})
check(
    "a pending_approval write does not invalidate",
    not held.allow,
    "the gateway held it — nothing changed in the world yet",
)

# A FAILED write does, though — it may have left a partial hold behind.
gate = ToolGate()
call(gate, RESERVATIONS, {"pet_id": BELLA}, result=[{"id": "r1"}])
call(gate, HOLD_SLOT, {"pet_id": BELLA, "slot_id": "s9"}, failed=True)
check("a failed write still invalidates", call(gate, RESERVATIONS, {"pet_id": BELLA}).allow)

# A failed read caches nothing — the next attempt must go out again.
gate = ToolGate()
call(gate, RESERVATIONS, {"pet_id": BELLA}, failed=True)
check("a failed read is not cached", call(gate, RESERVATIONS, {"pet_id": BELLA}).allow)

# --- 10: attempt_key normalization -------------------------------------------

check(
    "empty-valued args are ignored",
    attempt_key("t", {"pet_id": BELLA}) == attempt_key("t", {"pet_id": BELLA, "task_id": None, "note": ""}),
)
check("arg order is irrelevant", attempt_key("t", {"a": 1, "b": 2}) == attempt_key("t", {"b": 2, "a": 1}))
check(
    "a real differing arg is a different call",
    attempt_key("t", {"slot_id": "s1"}) != attempt_key("t", {"slot_id": "s2"}),
)
check("different tools never collide", attempt_key("a", {"x": 1}) != attempt_key("b", {"x": 1}))
check("no tool name has no key", attempt_key(None, {"x": 1}) is None)

# --- stats -------------------------------------------------------------------

gate = ToolGate()
call(gate, RESERVATIONS, {"pet_id": BELLA}, result=[])
call(gate, RESERVATIONS, {"pet_id": BELLA})
call(gate, HOLD_SLOT, {"pet_id": BELLA, "slot_id": "s9"}, result={"reservation_id": "r3"})
stats = gate.stats()
check("stats count real calls only", stats["calls"] == 2, stats)
check("stats count suppressions", stats["suppressed"] == 1, stats)
check("stats count invalidations", stats["invalidated"] == 1, stats)


def main():
    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))
    print(f"\n{len(checks) - len(failed)}/{len(checks)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
