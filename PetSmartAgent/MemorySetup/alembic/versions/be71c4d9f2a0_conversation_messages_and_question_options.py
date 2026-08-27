"""conversation messages and question options

Revision ID: be71c4d9f2a0
Revises: ac3dbabb0e93
Create Date: 2026-08-27

Two additions, both fixing places where information the chat UI needs was
never persisted in the first place.

agent.messages — the conversation turn log. Until now a run stored `goal`
(one string), `context.follow_up_messages` (a flat string array with no
timestamps), and a single `final_response` COLUMN that
RunState.set_final_response overwrote on every turn. So every agent reply but
the latest was destroyed, and the UI had nothing to interleave: it could only
render all the user's messages, then the one surviving response — which is
exactly the "user messages stick together at the top" symptom. This table
keeps every turn with its own timestamp so the transcript can be rendered in
the order it actually happened.

Deliberately additive: `agent.runs.final_response` stays, because the run
list and the audit page both use it as the run's headline outcome. This table
is the history; that column is the summary.

agent.questions.options — the pickable choices for a clarifying question,
rendered as buttons in the chat UI. JSONB rather than a child table because
options are always written and read as one whole list alongside their
question, never queried independently. Empty by default, and an empty list is
a perfectly normal question: open-ended questions ("which day suits you?")
have no options and are still answered by typing, exactly as before.

No CHECK constraint on `role` — same convention as every other status-ish
column in this schema (enforced in the FastAPI Literal types instead; see
d3f8a91c6b52's docstring).
"""
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'be71c4d9f2a0'
down_revision = 'ac3dbabb0e93'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agent.messages (
          message_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          run_id      UUID NOT NULL REFERENCES agent.runs(run_id) ON DELETE CASCADE,
          role        TEXT NOT NULL,   -- 'user' | 'assistant'
          content     TEXT NOT NULL,
          created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_agent_messages_run ON agent.messages(run_id, created_at);
        """
    )

    # Backfill so conversations that already exist still render as a
    # transcript rather than appearing empty. Ordering within a run is
    # reconstructed from what's recoverable: the goal came first, follow-ups
    # in array order after it, and the surviving final_response last. The
    # synthetic offsets only order rows relative to each other within a run —
    # the real per-turn timestamps were never recorded, so this is the best
    # available reconstruction, not a claim about exact wall-clock times.
    op.execute(
        """
        INSERT INTO agent.messages (run_id, role, content, created_at)
        SELECT run_id, 'user', goal, created_at
        FROM agent.runs
        WHERE goal IS NOT NULL AND goal <> '';
        """
    )
    op.execute(
        """
        INSERT INTO agent.messages (run_id, role, content, created_at)
        SELECT r.run_id,
               'user',
               f.value #>> '{}',
               r.created_at + (f.ordinality * interval '1 second')
        FROM agent.runs r
        CROSS JOIN LATERAL jsonb_array_elements(
          COALESCE(r.context -> 'follow_up_messages', '[]'::jsonb)
        ) WITH ORDINALITY AS f(value, ordinality)
        WHERE f.value #>> '{}' IS NOT NULL AND f.value #>> '{}' <> '';
        """
    )
    op.execute(
        """
        INSERT INTO agent.messages (run_id, role, content, created_at)
        SELECT run_id, 'assistant', final_response, COALESCE(completed_at, updated_at)
        FROM agent.runs
        WHERE final_response IS NOT NULL AND final_response <> '';
        """
    )

    op.execute(
        "ALTER TABLE agent.questions ADD COLUMN options JSONB NOT NULL DEFAULT '[]'::jsonb;"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE agent.questions DROP COLUMN options;")
    op.execute("DROP TABLE agent.messages;")
