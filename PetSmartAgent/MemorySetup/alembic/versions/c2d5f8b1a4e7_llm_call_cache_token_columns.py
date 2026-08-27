"""llm call cache token columns

Revision ID: c2d5f8b1a4e7
Revises: b1c4e77a9f30
Create Date: 2026-08-26

Adds cached_tokens and cache_write_tokens to agent.llm_calls, so the audit
trail can prove whether a call actually hit the provider's prompt cache
rather than just asserting it should have. Motivated directly by
loop/plan.py's growing-conversation restructuring (Plan now extends a prior
message array instead of rebuilding one fresh each iteration, specifically
to make repeated calls within one run cacheable) — this is the column that
lets the audit page, and this migration's own author, tell whether that
restructuring is actually working on a live run instead of trusting that it
should.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c2d5f8b1a4e7'
down_revision: Union[str, Sequence[str], None] = 'b1c4e77a9f30'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE agent.llm_calls ADD COLUMN cached_tokens INT")
    op.execute("ALTER TABLE agent.llm_calls ADD COLUMN cache_write_tokens INT")


def downgrade() -> None:
    op.execute("ALTER TABLE agent.llm_calls DROP COLUMN IF EXISTS cache_write_tokens")
    op.execute("ALTER TABLE agent.llm_calls DROP COLUMN IF EXISTS cached_tokens")
