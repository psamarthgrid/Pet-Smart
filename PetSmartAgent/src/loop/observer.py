"""Observer stage — what actually changed in the world.

Pure code. No model call, no prompt, nothing inferred. Every field below comes
from either the tool registry (`risk_class`) or a literal field of a real tool
result, which is what makes this stage incapable of flattering the planner that
produced the work.

That matters because the thing it replaces could. The old single `observe()`
call both narrated what happened and ruled on whether the household's request
was satisfied, using the planner's own task descriptions as its material — and
it was measured getting that exactly wrong: asked to "get us ready for the trip
next week" it performed 20 lookups, booked nothing, and returned
`satisfied: true` with the note "boarding availability was confirmed". The
household was told availability existed and the trip was never arranged.

So the two questions are now answered by two different things:

    Act ──> Observer ──> ExecutionResult ──> Validator ──> task state
            (this file, code)                (loop/validator.py, one LLM call)
         what changed?                    is the ask satisfied?

## Why this is not a model

The cases that look like they need judgement are already carried by the digest.
`APIs/app/routers/salon.py`'s availability route returns HTTP 200 with
`{"slots": [], "message": "fully booked", ...}` — `digest_result` leads with the
`message` and renders the empty list *in words*, so the meaning survives to the
Validator without anyone interpreting it. A booking that succeeded on the wrong
date shows up as `changed_world: True` plus `check_in_date=...` in the digest;
deciding whether that was the right date is the Validator's job, not this one's.

An Observer that adapted its account of what happened to what was expected
would reintroduce exactly the coupling this split exists to remove. Rigidity is
the feature.

## Evidence handles

Each identifier becomes an addressable item with an opaque `ref` ("E3") that
this module mints and owns. The Validator cites refs, never key names or
values, so resolution downstream is a dict lookup rather than a text match —
and tool-naming drift (`reservation_id` / `appointment_id` / `order_id`, and
`APIs/app/routers/pets.py` returning rows keyed plain `id`) cannot break a
correct verdict.

Known limit, accepted: a sandbox task (`tool_name: None`) has no risk_class and
no identifiers, so it yields a digest and nothing else. In this deployment the
sandbox is query-only — `Dockerfile.agent` disables the container-spawning
`run` action and `query_db` uses a read-only Postgres role — so
`changed_world: False` is both correct and deterministic for it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from state.models import RunState, TaskState

_EMPTY_RESULT_NOTE = "returned nothing (empty result)"
# Enough rows that a slot the household picked out of a day's availability
# still has its slot_id visible to book with. At 3 the planner could be shown
# the first three of thirty openings, be told "the 4pm one", and have no id for
# it — costing a whole extra lookup round trip, or a stall. _item_digest keeps
# every *_id intact, so these rows stay usable rather than merely indicative.
_DIGEST_PREVIEW_ITEMS = 10
# Up to _MAX_LABELS of these are shown per row, in this order. slot_start and
# groomer_name are both listed so an availability row reads "9:30 AM, Jamie R."
# rather than just a time — a "which groomer?" question needs the name to
# offer, and the only alternative on the row is a raw UUID.
#
# The second group (status onward) exists because of a real failure: a boarding
# reservation row carries none of the first six keys, so _item_digest fell
# through to "*_id fields only" and the planner was shown five of Bella's
# existing reservations as nothing but UUIDs — no status, no dates, no tier. It
# could not have known they were live bookings, when they ran, or which to
# cancel. `status` leads that group because "is this thing actually active?" is
# the most decision-relevant fact on any row, and it reads usefully on
# availability rows too ("available"/"held").
_LABEL_FIELDS = (
    "name",
    "description",
    "title",
    "slot_start",
    "groomer_name",
    "message",
    "status",
    "check_in_date",
    "check_out_date",
    "tier",
    "package_name",
    "suite_name",
)
# 4, up from 2. A reservation needs status + both dates + tier before it is
# distinguishable from any other reservation; two labels cannot carry that.
_MAX_LABELS = 4

# Identifiers minted per task. A read of thirty reservations would otherwise
# produce thirty handles the Validator will never cite; the ones that matter
# are on write results, which return a single row.
_MAX_IDENTIFIERS_PER_TASK = 10


def _is_empty(value) -> bool:
    return value is None or (isinstance(value, (list, dict, str)) and len(value) == 0)


def _item_digest(item) -> str:
    """One row, rendered so the reader can actually USE it.

    Any *_id field is reproduced in full and never truncated: these are the
    values a follow-up task has to pass back (a slot_id to book, a
    subscription id to pause), and half a UUID is worse than none — it looks
    usable and fails at the gateway. Everything else is just a human-readable
    label.
    """
    if not isinstance(item, dict):
        return str(item)[:80]
    labels = [str(item[key])[:80] for key in _LABEL_FIELDS if item.get(key) is not None]
    parts = labels[:_MAX_LABELS]
    parts += [f"{k}={v}" for k, v in item.items() if k.endswith("_id") and v]
    return " ".join(parts) if parts else str(next(iter(item.values()), "?"))[:80]


def digest_result(result) -> str:
    """A compact, plain-language rendering of what a tool actually returned.

    The empty case is spelled out in words rather than shown as `[]`, because
    an empty container is exactly what a reader glosses over — verified from a
    real run: four grooming-availability calls each returned `[]`, and across
    three rounds Plan kept asking the household to choose a slot, because
    nothing it was shown said the list was empty. A sentence is much harder to
    misread than a pair of brackets.

    Populated results are summarized rather than dumped, since this string goes
    into planning and validation prompts — but summarized field-by-field rather
    than by truncating the JSON, because a blind character cut lands mid-value
    and mangles exactly the ids the next step needs.
    """
    if _is_empty(result):
        return _EMPTY_RESULT_NOTE

    if isinstance(result, list):
        preview = "; ".join(_item_digest(item) for item in result[:_DIGEST_PREVIEW_ITEMS])
        suffix = "; ..." if len(result) > _DIGEST_PREVIEW_ITEMS else ""
        return f"{len(result)} item(s): {preview}{suffix}"

    if isinstance(result, dict):
        parts = []
        # A `message` is the tool explaining itself in words (see
        # APIs/app/routers/salon.py's availability route) — lead with it.
        if isinstance(result.get("message"), str):
            parts.append(result["message"])
        for key, value in result.items():
            if key == "message":
                continue
            if _is_empty(value):
                parts.append(f"{key}: {_EMPTY_RESULT_NOTE}")
            elif isinstance(value, list):
                parts.append(f"{key}: {digest_result(value)}")
            elif isinstance(value, dict):
                parts.append(f"{key}: {_item_digest(value)}")
            else:
                parts.append(f"{key}={str(value)[:80]}")
        return " | ".join(parts)

    return json.dumps(result, default=str)[:400]


def is_pending_approval(result) -> bool:
    """The gateway held the mutation instead of performing it (see
    APIs/app/gateway.py's PendingApproval). Nothing changed in the world yet."""
    return isinstance(result, dict) and result.get("status") == "pending_approval"


def changed_world(task: TaskState, risk_classes: dict[str, str | None]) -> bool:
    """Did this task actually change something, as opposed to reading?

    Computed from `risk_class` — the same tagging the gateway uses — rather
    than inferred from the task's description. A model was measured getting
    this exactly wrong, treating "boarding availability was confirmed" as the
    trip being arranged, which is why it is a fact here instead of a judgement
    anywhere.

    A held mutation is deliberately NOT a change: the gateway raised
    PendingApproval before the executor ran, so no row exists yet. It becomes
    one only after resolve_pending_action performs it and turns.resolve
    refreshes the task's result — see GATEWAY.md "Evidence staleness".
    """
    if task.status != "done" or not task.tool_name:
        return False
    if is_pending_approval(task.result):
        return False
    return (risk_classes.get(task.tool_name) or "read_only") != "read_only"


def changes_made(run: RunState, goal_id: str, risk_classes: dict[str, str | None]) -> int:
    """How many completed tasks for this goal actually changed something.

    Moved here from the old observe.py: this is evidence, not observation. It
    is also the input to the hard action-shape rule in loop/validator.py, which
    is what stops a planner defining completion down.
    """
    return sum(1 for t in run.tasks_for_goal(goal_id) if changed_world(t, risk_classes))


def _identifier_pairs(result) -> list[tuple[str, str]]:
    """Every (field, value) in a result that names a thing.

    `id` is included alongside `*_id` because APIs/app/routers/pets.py returns
    rows keyed plain `id`, and an identifier this misses is one the Validator
    cannot cite.
    """
    pairs: list[tuple[str, str]] = []

    def walk(node):
        if len(pairs) >= _MAX_IDENTIFIERS_PER_TASK:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if (key == "id" or key.endswith("_id")) and value not in (None, ""):
                    pairs.append((key, str(value)))
                elif isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(result)
    return pairs[:_MAX_IDENTIFIERS_PER_TASK]


@dataclass
class EvidenceItem:
    """One citable fact. `ref` is opaque and minted here; nothing downstream
    reproduces `field` or `value`, so neither can be worded differently."""

    ref: str
    task_id: str
    tool: str | None
    changed_world: bool
    field: str
    value: str
    goal_id: str | None = None

    def as_dict(self) -> dict:
        return {
            "ref": self.ref,
            "tool": self.tool,
            "changed_world": self.changed_world,
            "field": self.field,
            "value": self.value,
        }


@dataclass
class TaskObservation:
    task_id: str
    tool: str | None
    expected_outcome: str | None
    action_status: str  # success | failed | held_for_approval | skipped
    changed_world: bool
    held_for_approval: bool
    unverifiable: bool
    result_digest: str
    error: str | None
    evidence_refs: list[str]
    side_effects: list[str]
    from_earlier_batch: bool = False

    def as_dict(self) -> dict:
        out = {
            "tool": self.tool,
            "action_status": self.action_status,
            "changed_world": self.changed_world,
            "observed": self.result_digest,
            "evidence_refs": self.evidence_refs,
        }
        # Only carried when true/present, so the prompt isn't padded with a
        # column of `false` that means nothing.
        if self.expected_outcome:
            out["planner_expected"] = self.expected_outcome
        if self.held_for_approval:
            out["held_for_approval"] = True
        if self.unverifiable:
            out["unverifiable"] = True
        if self.error:
            out["error"] = self.error[:400]
        if self.side_effects:
            out["also_changed"] = self.side_effects
        if self.from_earlier_batch:
            out["from_earlier_in_this_run"] = True
        return out


@dataclass
class ExecutionResult:
    observations: list[TaskObservation] = field(default_factory=list)
    evidence: dict[str, EvidenceItem] = field(default_factory=dict)

    def citable_refs(self) -> set[str]:
        """The refs a completion claim is allowed to rest on: evidence produced
        by a task that actually changed something. A read-only lookup's
        identifiers are real, but they prove nothing happened — which is the
        precise hole this exists to close, since get_pet_boarding_reservations
        returns reservation_ids that look identical to a booking's."""
        return {ref for ref, item in self.evidence.items() if item.changed_world}

    def as_prompt_payload(self) -> dict:
        return {
            "tasks": [o.as_dict() for o in self.observations],
            "evidence": [self.evidence[ref].as_dict() for ref in sorted(self.evidence, key=_ref_order)],
        }


def _ref_order(ref: str) -> int:
    try:
        return int(ref.lstrip("E"))
    except ValueError:
        return 0


def _action_status(task: TaskState) -> str:
    if task.status == "failed":
        return "failed"
    if task.status == "skipped":
        return "skipped"
    if is_pending_approval(task.result):
        return "held_for_approval"
    return "success"


def observe(
    acted: list[TaskState],
    risk_classes: dict[str, str | None] | None = None,
    *,
    earlier: list[TaskState] | None = None,
) -> ExecutionResult:
    """Turn tasks into facts. Pure; no I/O, no model.

    `acted` is the batch that just ran. `earlier` is work finished earlier in
    the run for the same ask, and it is not optional decoration — evidence for
    a GOAL is cumulative, and leaving it out was measured producing a false
    negative on the approval path. A booking held for approval is performed by
    the gateway and flipped to `done` by resume(), so by the time the Validator
    next runs, the booking is in no batch at all: the Validator was shown an
    ExecutionResult with no reservation in it and correctly concluded "the hold
    action returned empty and did not change the world", leaving a completed
    booking reported as unfinished.

    Scoped to the ask being judged rather than the whole run, so a write made
    for an earlier, already-closed goal cannot be cited as evidence for this
    one.
    """
    risks = risk_classes or {}
    result = ExecutionResult()
    counter = 0

    seen = {t.task_id for t in acted}
    prior = [t for t in (earlier or []) if t.task_id not in seen]
    everything = list(acted) + prior
    changed_tools = [t.tool_name or "(sandbox)" for t in everything if changed_world(t, risks)]

    for task in everything:
        did_change = changed_world(task, risks)
        digest = digest_result(task.result)
        refs: list[str] = []

        for field_name, value in _identifier_pairs(task.result):
            counter += 1
            ref = f"E{counter}"
            result.evidence[ref] = EvidenceItem(
                ref=ref,
                task_id=task.task_id,
                tool=task.tool_name,
                changed_world=did_change,
                field=field_name,
                value=value,
                goal_id=task.goal_id,
            )
            refs.append(ref)

        error = None
        if task.status == "failed" and isinstance(task.result, dict):
            error = str(task.result.get("error") or "") or None

        # A write that succeeded but left nothing to point at. Declared rather
        # than guessed: code never invents evidence, it names the gap, and the
        # Validator then has nothing citable for it.
        unverifiable = did_change and not refs and digest == _EMPTY_RESULT_NOTE

        result.observations.append(
            TaskObservation(
                task_id=task.task_id,
                tool=task.tool_name,
                expected_outcome=getattr(task, "expected_outcome", None),
                action_status=_action_status(task),
                changed_world=did_change,
                held_for_approval=is_pending_approval(task.result),
                unverifiable=unverifiable,
                result_digest=digest,
                error=error,
                evidence_refs=refs,
                # Narrowly defined: the OTHER tasks in this same batch that
                # changed something. The free-form "side effects" this replaces
                # could only ever have been filled by inference, which is a
                # hallucination surface in the one stage whose job is to be
                # factual.
                side_effects=[n for n in changed_tools if n != (task.tool_name or "(sandbox)")],
                from_earlier_batch=task.task_id not in seen,
            )
        )

    return result
