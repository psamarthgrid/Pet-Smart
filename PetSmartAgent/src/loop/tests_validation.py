"""Validation tests for the Observer / Completion Validator split.

The load-bearing case is `same value, opposite verdicts`: a reservation_id that
came back from a read-only lookup must not be citable, while the identical
value produced by a booking must be. That distinction is the entire reason this
split exists — `get_pet_boarding_reservations` returns ids indistinguishable
from a booking's, so a check keyed on the id rather than on the producing task
would pass the exact run it was built to catch.

Run from src/:  ./.venv/bin/python -m loop.tests_validation
"""

from loop.llm_json import _normalize_task, normalize_validation
from loop.observer import changed_world, changes_made, digest_result, observe
from loop.triage import looks_action_shaped
from state.models import GoalState, RunState, TaskState

BELLA = "22222222-2222-2222-2222-222222222222"
RES_ID = "aaaaaaaa-1111-2222-3333-444444444444"

RISKS = {
    "get_pet_boarding_reservations": "read_only",
    "get_grooming_availability": "read_only",
    "hold_boarding_slot": "write_financial",
    "add_pet_allergy": "write_low_risk",
    "pause_autoship_subscription": "write_operational",
}

checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))


def task(tid, tool, status="done", result=None, goal_id="g1", expected=None):
    return TaskState(
        task_id=tid,
        run_id="r1",
        description=f"task {tid}",
        tool_name=tool,
        status=status,
        result=result,
        goal_id=goal_id,
        expected_outcome=expected,
    )


def fake_run(tasks, goal_texts=("Book Bella a boarding stay for Sept 4",)):
    run = RunState.__new__(RunState)
    run.run_id = "r1"
    run.tasks = list(tasks)
    run.goals = [
        GoalState(goal_id=f"g{i+1}", run_id="r1", text=t, status="open") for i, t in enumerate(goal_texts)
    ]
    run.approvals = []
    run.questions = []
    run.context = {}
    return run


# --- Observer: changed_world ------------------------------------------------

read = task("t1", "get_pet_boarding_reservations", result=[{"reservation_id": RES_ID, "status": "reserved"}])
write = task("t2", "hold_boarding_slot", result={"reservation_id": RES_ID, "check_in_date": "2026-09-04"})

check("a read_only done task did not change the world", not changed_world(read, RISKS))
check("a write_financial done task did change the world", changed_world(write, RISKS))
check("a failed write did not change the world", not changed_world(task("t3", "hold_boarding_slot", status="failed"), RISKS))
check("a skipped write did not change the world", not changed_world(task("t4", "hold_boarding_slot", status="skipped"), RISKS))
check(
    "an unknown tool is treated as read_only",
    not changed_world(task("t5", "brand_new_tool"), {}),
    "changed_world must never be asserted without a registry entry",
)

held = task("t6", "hold_boarding_slot", result={"status": "pending_approval", "pending_action_id": "p1"})
check("a held mutation did NOT change the world", not changed_world(held, RISKS), "the executor never ran")

# --- Observer: evidence -----------------------------------------------------

ex = observe([read, write], RISKS)
by_tool = {(e.tool, e.field): e for e in ex.evidence.values()}
check("both tasks produced evidence", len(ex.evidence) == 2, list(ex.evidence))
check("the read's id is recorded", ("get_pet_boarding_reservations", "reservation_id") in by_tool)
check("the write's id is recorded", ("hold_boarding_slot", "reservation_id") in by_tool)
check(
    "identifiers are kept whole",
    all(e.value == RES_ID for e in ex.evidence.values()),
    "half a UUID is worse than none",
)

citable = ex.citable_refs()
read_ref = by_tool[("get_pet_boarding_reservations", "reservation_id")].ref
write_ref = by_tool[("hold_boarding_slot", "reservation_id")].ref
check("the read's identifier is NOT citable", read_ref not in citable)
check("the write's identifier IS citable", write_ref in citable)

held_ex = observe([held], RISKS)
check("a held write produces nothing citable", not held_ex.citable_refs())
check("...and is flagged held_for_approval", held_ex.observations[0].held_for_approval)

blank = observe([task("t7", "add_pet_allergy", result={})], RISKS)
check(
    "a write with no identifiers and an empty result is unverifiable",
    blank.observations[0].unverifiable,
    "code names the gap rather than inventing evidence",
)

check("errors are carried", observe([task("t8", "hold_boarding_slot", status="failed", result={"error": "409 no slots"})], RISKS).observations[0].error == "409 no slots")
check(
    "side_effects names only other changed tasks in the batch",
    observe([read, write], RISKS).observations[0].side_effects == ["hold_boarding_slot"],
)
check("an empty result reads as words, not brackets", digest_result([]) == "returned nothing (empty result)")

# --- THE regression: same value, opposite verdicts --------------------------

run = fake_run([read, write])
reply = {"task_complete": True, "evidence_refs": [read_ref], "rationale": "the reservation exists"}
out = normalize_validation(reply, ex, {"g1"}, require_change=True)
check(
    "citing a READ's reservation_id cannot complete a task",
    not out["task_complete"],
    "this is the 20-lookups-reported-as-done failure",
)

reply = {"task_complete": True, "evidence_refs": [write_ref], "rationale": "the reservation was created"}
out = normalize_validation(reply, ex, {"g1"}, require_change=True)
check("citing the WRITE's identical reservation_id does complete it", out["task_complete"])

# --- the read-shaped ask: citations must NOT be demanded --------------------
# Measured live before this was conditional: applying the citation rule to
# every ask made completion unreachable for questions, because a read-only run
# has nothing with changed_world=True by construction. A run answered "show me
# Bella's reservations" correctly and then reported the ask as unfinished.

read_only_ex = observe([read], RISKS)
check(
    "a read-shaped ask completes on read-only work",
    normalize_validation({"task_complete": True, "evidence_refs": []}, read_only_ex, {"g1"}, require_change=False)[
        "task_complete"
    ],
)
check(
    "...even citing a read-only identifier",
    normalize_validation(
        {"task_complete": True, "evidence_refs": [read_ref]}, ex, {"g1"}, require_change=False
    )["task_complete"],
)
check(
    "...and even when the lookup legitimately returned nothing",
    normalize_validation({"task_complete": True, "evidence_refs": []}, observe([task("t10", "get_pet_medications", result=[])], RISKS), {"g1"}, require_change=False)["task_complete"],
    "'Bella has no medications on file' answers the question",
)
check(
    "the SAME reply is refused when the ask was action-shaped",
    not normalize_validation({"task_complete": True, "evidence_refs": []}, read_only_ex, {"g1"}, require_change=True)[
        "task_complete"
    ],
    "the rule turns on what the household asked for, nothing else",
)

# --- cumulative evidence: the approval-path false negative ------------------
# Measured live. A booking held for approval is performed by the gateway and
# flipped to `done` by resume(), so on the next pass it is in no batch. With
# the Observer seeing only the current batch, the Validator was shown no
# reservation and said "the hold action returned empty and did not change the
# world" — reporting a booking that had actually happened as unfinished.

later_batch = [task("t20", "get_pet_boarding_reservations", result=[])]
without = observe(later_batch, RISKS)
check(
    "batch-only evidence loses the earlier booking",
    not without.citable_refs(),
    "this is the false negative, reproduced",
)
withprior = observe(later_batch, RISKS, earlier=[write])
check("carrying earlier work restores it", bool(withprior.citable_refs()))
check(
    "the restored booking is citable",
    normalize_validation(
        {"task_complete": True, "evidence_refs": [sorted(withprior.citable_refs())[0]]},
        withprior,
        {"g1"},
        require_change=True,
    )["task_complete"],
)
check(
    "earlier work is labelled as such, not passed off as fresh",
    any(o.from_earlier_batch for o in withprior.observations),
)
check(
    "a task already in the batch is not duplicated",
    len(observe([write], RISKS, earlier=[write]).observations) == 1,
)

# --- normalize_validation: the rest -----------------------------------------

check(
    "task_complete with no citations is downgraded",
    not normalize_validation({"task_complete": True, "evidence_refs": []}, ex, {"g1"}, require_change=True)["task_complete"],
)
check(
    "a ref naming no evidence is downgraded, not crashed",
    not normalize_validation({"task_complete": True, "evidence_refs": ["E99"]}, ex, {"g1"}, require_change=True)["task_complete"],
)
check(
    "unresolvable refs are dropped from the output",
    normalize_validation({"task_complete": True, "evidence_refs": [write_ref, "E99"]}, ex, {"g1"}, require_change=True)["evidence_refs"] == [write_ref],
)
check(
    "a garbage reply degrades instead of raising",
    normalize_validation("not a dict", ex, {"g1"})["task_complete"] is False,
)
check(
    "strict=False bypasses citation enforcement (the kill switch)",
    normalize_validation({"task_complete": True, "evidence_refs": [read_ref]}, ex, {"g1"}, require_change=True, strict=False)["task_complete"],
)

# Wording cannot affect the outcome — rationale is never read by the check.
base = {"task_complete": True, "evidence_refs": [write_ref]}
verdicts = {
    normalize_validation({**base, "rationale": r}, ex, {"g1"}, require_change=True)["task_complete"]
    for r in ["", "the booking landed", "RESERVATION CREATED!!", "hold_boarding_slot returned nothing useful"]
}
check("rationale wording never changes the verdict", verdicts == {True}, str(verdicts))

check(
    "missing is carried through for the planner",
    normalize_validation({"task_complete": False, "missing": ["book the Sept 4 stay"]}, ex, {"g1"})["missing"]
    == ["book the Sept 4 stay"],
)
check(
    "goal_updates still refuse an uncited supersede",
    normalize_validation(
        {"task_complete": False, "goal_updates": [{"goal_id": "g1", "status": "superseded", "reason": ""}]}, ex, {"g1"}
    )["goal_updates"]
    == [],
)
check(
    "goal_updates still accept a cited supersede",
    len(
        normalize_validation(
            {"task_complete": False, "goal_updates": [{"goal_id": "g1", "status": "superseded", "reason": "trip got cancelled"}]},
            ex,
            {"g1"},
        )["goal_updates"]
    )
    == 1,
)

# --- a refused mutation is an outcome, not a completion ---------------------
# Observed live: the household approved a $225 boarding hold, the suite had
# been taken in the meantime, and the executor's 409 escaped into the crash net
# as "Something went wrong while working on this: POST /gateway/... failed
# (409): Suite is not available for the full requested date range."

refused = task("t30", "hold_boarding_slot", status="failed", result={"error": "Suite is not available for the full requested date range"})
refused_ex = observe([refused], RISKS)
check("an approved-then-refused booking did not change the world", not changed_world(refused, RISKS))
check("...so it produces nothing citable", not refused_ex.citable_refs())
check("...and its reason is carried as evidence", "Suite is not available" in (refused_ex.observations[0].error or ""))
check(
    "...so completion cannot be claimed for it",
    not normalize_validation({"task_complete": True, "evidence_refs": []}, refused_ex, {"g1"}, require_change=True)[
        "task_complete"
    ],
)
check(
    "a refused booking leaves the goal with zero changes",
    changes_made(fake_run([refused], goal_texts=("Book Bella a boarding stay",)), "g1", RISKS) == 0,
)

# --- The action-shape rule --------------------------------------------------

check("'get us ready for the trip' is action-shaped", looks_action_shaped("Get Bella and Max ready for our trip next week"))
check("'book a grooming appointment' is action-shaped", looks_action_shaped("Book Bella a grooming appointment for Friday"))
check("'cancel the reservations' is action-shaped", looks_action_shaped("The trip got cancelled, cancel the reservations"))
check("a question is not action-shaped", not looks_action_shaped("What allergies does Bella have?"))
check(
    "'show me her reservations' is not action-shaped",
    not looks_action_shaped("show me all her reservations"),
    "a false positive here reports finished work as unfinished",
)
check("'get me Bella's allergies' is not action-shaped", not looks_action_shaped("get me Bella's allergies"))
check("empty text is not action-shaped", not looks_action_shaped(""))

lookups_only = fake_run([read], goal_texts=("Get Bella ready for our trip next week",))
check(
    "an action-shaped ask with only lookups has zero changes",
    changes_made(lookups_only, "g1", RISKS) == 0,
)
booked = fake_run([read, write], goal_texts=("Get Bella ready for our trip next week",))
check("...and one with a booking has one", changes_made(booked, "g1", RISKS) == 1)

# --- expected_outcome plumbing ----------------------------------------------

check(
    "expected_outcome survives task normalization",
    _normalize_task({"description": "Hold Day Camp", "tool_name": "hold_boarding_slot", "expected_outcome": "a reservation exists for Sept 4"})[
        "expected_outcome"
    ]
    == "a reservation exists for Sept 4",
)
check(
    "a task without expected_outcome still normalizes",
    _normalize_task({"description": "Hold Day Camp", "tool_name": "hold_boarding_slot"})["expected_outcome"] is None,
)
check(
    "a blank expected_outcome degrades to None",
    _normalize_task({"description": "x", "tool_name": "t", "expected_outcome": "   "})["expected_outcome"] is None,
)
check(
    "the Observer surfaces the planner's intent as a claim, not a fact",
    observe([task("t9", "hold_boarding_slot", result={"reservation_id": RES_ID}, expected="a reservation exists")], RISKS)
    .observations[0]
    .as_dict()["planner_expected"]
    == "a reservation exists",
)


def main():
    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))
    print(f"\n{len(checks) - len(failed)}/{len(checks)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
