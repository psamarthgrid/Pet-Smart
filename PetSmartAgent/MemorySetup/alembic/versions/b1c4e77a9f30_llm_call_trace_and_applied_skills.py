"""llm call trace and applied skills

Revision ID: b1c4e77a9f30
Revises: 247f6a4b829d
Create Date: 2026-08-25

Two additions, both in service of being able to follow what the agent
actually did — and, just as importantly, of being able to measure it.

`agent.llm_calls` is the reasoning trail. Before this, nothing anywhere
recorded what a model was asked or what it answered: agent.tasks holds
tool_name/tool_input/result (the *action* trail, which is complete), but the
Plan/Observe/Summarize calls that decided those actions left no trace at all.
Debugging a bad plan meant guessing. Every row is written by
src/models/tracing.py's TracedClient, which wraps whatever ModelRouter
returns — so no loop stage had to change to be traced.

`duration_ms` is not incidental to that. "The agent is slow" could not be
decomposed into a per-stage number before this column existed, which is why
the trace landed before any latency work rather than after it.

`agent.tasks.applied_skill_ids` records which taught skills were in scope
when the planner created a task. Skills are advisory and shape *which* action
gets chosen, so they attach at plan time — by the time loop/act.py runs,
tool_input is already fixed and a skill could only be checked, not applied
(and checking is Policy's job, not Skills'). Storing the ids makes the audit
page able to answer "why did it choose that?".

`prompt`/`response` are deliberately NULLable so the >90-day pruner can drop
the bulky text and leave `summary` plus all the timing columns behind —
timing history is kept forever, prompt text is not.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b1c4e77a9f30'
down_revision: Union[str, Sequence[str], None] = '247f6a4b829d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agent.llm_calls (
            llm_call_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            run_id        UUID NOT NULL REFERENCES agent.runs(run_id) ON DELETE CASCADE,

            -- Which Plan/Act/Observe pass this call belongs to, so the audit
            -- timeline can group an iteration's calls together. NULL for the
            -- stages that run once outside the loop (summarize).
            iteration     INT,

            -- The loop stage, as the code names it: route | plan | plan_retry
            -- | observe | summarize. Deliberately NOT a CHECK constraint —
            -- a new stage should not require a migration before it can be
            -- traced, and an untraced stage is worse than an unexpected label.
            stage         TEXT NOT NULL,

            -- The config/models.yaml `tasks` key (e.g. plan_tasks_hard) plus
            -- the tier/provider/model it resolved to. Stored rather than
            -- joined because models.yaml changes over time and a trace must
            -- stay true to what actually ran, not to what the config says now.
            task_name     TEXT NOT NULL,
            tier          TEXT NOT NULL,
            provider      TEXT NOT NULL,
            model         TEXT NOT NULL,

            -- The full rendered message list as sent, and the raw reply text
            -- before any JSON parsing. NULLable so the pruner can drop them.
            prompt        JSONB,
            response      TEXT,
            -- Written by the pruner when prompt/response are dropped, so an
            -- old row still says what happened even without the text.
            summary       TEXT,

            -- Did parse_json_response succeed on `response`. The single most
            -- common real failure and the reason it gets its own column
            -- instead of being inferred from downstream damage.
            parsed_ok     BOOLEAN,

            prompt_tokens     INT,
            completion_tokens INT,
            reasoning_tokens  INT,

            duration_ms   INT NOT NULL,
            error         TEXT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    # The audit page's only read pattern: one run's calls in time order.
    op.execute("CREATE INDEX llm_calls_run ON agent.llm_calls (run_id, created_at)")
    # The pruner's read pattern: everything older than a cutoff, regardless of run.
    op.execute("CREATE INDEX llm_calls_age ON agent.llm_calls (created_at)")

    # JSONB array of skill_id strings. NOT NULL DEFAULT '[]' so every existing
    # row is immediately valid and no read path has to handle NULL.
    op.execute(
        """
        ALTER TABLE agent.tasks
        ADD COLUMN applied_skill_ids JSONB NOT NULL DEFAULT '[]'::jsonb
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE agent.tasks DROP COLUMN IF EXISTS applied_skill_ids")
    op.execute("DROP TABLE IF EXISTS agent.llm_calls")
