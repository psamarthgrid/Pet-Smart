"""agent goals — multiple asks per run, tracked individually

Revision ID: f4b8e2c71a95
Revises: be71c4d9f2a0
Create Date: 2026-08-28

Until now a run had exactly one ask: agent.runs.goal, TEXT, "the original
one-sentence ask", written once and never updated. Everything the household
said afterwards went two places, neither of which is a request:

  - agent.messages (be71c4d9f2a0) — the faithful transcript, but role-only, so
    a NEW request and an ANSWER TO A QUESTION are stored identically.
  - runs.context.follow_up_messages — a second copy of the user half of that
    transcript, and the one the loop actually reads (loop/plan.latest_message).

Three consequences, all observed in real runs rather than theorised:

  1. Later stages judged the wrong thing. observe() and summarize() only ever
     received runs.goal, so four turns into a trip-planning run, asked "show me
     all of Bella's reservations", summarize answered with another trip recap
     and observe concluded the *trip* wasn't satisfied — surfacing "please
     provide Max's vaccine documentation" to a household that had asked to see
     a list. (Both now also get latest_message, but that is a narrower patch
     than knowing which asks are actually open.)

  2. Nothing linked a task to the ask it served. agent.tasks has run_id and
     sequence (which Plan pass created it) but no request attribution, so
     _all_already_attempted compared a brand-new request's first lookups
     against work done for an earlier one and broke the loop on pass 0 — the
     household asked to cancel reservations and got a restatement of the
     bookings instead.

  3. An ask could be abandoned invisibly. A run that ended via
     MAX_PLAN_ITERATIONS, the spin guard, or a satisfied verdict wrote a
     confident final_response either way; there was no record of "this was
     asked and never done" to report or query.

This table makes each ask a row with its own lifecycle, and tasks point at the
one they serve.

On preventing SILENT overrides — the reason for the two audit columns rather
than a bare status:

  - open -> satisfied is evidence-backed: it needs completed work on this goal
    to point at, the same discipline observe() already applies to task results.
  - open -> superseded is intent-backed: it needs the household MESSAGE that
    said so (superseded_by_message_id) plus the quoted words
    (superseded_reason). A model may propose that "the trip got cancelled"
    retires the boarding goal, but it has to cite the sentence. A supersede
    with nothing to cite is not an override, it is the agent deciding on its
    own, and the validator in src/loop/llm_json rejects it and leaves the goal
    open.

Nothing is ever deleted, only transitioned, so every abandonment has an
attributable cause that can be queried after the fact — which is what makes
"silently" structurally hard rather than merely discouraged.

Shaped to match the rest of this schema deliberately: bare TEXT status columns
with no CHECK constraint (the allowed sets live in APIs' Pydantic Literal
types, same as agent.tasks/approvals/questions), a nullable FK to messages the
way questions.task_id is nullable, and ON DELETE CASCADE from runs.

runs.goal is deliberately KEPT rather than dropped. It stays the denormalised
first ask — every existing reader (the frontend's run list, cli.py, the trace
payload) keeps working unchanged, and this table becomes the source of truth
for what is still open. Same call be71c4d9f2a0 made when it added messages
without removing runs.goal.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4b8e2c71a95"
down_revision: Union[str, Sequence[str], None] = "be71c4d9f2a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agent.goals (
            goal_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            run_id      UUID NOT NULL REFERENCES agent.runs(run_id) ON DELETE CASCADE,

            text        TEXT NOT NULL,

            -- 'initial' (the ask the run was created for) | 'follow_up'
            -- (a later request in the same conversation). Bare TEXT, per the
            -- schema-wide convention noted in the docstring.
            origin      TEXT NOT NULL DEFAULT 'follow_up',

            -- The conversation turn that introduced this ask. Nullable: a run
            -- created before this table existed, or by a non-chat trigger, has
            -- no message to point at.
            message_id  UUID REFERENCES agent.messages(message_id) ON DELETE SET NULL,

            -- 'open' | 'satisfied' | 'superseded'
            status      TEXT NOT NULL DEFAULT 'open',

            -- Why this stopped being worked on, when it wasn't finished. Both
            -- required together for a 'superseded' transition — see the
            -- docstring: an override with nothing to cite is rejected rather
            -- than applied, so a goal can never quietly disappear.
            superseded_by_message_id UUID REFERENCES agent.messages(message_id) ON DELETE SET NULL,
            superseded_reason        TEXT,

            -- Ordering within the conversation, mirroring tasks.sequence.
            sequence    INTEGER NOT NULL DEFAULT 0,

            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at TIMESTAMPTZ
        )
        """
    )
    op.execute("CREATE INDEX idx_agent_goals_run_id ON agent.goals (run_id)")
    op.execute("CREATE INDEX idx_agent_goals_run_status ON agent.goals (run_id, status)")

    # Which ask this task serves. Nullable, and ON DELETE SET NULL rather than
    # CASCADE: losing the goal row must never silently delete the evidence of
    # work that was actually performed.
    op.execute("ALTER TABLE agent.tasks ADD COLUMN goal_id UUID REFERENCES agent.goals(goal_id) ON DELETE SET NULL")
    op.execute("CREATE INDEX idx_agent_tasks_goal_id ON agent.tasks (goal_id)")

    # Backfill one 'initial' goal per existing run from runs.goal, so history
    # reads consistently instead of appearing goal-less. Same spirit as
    # be71c4d9f2a0, which backfilled agent.messages from runs.goal.
    #
    # Status is derived, not guessed at task level: a run that reached
    # 'completed' had its ask answered as far as the system knows; anything
    # else stays 'open'. Existing tasks keep goal_id NULL — which pass served
    # which ask is not recoverable after the fact, and inventing an attribution
    # would be worse than admitting there isn't one.
    op.execute(
        """
        INSERT INTO agent.goals (run_id, text, origin, status, sequence, created_at, resolved_at)
        SELECT
            r.run_id,
            r.goal,
            'initial',
            CASE WHEN r.status = 'completed' THEN 'satisfied' ELSE 'open' END,
            0,
            r.created_at,
            CASE WHEN r.status = 'completed' THEN r.completed_at ELSE NULL END
        FROM agent.runs r
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS agent.idx_agent_tasks_goal_id")
    op.execute("ALTER TABLE agent.tasks DROP COLUMN IF EXISTS goal_id")
    op.execute("DROP TABLE IF EXISTS agent.goals")
