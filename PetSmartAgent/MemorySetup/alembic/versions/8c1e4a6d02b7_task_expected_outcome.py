"""agent.tasks.expected_outcome — the checkable end state a task should reach

For a completion verdict to be checkable, the intent has to be checkable.
`agent.tasks.description` is a label for the household's on-screen checklist
("Hold Day Camp") — deliberately 2-5 words, per prompts/planning_base.md — and
you cannot hold evidence up against a label. `expected_outcome` is the
proposition instead: "a boarding reservation exists for Bella for Sept 4-6".
The Completion Validator (src/loop/validator.py) is shown it so it knows what
to look for, and is told plainly that the planner intending something is not
evidence that it happened.

Nullable, and staying that way. Every task row created before this existed has
none, cli.py and the plain POST /agent/runs/{id}/tasks route may not set it,
and a plan that omits the field must still run — it is then validated on
evidence alone, which is the same standard as before. Backfilling it would mean
inventing intent for work that already happened, which is precisely the kind of
after-the-fact narration this whole change exists to stop.

Revision ID: 8c1e4a6d02b7
Revises: f4b8e2c71a95
"""

from typing import Sequence, Union

from alembic import op

revision: str = "8c1e4a6d02b7"
down_revision: Union[str, Sequence[str], None] = "f4b8e2c71a95"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE agent.tasks ADD COLUMN IF NOT EXISTS expected_outcome TEXT")
    op.execute(
        """
        COMMENT ON COLUMN agent.tasks.expected_outcome IS
          'The checkable end state this task should bring about, for the Completion '
          'Validator to hold evidence against. Distinct from description, which is a '
          'short label shown to the household. Nullable: validated on evidence alone '
          'when absent.'
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE agent.tasks DROP COLUMN IF EXISTS expected_outcome")
