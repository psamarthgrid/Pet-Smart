from datetime import date
from typing import Awaitable, Callable

from app import db

# Populated by each router module at import time via register_executor —
# keeps gateway.py from having to import salon.py/petshotel.py/loyalty.py
# directly (which would risk a circular import, since those modules import
# gateway.py to call gate_financial_action).
_EXECUTORS: dict[str, Callable[[dict], Awaitable[dict]]] = {}


def register_executor(tool_name: str, fn: Callable[[dict], Awaitable[dict]]) -> None:
    """Call once, at module import time, from whichever router owns a
    write_financial tool — fn must perform the actual mutation given the
    tool's input dict, and is what gets called once a pending action is
    approved (see resolve_pending_action below)."""
    _EXECUTORS[tool_name] = fn


class PendingApproval(Exception):
    """Raised by a gated write endpoint when the action needs a human's
    sign-off first — Pet Family Docs/outer-loop/gateway/00 - The Policy
    Engine and Human Approval.md. Caught by app/errors.py's handler, which
    turns this into a 202 response carrying the pending_action_id instead
    of a normal write result. The caller must not have performed the real
    mutation before raising this — see gate_financial_action.
    """

    def __init__(self, pending_action_id: str, reason: str):
        self.pending_action_id = pending_action_id
        self.reason = reason


class PolicyViolation(Exception):
    """Raised for a policy check with no pause-and-ask path — unlike
    PendingApproval, there's no human decision to wait on here (see
    check_vaccination_requirement's own docstring for why a missing/expired
    vaccine is a hard refusal, not an approval request). Defined here
    rather than importing ApiError from app/errors.py for the same reason
    PendingApproval is: app/errors.py already imports FROM this module to
    register its handler, so the reverse import would be circular."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


async def get_risk_class(tool_name: str) -> str:
    row = await db.fetchrow("SELECT risk_class FROM gateway.tool_risk_classes WHERE tool_name = $1", tool_name)
    # Fail closed, not open — Pet Family Docs/outer-loop/gateway/
    # 02 - Risk Class: an undeclared tool is treated as the most-checked
    # category, never silently waved through.
    return row["risk_class"] if row else "write_financial"


async def _check_prohibitions(household_id: str, tool_name: str) -> None:
    """The 'forbid_tool' policy rule's enforcement — the household's own
    absolute prohibition on a tool ('never auto-renew annual passes'), not
    a threshold. Runs for every write_operational and write_financial call
    via gate_action, giving write_operational its first real gating path
    (previously dead — see the plan's Phase 5 note that only the three
    write_financial routes ever called a gate). Pauses rather than hard-
    refuses, same as a threshold crossing: a person who genuinely wants the
    one-off exception isn't trapped, and every gate in this system stays
    uniform. See gateway.policy_rules (ff30597409d4) — a closed rule_type
    whitelist with no 'permit' counterpart, so there is nothing here that
    could ever loosen a gate, only add one.
    """
    row = await db.fetchrow(
        """
        SELECT policy_rule_id, config->>'rule_text' AS rule_text
        FROM gateway.policy_rules
        WHERE household_id = $1 AND rule_type = 'forbid_tool' AND enabled
          AND config->'tool_names' ? $2
        LIMIT 1
        """,
        household_id,
        tool_name,
    )
    if row is None:
        return
    reason = row["rule_text"] or f"Your household has a rule against using {tool_name}"
    pending = await db.fetchrow(
        """
        INSERT INTO gateway.pending_actions (household_id, tool_name, tool_input, amount, currency, reason, triggered_by_policy)
        VALUES ($1, $2, $3, NULL, NULL, $4, $5)
        RETURNING *
        """,
        household_id,
        tool_name,
        {},
        reason,
        str(row["policy_rule_id"]),
    )
    raise PendingApproval(str(pending["pending_action_id"]), reason)


# Tools that destroy a previously-approved commitment. Held for a human every
# time, with no threshold involved — see _require_approval_for_destructive.
_DESTRUCTIVE_TOOLS: dict[str, str] = {
    "cancel_boarding_hold": "cancel a boarding reservation",
    "cancel_grooming_appointment": "cancel a grooming appointment",
}


async def _require_approval_for_destructive(household_id: str, tool_name: str, tool_input: dict) -> None:
    """Always-hold gate for the tools in _DESTRUCTIVE_TOOLS, regardless of
    amount.

    Why this exists as its own path rather than a threshold: these tools have
    no monetary amount at all, so gate_action's threshold branch can never
    reach them — which is exactly how a real incident happened. The household
    said "the trip got cancelled, can you cancel the reservations?" and the
    agent cancelled SIX of Bella's reservations, including ones in November
    and December unrelated to any trip. Every one went through with no human
    confirmation, while *creating* a single one of those same bookings had
    required approval twice for crossing the $50 threshold. Cost was gated;
    destruction was not.

    These were previously listed in _UNGATED_ACKNOWLEDGED as "no amount;
    fully reversible". The second half was wrong: cancelling frees the
    suite/date inventory for someone else (see the cancel routes, which set
    slots back to 'available'), so it cannot be undone by re-running it —
    re-booking may find the slot gone, at a different price, and the
    original notes/preferences are lost.

    Same shape as _check_prohibitions above: insert a pending_actions row
    with a NULL amount and raise, so the existing approve/reject plumbing
    (resolve_pending_action, and the run's own approval pause in
    src/loop/act.py) carries it with no new machinery. triggered_by_policy
    records why the hold happened, since no policy_rules row drove it.
    """
    what = _DESTRUCTIVE_TOOLS.get(tool_name)
    if not what:
        return
    reason = (
        f"Confirm before I {what} — this frees the slot for someone else "
        "and can't be undone by re-running it"
    )
    row = await db.fetchrow(
        """
        INSERT INTO gateway.pending_actions (household_id, tool_name, tool_input, amount, currency, reason, triggered_by_policy)
        VALUES ($1, $2, $3, NULL, NULL, $4, $5)
        RETURNING *
        """,
        household_id,
        tool_name,
        tool_input,
        reason,
        "destructive_action=always_confirm",
    )
    raise PendingApproval(str(row["pending_action_id"]), reason)


async def gate_financial_action(
    *, household_id: str, tool_name: str, tool_input: dict, amount: float, currency: str = "usd"
) -> None:
    """Call BEFORE performing a write_financial action's real mutation —
    Pet Family Docs/outer-loop/gateway/00 and 01. Raises PendingApproval if
    `amount` crosses this household's threshold. Returns normally (does
    nothing) if under threshold, meaning the caller should proceed with the
    mutation. Nothing about this function performs or triggers the actual
    action either way — that's entirely the caller's (under threshold) or
    resolve_pending_action's (after approval) job.

    The threshold is ONLY ever gateway.household_policy's own column — see
    the Policy vs Skill split (MemorySetup/alembic/versions/
    ff30597409d4_..._and_auto_adapt_toggle.py's docstring): a skill can
    never affect this number, because skills don't reach this function at
    all. That is the actual "tighten only, never loosen" guarantee now —
    not a check this function runs, but a source this function never
    consults.
    """
    policy = await db.fetchrow("SELECT * FROM gateway.household_policy WHERE household_id = $1", household_id)
    if currency == "points":
        threshold = float(policy["approval_threshold_points"]) if policy else 500.0
        unit, noun = "", "point redemption"
    else:
        threshold = float(policy["approval_threshold_usd"]) if policy else 50.0
        unit, noun = "$", "charge"

    if float(amount) <= threshold:
        return

    reason = f"{unit}{amount:g} {noun} ({tool_name}) crosses the {unit}{threshold:g} threshold you set"
    row = await db.fetchrow(
        """
        INSERT INTO gateway.pending_actions (household_id, tool_name, tool_input, amount, currency, reason, triggered_by_policy)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        RETURNING *
        """,
        household_id,
        tool_name,
        tool_input,
        amount,
        currency,
        reason,
        f"{'approval_threshold_points' if currency == 'points' else 'approval_threshold_usd'}={threshold:g}",
    )
    raise PendingApproval(str(row["pending_action_id"]), reason)


async def check_vaccination_requirement(*, household_id: str, pet_id: str, tool_name: str) -> None:
    """One of the policy set's five domain rule checkers (see the plan's
    Policy Set table) — proven end-to-end for `hold_boarding_slot` as the
    one fully wired example; require_species_match/forbid_ingredient/
    gate_behavioral_flag/booking_horizon follow the identical shape
    (look up the enabled gateway.policy_rules row for this household+pet,
    check a real column, pause on violation) but are not yet called from
    salon.py/food_orders.py.

    Unlike a threshold or a prohibition, "vaccine missing/expired" is a
    hard refusal, not a pause-for-approval — Pet Family Docs/outer-loop/
    gateway/00's "pause" framing assumes the person might have a real
    reason to want the one-off exception; there's no legitimate exception
    to boarding an unvaccinated pet, so this raises ApiError, not
    PendingApproval, and the caller (the booking route) never reaches its
    own mutation. This is the household's policy — no toggle exists for
    the agent, and none should: there is nothing here for tighten-only to
    even apply to, since there is no less-strict version of "has a
    current rabies vaccine" to loosen into.
    """
    rule = await db.fetchrow(
        """
        SELECT config->>'record_value' AS record_value
        FROM gateway.policy_rules
        WHERE household_id = $1 AND rule_type = 'require_vaccination' AND enabled
          AND (pet_id IS NULL OR pet_id = $2)
        LIMIT 1
        """,
        household_id,
        pet_id,
    )
    if rule is None:
        return  # no such policy for this household — nothing to check

    required_value = rule["record_value"] or "rabies"
    record = await db.fetchrow(
        """
        SELECT expiry_date FROM public.pet_health_records
        WHERE pet_id = $1 AND record_type = 'vaccine' AND value = $2
        ORDER BY record_date DESC LIMIT 1
        """,
        pet_id,
        required_value,
    )
    if record is None or record["expiry_date"] is None or record["expiry_date"] < date.today():
        raise PolicyViolation(
            f"{tool_name} requires a current {required_value} vaccine on file for this pet, "
            f"per your household's own policy — none found, or it's expired."
        )


async def gate_action(
    *, household_id: str, tool_name: str, tool_input: dict, amount: float | None = None, currency: str = "usd"
) -> None:
    """The generic Policy/Approval check — Pet Family Docs/outer-loop/
    gateway/01, step 2. Unlike gate_financial_action (which this now wraps
    rather than replaces — the three original call sites keep working
    unchanged), the CALLER no longer decides whether a check is needed;
    this reads the tool's own risk_class and decides, so a new
    write_operational/write_financial route can't ship silently ungated by
    forgetting to call the right function. Step 1 (identity) is not here
    and never conditional — it already ran, as the Depends() in
    app/auth.py, before this route's handler body even started.
    """
    risk = await get_risk_class(tool_name)
    if risk in ("read_only", "write_low_risk"):
        return  # doc 02: nothing to threshold-check on these

    await _check_prohibitions(household_id, tool_name)
    # Before the amount logic, deliberately: these tools have no amount, so
    # anything downstream of here can never hold them.
    await _require_approval_for_destructive(household_id, tool_name, tool_input)

    if risk == "write_financial":
        if amount is None:
            # Fail loudly, not silently ungated — a write_financial route
            # that forgot to compute its amount is exactly the class of bug
            # this dispatcher exists to make impossible to ship unnoticed.
            raise RuntimeError(f"{tool_name} is write_financial but gate_action was called with amount=None")
        await gate_financial_action(household_id=household_id, tool_name=tool_name, tool_input=tool_input, amount=amount, currency=currency)
    elif amount is not None:
        # write_operational with a computable amount (e.g. a future route
        # that prices something without being a charge outright) still gets
        # the same threshold check write_financial gets.
        await gate_financial_action(household_id=household_id, tool_name=tool_name, tool_input=tool_input, amount=amount, currency=currency)


# Tools that are write_operational/write_financial but deliberately have no
# amount and no computed gate beyond _check_prohibitions above — named here,
# with the reason, so assert_gate_coverage() can tell "known and accepted"
# apart from "someone forgot to gate this." Per GATEWAY.md's own "where this
# diverges" note: the docs' $86 expedite_autoship_order example has no
# monetary amount at all in this schema (it only moves a ship date).
_UNGATED_ACKNOWLEDGED = {
    "expedite_autoship_order": "no monetary amount exists in this schema — see GATEWAY.md 'Where this diverges'",
    "pause_autoship_subscription": "no amount; genuinely reversible — resume_autoship_subscription restores it exactly",
    "reschedule_grooming_appointment": "no amount; moves a booking rather than destroying it",
    # cancel_boarding_hold and cancel_grooming_appointment used to live here
    # with the reason "no amount; fully reversible". They are now gated
    # unconditionally via _DESTRUCTIVE_TOOLS: cancelling releases the
    # suite/slot to someone else, so re-running it does not restore the
    # booking. See _require_approval_for_destructive for the incident.
}


async def assert_gate_coverage() -> None:
    """Called from APIs/app/main.py's lifespan, once, at startup. Every
    write_operational/write_financial tool must either have a registered
    executor (meaning some route actually calls gate_action/
    gate_financial_action for it) or an entry in _UNGATED_ACKNOWLEDGED —
    anything else fails the API's own startup, by name, rather than
    shipping a silently ungated tool. Converts what was previously an
    invisible gap (nothing enforced this; GATEWAY.md just described it as
    'not built in this pass') into a boot-time guarantee.
    """
    rows = await db.fetch(
        "SELECT tool_name FROM gateway.tool_risk_classes WHERE risk_class IN ('write_operational', 'write_financial')"
    )
    missing = [r["tool_name"] for r in rows if r["tool_name"] not in _EXECUTORS and r["tool_name"] not in _UNGATED_ACKNOWLEDGED]
    if missing:
        raise RuntimeError(
            f"Gateable tools with no gate and no _UNGATED_ACKNOWLEDGED entry: {missing} — "
            "either register an executor for them or add them to gateway._UNGATED_ACKNOWLEDGED with a reason."
        )


def _executor_error_text(err: Exception) -> str:
    """The reason, in the words the route wrote — not a Python repr.

    ApiError carries (status_code, message) and stringifies to the tuple
    "(409, 'Suite is not available for the full requested date range')". This
    text ends up on the task as evidence and, through summarize, in front of
    the household, so it should read as the sentence someone wrote rather than
    as an exception dump.
    """
    message = getattr(err, "message", None)
    return str(message) if message else str(err)


async def resolve_pending_action(pending_action_id: str, *, approve: bool, resolved_by: str) -> dict:
    """The other half of the pause: on approval, actually performs the
    mutation that was held back, using whichever executor the owning router
    registered for this tool_name. On rejection, just marks it resolved —
    'no charge fires, no booking confirms' unless this path is the one that
    runs it, per doc 00."""
    action = await db.fetchrow(
        "SELECT * FROM gateway.pending_actions WHERE pending_action_id = $1 AND status = 'pending'", pending_action_id
    )
    if not action:
        return None

    if not approve:
        return await db.fetchrow(
            """
            UPDATE gateway.pending_actions SET status = 'rejected', resolved_at = now(), resolved_by = $1
            WHERE pending_action_id = $2
            RETURNING *
            """,
            resolved_by,
            pending_action_id,
        )

    executor = _EXECUTORS.get(action["tool_name"])
    if not executor:
        raise RuntimeError(f"No executor registered for tool_name={action['tool_name']!r} — see register_executor")

    try:
        result = await executor(action["tool_input"])
    except Exception as err:  # noqa: BLE001 — a refused mutation is an outcome, not a crash
        # The human approved, but the world would not take it — the suite got
        # booked while the action sat waiting, the slot expired, the card was
        # declined. That is a normal business outcome and it must come back as
        # DATA, not as an exception.
        #
        # It used to raise straight through the resolve route into the agent,
        # where nothing caught it, so run_from_token/service's last-resort
        # crash net turned it into the household-facing sentence
        # "Something went wrong while working on this: POST
        # /gateway/pending-actions/{id}/resolve failed (409): Suite is not
        # available for the full requested date range." Observed live. Worse,
        # this row stayed 'pending' forever because the UPDATE below never
        # ran, so the run was dead while its approval was still open and there
        # was nothing left to retry.
        #
        # 'failed' is terminal, like 'approved'/'rejected': the only status
        # matched positively anywhere is 'pending', so this cannot be resolved
        # twice. The error travels in `result` because that is the field the
        # agent already copies onto the task as evidence (see src/turns.py and
        # GATEWAY.md "Evidence staleness") — so the loop sees a failed action
        # with a reason and can plan around it, exactly as it would for any
        # tool call that failed on the first attempt.
        return await db.fetchrow(
            """
            UPDATE gateway.pending_actions
            SET status = 'failed', resolved_at = now(), resolved_by = $1, result = $2
            WHERE pending_action_id = $3
            RETURNING *
            """,
            resolved_by,
            {"error": _executor_error_text(err)},
            pending_action_id,
        )

    return await db.fetchrow(
        """
        UPDATE gateway.pending_actions
        SET status = 'approved', resolved_at = now(), resolved_by = $1, result = $2
        WHERE pending_action_id = $3
        RETURNING *
        """,
        resolved_by,
        result,
        pending_action_id,
    )
