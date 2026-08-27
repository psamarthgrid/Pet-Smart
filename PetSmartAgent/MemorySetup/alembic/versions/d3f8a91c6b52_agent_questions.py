"""agent questions

Revision ID: d3f8a91c6b52
Revises: c2d5f8b1a4e7
Create Date: 2026-08-26

A second, parallel pause primitive alongside agent.approvals. Approvals exist
for one narrow reason — a spend/risk threshold needs a human's authorization
before a real mutation proceeds (gateway.py's PendingApproval). They say
nothing about the case this table is for: the planner has run out of
information, not permission. Before this table existed there was no way for
a run to say "I need the household to tell me something" — it could only
keep re-proposing the same blocked step under new wording until
MAX_PLAN_ITERATIONS gave up (see src/loop/orchestrator.py's
_all_already_attempted, which only caught exact repeats, not reworded ones).

Shaped deliberately like agent.approvals rather than inventing a new pattern:
same requested_at/resolved_at/resolved_by triple, same bare-TEXT status column
(no CHECK constraint anywhere in this schema enforces status values — that's
done in the FastAPI Literal types, same convention this follows). task_id is
nullable and unwired in this first pass: a question comes straight out of the
Plan stage reasoning about the whole run, not out of one specific task
failing, so there's often no single task to point it at. It's kept so a task
could be attached to a question later without a schema change if that turns
out to be wanted.

resolution is deliberately NOT a resolve-and-execute like approvals need
(gateway.resolve_pending_action) — answering a question performs no mutation
of its own, it just unblocks the loop with more context, so there is no
gateway-side counterpart table for this the way agent.approvals has
gateway.pending_actions.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd3f8a91c6b52'
down_revision: Union[str, Sequence[str], None] = 'c2d5f8b1a4e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agent.questions (
            question_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            run_id         UUID NOT NULL REFERENCES agent.runs(run_id) ON DELETE CASCADE,

            -- Nullable and unwired for now — see module docstring. Kept for
            -- parity with agent.approvals.task_id rather than to be read yet.
            task_id        UUID REFERENCES agent.tasks(task_id) ON DELETE CASCADE,

            question_text  TEXT NOT NULL,

            -- 'pending' | 'answered'. Bare TEXT, not a CHECK constraint —
            -- matches every other status column in this schema; the allowed
            -- set lives in APIs' Pydantic Literal types instead.
            status         TEXT NOT NULL DEFAULT 'pending',
            answer_text    TEXT,

            requested_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at    TIMESTAMPTZ,
            resolved_by    TEXT
        )
        """
    )
    op.execute("CREATE INDEX idx_agent_questions_run_id ON agent.questions (run_id)")
    op.execute("CREATE INDEX idx_agent_questions_status ON agent.questions (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS agent.questions")
