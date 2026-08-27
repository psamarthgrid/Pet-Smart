"""sandbox read-only role

Revision ID: ac3dbabb0e93
Revises: d3f8a91c6b52
Create Date: 2026-08-27

Gives the inner loop's sandbox fallback (src/sandbox/executor.py) a way to
run ad-hoc SELECT queries for data analysis tasks, without ever handing the
sandboxed Docker container real write credentials. The role itself is the
actual enforcement boundary — executor.py's own SQL-shape check is only a
faster/clearer error, not the thing that makes this safe.

Deliberately scoped to the pet-care data domains only: public, food_orders,
salon, petshotel, loyalty. NOT granted: auth (holds password_hash — this role
must never be able to read credentials), and not agent/gateway/skills either
(internal run/governance bookkeeping, not what a data-analysis task needs —
keep the exposed surface to what the sandbox's stated job actually requires).

Password is supplied at apply time via the SANDBOX_DB_RO_PASSWORD env var
(see MemorySetup/.env and src/.env.example), never hardcoded here — same
convention as PGPASSWORD elsewhere in this project.
"""
import os

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'ac3dbabb0e93'
down_revision = 'd3f8a91c6b52'
branch_labels = None
depends_on = None

_READONLY_SCHEMAS = ("public", "food_orders", "salon", "petshotel", "loyalty")
_ROLE = "petfamily_sandbox_ro"


def upgrade() -> None:
    password = os.environ["SANDBOX_DB_RO_PASSWORD"]

    op.execute(
        f"""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{_ROLE}') THEN
            CREATE ROLE {_ROLE} LOGIN PASSWORD '{password}';
          END IF;
        END
        $$;
        """
    )
    op.execute(f"GRANT CONNECT ON DATABASE pet_family_memory TO {_ROLE};")

    for schema in _READONLY_SCHEMAS:
        op.execute(f"GRANT USAGE ON SCHEMA {schema} TO {_ROLE};")
        op.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {_ROLE};")
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT ON TABLES TO {_ROLE};"
        )


def downgrade() -> None:
    for schema in _READONLY_SCHEMAS:
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE SELECT ON TABLES FROM {_ROLE};"
        )
        op.execute(f"REVOKE SELECT ON ALL TABLES IN SCHEMA {schema} FROM {_ROLE};")
        op.execute(f"REVOKE USAGE ON SCHEMA {schema} FROM {_ROLE};")
    op.execute(f"REVOKE CONNECT ON DATABASE pet_family_memory FROM {_ROLE};")
    op.execute(f"DROP ROLE IF EXISTS {_ROLE};")
