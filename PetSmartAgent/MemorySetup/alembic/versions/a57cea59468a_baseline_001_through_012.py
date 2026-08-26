"""baseline 001 through 012

Revision ID: a57cea59468a
Revises:
Create Date: 2026-08-25 14:56:12.110029

Represents ../sql/001_extensions.sql through ../sql/012_gateway_schema.sql —
the docker-entrypoint init scripts that already ran against every existing
database (they execute once, alphabetically, against a fresh volume; see
MemorySetup/README.md). Those files stay frozen and canonical for a FRESH
volume; this revision's job is only to give Alembic a first node so 013+ has
somewhere to attach.

Two paths to a fully current schema, and both must reach the same place:
  - Fresh volume:    `make up`   (docker init scripts run 001-012)
                    + `make migrate` (alembic upgrade head runs 013+)
  - Existing DB:      `alembic stamp a57cea59468a` once (marks 001-012 as
                       already applied, since the init scripts already ran
                       them — does NOT re-execute anything)
                    + `make migrate` for every revision after this one.

upgrade() intentionally does nothing — replaying 001-012 here would either
duplicate objects the init scripts already created (fresh volume) or crash
on objects that already exist (existing DB). A schema this revision is
stamped onto, not built by.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a57cea59468a'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No-op — see module docstring. 001-012 are applied by the docker
    init scripts, never by this revision."""
    pass


def downgrade() -> None:
    """No-op, and deliberately not implemented further — downgrading past
    the baseline would mean dropping schema the init scripts own, not
    Alembic. Nothing before this revision is Alembic's to undo."""
    pass
