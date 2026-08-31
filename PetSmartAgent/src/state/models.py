from __future__ import annotations

import sys
from dataclasses import dataclass, field

from state.store import StateStore

# Timestamp fields below (created_at, updated_at, ...) are ISO strings as they
# come back over JSON from the API, not datetime objects.

# Field names deliberately mirror the `agent.runs` / `agent.tasks` /
# `agent.approvals` columns (MemorySetup/sql/010_agent_schema.sql) one-to-one
# — this class *is* a typed view of those rows, not a separate model that
# happens to look similar.

# "Argument not supplied", as distinct from "supplied as None". Needed because
# a tool result of null is meaningful — see RunState.update_task.
_UNSET = object()


@dataclass
class TaskState:
    task_id: str
    run_id: str
    description: str
    pet_id: str | None = None
    tool_name: str | None = None
    tool_input: dict = field(default_factory=dict)
    status: str = "pending"  # pending | in_progress | done | failed | awaiting_approval | skipped
    result: dict | list | None = None
    # The checkable end state Plan says this task should bring about ("a
    # grooming appointment exists for Bella on Friday"), as opposed to
    # `description`, which is a label for the household's checklist. The
    # Completion Validator compares evidence against this. Nullable: every row
    # created before this existed has none, and a plan that omits it is still
    # validated on evidence alone.
    expected_outcome: str | None = None
    sequence: int = 0
    # Which ask this task serves. None on tasks created before agent.goals
    # existed (the f4b8e2c71a95 migration deliberately did not invent an
    # attribution for those) and on any caller that doesn't track goals.
    goal_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> TaskState:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class GoalState:
    """One ask the household made. A conversation makes several;
    agent.runs.goal only ever held the first — see the f4b8e2c71a95 migration
    for the failures that caused.

    The two `superseded_*` fields are what stop an ask being dropped
    invisibly. `satisfied` is evidence-backed (completed tasks on this goal);
    `superseded` is intent-backed and requires pointing at the household
    message that retired it, plus its words. A supersede with neither is not
    an override — it's the agent deciding on its own — and both
    loop/llm_json.normalize_goal_updates and the PATCH route reject it.
    """

    goal_id: str
    run_id: str
    text: str
    origin: str = "follow_up"  # initial | follow_up
    status: str = "open"  # open | satisfied | superseded
    message_id: str | None = None
    superseded_by_message_id: str | None = None
    superseded_reason: str | None = None
    sequence: int = 0
    created_at: str | None = None
    updated_at: str | None = None
    resolved_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> GoalState:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class ApprovalState:
    approval_id: str
    run_id: str
    reason: str
    task_id: str | None = None
    status: str = "pending"  # pending | approved | rejected
    resolved_by: str | None = None
    requested_at: str | None = None
    resolved_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> ApprovalState:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class QuestionState:
    """The other pause primitive, alongside ApprovalState. An approval is
    about permission (a threshold needs a human's OK); a question is about
    information the model doesn't have and can't get from any tool — see
    MemorySetup/alembic/versions/d3f8a91c6b52_agent_questions.py. task_id is
    nullable and unwired for now: a question comes out of Plan reasoning
    about the whole run, not out of one specific task failing."""

    question_id: str
    run_id: str
    question_text: str
    task_id: str | None = None
    status: str = "pending"  # pending | answered
    # Pickable choices, rendered as buttons in the chat UI. Empty is normal:
    # an open-ended question has none and is answered by typing, which stays
    # true even when options ARE offered — they're a shortcut, never the only
    # way to reply.
    options: list = field(default_factory=list)
    answer_text: str | None = None
    requested_at: str | None = None
    resolved_at: str | None = None
    resolved_by: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> QuestionState:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class RunState:
    """The inner loop's live state for one request. Every method that
    mutates this object also writes the change through `_store` immediately
    — there is no "in-memory only" path. If a process dies mid-run, the next
    `RunState.load(store, run_id)` reconstructs it exactly from the DB,
    which is what makes the pause/resume behavior in
    Pet Family Docs/inner-loop/04 - Iteration and Long-Running Workflows.md
    possible: pausing is just "stop calling methods on this object";
    resuming is "load it again."
    """

    run_id: str
    household_id: str | None
    goal: str
    trigger_type: str = "chat"
    trigger_source: str | None = None
    status: str = "running"  # running | awaiting_approval | awaiting_input | completed | failed | cancelled
    context: dict = field(default_factory=dict)
    final_response: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    completed_at: str | None = None
    tasks: list[TaskState] = field(default_factory=list)
    approvals: list[ApprovalState] = field(default_factory=list)
    questions: list[QuestionState] = field(default_factory=list)
    # Every ask this conversation has made. `goal` above is still the first
    # one; this is what says which are actually still open.
    goals: list[GoalState] = field(default_factory=list)

    _store: StateStore | None = field(default=None, repr=False, compare=False)

    # --- construction -------------------------------------------------

    @classmethod
    async def create(
        cls,
        store: StateStore,
        *,
        household_id: str | None,
        goal: str,
        trigger_type: str = "chat",
        trigger_source: str | None = None,
    ) -> RunState:
        row = await store.create_run(
            household_id=household_id, goal=goal, trigger_type=trigger_type, trigger_source=trigger_source
        )
        return cls._from_row(row, store)

    @classmethod
    async def load(cls, store: StateStore, run_id: str) -> RunState:
        row = await store.get_run(run_id)
        return cls._from_row(row, store)

    @classmethod
    def _from_row(cls, row: dict, store: StateStore) -> RunState:
        tasks = [TaskState.from_row(t) for t in row.pop("tasks", [])]
        approvals = [ApprovalState.from_row(a) for a in row.pop("approvals", [])]
        questions = [QuestionState.from_row(q) for q in row.pop("questions", [])]
        goals = [GoalState.from_row(g) for g in row.pop("goals", [])]
        instance = cls(
            **{k: v for k, v in row.items() if k in cls.__dataclass_fields__},
            tasks=tasks,
            approvals=approvals,
            questions=questions,
            goals=goals,
        )
        instance._store = store
        return instance

    # --- mutations (always persisted immediately) ----------------------

    async def add_task(
        self,
        description: str,
        *,
        tool_name: str | None = None,
        tool_input: dict | None = None,
        pet_id: str | None = None,
        sequence: int = 0,
        goal_id: str | None = None,
        expected_outcome: str | None = None,
    ) -> TaskState:
        row = await self._store.create_task(
            self.run_id,
            description=description,
            tool_name=tool_name,
            tool_input=tool_input,
            pet_id=pet_id,
            sequence=sequence,
            goal_id=goal_id,
            expected_outcome=expected_outcome,
        )
        task = TaskState.from_row(row)
        self.tasks.append(task)
        self._store.notify_run_soon(self.run_id)
        return task

    # --- goals ---------------------------------------------------------

    async def add_goal(self, text: str, *, origin: str = "follow_up", message_id: str | None = None) -> GoalState:
        """Record a new ask. `sequence` is derived rather than passed so the
        ordering can't drift from the number of goals actually recorded."""
        row = await self._store.create_goal(
            self.run_id, text=text, origin=origin, message_id=message_id, sequence=len(self.goals)
        )
        goal = GoalState.from_row(row)
        self.goals.append(goal)
        self._store.notify_run_soon(self.run_id)
        return goal

    async def mark_goal_satisfied(self, goal_id: str) -> GoalState | None:
        """Evidence-backed close. Refuses when this goal has no completed work
        to point at — the same discipline observe() applies to task results,
        enforced here so a model that simply asserts "done" can't retire an ask
        that never had anything done for it.

        Also refuses while any *change* attempted for this goal is still
        unfinished. A booking that failed, or is queued, or is sitting in
        awaiting_approval means the thing the household asked for demonstrably
        hasn't happened yet, whatever else got done around it — and a goal
        closed here stops being reported as outstanding by summarize, so this
        is the last point at which that can be caught.

        Deliberately NOT refusing merely because all completed work was
        read-only: plenty of asks ("what food is Bella on") are answered
        entirely by reading, and blocking those would produce false "I didn't
        finish this" reports. That case is handled where the intent is
        legible — observe gets a `changes_actually_made` count per goal and is
        told that lookups don't complete an action (see prompts/validator.md and
        observer.changes_made), and validator._blocked_by_shape refuses it
        outright in code when the household asked for something to happen.
        """
        mine = [t for t in self.tasks if t.goal_id == goal_id]
        if not any(t.status == "done" for t in mine):
            print(
                f"[goals] refusing to mark {goal_id} satisfied: no completed tasks on it",
                file=sys.stderr,
            )
            return None
        unfinished_writes = [
            t
            for t in mine
            if t.status in ("pending", "in_progress", "failed", "awaiting_approval")
            and (t.tool_name or "") not in ("", None)
        ]
        if unfinished_writes:
            detail = ", ".join(f"{t.tool_name}({t.status})" for t in unfinished_writes[:3])
            print(
                f"[goals] refusing to mark {goal_id} satisfied: work still outstanding — {detail}",
                file=sys.stderr,
            )
            return None
        return await self._apply_goal_status(goal_id, "satisfied")

    async def supersede_goal(self, goal_id: str, *, message_id: str, reason: str) -> GoalState | None:
        """Intent-backed close: this ask stopped mattering because of something
        the household said.

        Both arguments are mandatory and checked, here and again in the API
        (see UpdateGoal). A supersede that can't cite the turn that caused it
        isn't an override, it's the agent dropping work on its own judgement —
        which is the exact failure mode agent.goals exists to make visible.
        """
        if not (message_id and (reason or "").strip()):
            print(
                f"[goals] refusing to supersede {goal_id}: needs both a message_id and a quoted reason",
                file=sys.stderr,
            )
            return None
        return await self._apply_goal_status(
            goal_id, "superseded", superseded_by_message_id=message_id, superseded_reason=reason.strip()
        )

    async def _apply_goal_status(self, goal_id: str, status: str, **audit) -> GoalState | None:
        row = await self._store.update_goal(goal_id, status=status, **audit)
        updated = GoalState.from_row(row)
        for i, g in enumerate(self.goals):
            if g.goal_id == goal_id:
                self.goals[i] = updated
                break
        self._store.notify_run_soon(self.run_id)
        return updated

    async def update_task(self, task_id: str, *, status: str | None = None, result=_UNSET) -> TaskState:
        """`result` uses a sentinel rather than None as its default because a
        tool returning null is a real, common outcome that must be
        distinguishable from "this call isn't touching result".

        mcp_client.call_tool does `json.loads(text or "null")`, so any tool
        that legitimately finds nothing (a pet with no grooming preferences
        on file, say) returns None. Defaulting `result=None` meant act.py's
        `update_task(task_id, result=result)` sent no fields at all, the API
        answered 400 "No updatable fields provided", and the exception took
        down the entire run — a pet with an empty preferences row was enough
        to kill a request. Now an explicit None is persisted as SQL NULL,
        which is what it means, and only a genuinely field-less call short-
        circuits."""
        fields = {}
        if status is not None:
            fields["status"] = status
        if result is not _UNSET:
            fields["result"] = result
        if not fields:
            # Nothing asked for — don't round-trip to the API just to be told
            # there was nothing to do.
            return next((t for t in self.tasks if t.task_id == task_id), None)
        row = await self._store.update_task(task_id, **fields)
        updated = TaskState.from_row(row)
        for i, t in enumerate(self.tasks):
            if t.task_id == task_id:
                self.tasks[i] = updated
                break
        self._store.notify_run_soon(self.run_id)
        return updated

    async def request_approval(self, task_id: str, reason: str) -> ApprovalState:
        row = await self._store.create_approval(self.run_id, task_id=task_id, reason=reason)
        approval = ApprovalState.from_row(row)
        self.approvals.append(approval)
        await self.update_task(task_id, status="awaiting_approval")
        await self.set_status("awaiting_approval")
        return approval

    async def request_input(self, question_text: str, options: list | None = None) -> QuestionState:
        """The information-shaped pause, alongside request_approval's
        permission-shaped one. No task_id and no task-status flip here —
        unlike an approval, a question isn't blocking one specific task's
        result, it's blocking the run's own next Plan pass (see
        loop/orchestrator.py's _loop_body).

        `options` are pickable shortcuts for the household, not a constraint:
        a typed reply is still just a follow-up message and still resolves the
        question, exactly as it did before options existed."""
        row = await self._store.create_question(
            self.run_id, question_text=question_text, options=options or []
        )
        question = QuestionState.from_row(row)
        self.questions.append(question)
        await self.set_status("awaiting_input")
        return question

    async def answer_question(self, question_id: str, answer_text: str) -> QuestionState:
        """Bookkeeping only — mirrors update_task, not set_status. Resolving
        a question doesn't by itself resume the run; the caller
        (loop/orchestrator.py's continue_run) decides that separately, the
        same separation approvals already have between resolve_approval and
        resume()."""
        row = await self._store.resolve_question(question_id, answer_text=answer_text)
        answered = QuestionState.from_row(row)
        for i, q in enumerate(self.questions):
            if q.question_id == question_id:
                self.questions[i] = answered
                break
        self._store.notify_run_soon(self.run_id)
        return answered

    async def set_context(self, context: dict) -> None:
        row = await self._store.update_run(self.run_id, context=context)
        self.context = row["context"]
        self.updated_at = row["updated_at"]
        self._store.notify_run_soon(self.run_id)

    async def set_status(self, status: str) -> None:
        row = await self._store.update_run(self.run_id, status=status)
        self.status = row["status"]
        self.updated_at = row["updated_at"]
        self.completed_at = row.get("completed_at")
        self._store.notify_run_soon(self.run_id)

    async def set_final_response(self, text: str) -> None:
        row = await self._store.update_run(self.run_id, final_response=text)
        self.final_response = row["final_response"]
        self._store.notify_run_soon(self.run_id)

    async def set_activity(self, message: str) -> None:
        """Ephemeral 'what the agent is doing right now' signal ('Gathering
        context...', 'Planning next steps...', 'Booking Bella's
        appointment...') for the frontend to show while a run is in
        progress. Not real business data — rides along in `context` under a
        reserved key rather than needing its own migration, and gets
        overwritten on every stage transition and by the next real
        set_context call, so it's never stale for long and never persisted
        as if it meant something."""
        await self.set_context({**self.context, "_activity": message})

    # --- read-only views -------------------------------------------------

    @property
    def pending_tasks(self) -> list[TaskState]:
        return [t for t in self.tasks if t.status == "pending"]

    @property
    def done_tasks(self) -> list[TaskState]:
        return [t for t in self.tasks if t.status == "done"]

    @property
    def awaiting_approval_tasks(self) -> list[TaskState]:
        return [t for t in self.tasks if t.status == "awaiting_approval"]

    @property
    def pending_approvals(self) -> list[ApprovalState]:
        return [a for a in self.approvals if a.status == "pending"]

    @property
    def pending_questions(self) -> list[QuestionState]:
        return [q for q in self.questions if q.status == "pending"]

    @property
    def open_goals(self) -> list[GoalState]:
        """The asks still outstanding. What Plan should be working on, what
        Observe should be judging, and — if any are left when a run ends —
        what summarize has to tell the household about rather than reporting
        success. A run created before agent.goals existed has none of these,
        so every caller must treat empty as "fall back to run.goal" rather
        than "nothing to do"."""
        return [g for g in self.goals if g.status == "open"]

    def tasks_for_goal(self, goal_id: str) -> list[TaskState]:
        return [t for t in self.tasks if t.goal_id == goal_id]
