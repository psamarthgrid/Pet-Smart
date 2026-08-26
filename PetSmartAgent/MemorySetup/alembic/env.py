import os
from logging.config import fileConfig

from dotenv import load_dotenv
from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# There are no SQLAlchemy models in this project — the app talks to Postgres
# directly via asyncpg (see APIs/app/db.py), and every migration here is raw
# SQL via op.execute(). Alembic is used purely for revision ordering and the
# schema_migrations bookkeeping table it manages itself; nothing here ever
# autogenerates a diff.
target_metadata = None

# Same PG* env vars APIs/app/db.py already reads (default: this project's
# docker-compose Postgres), rather than a second hardcoded URL to drift from
# alembic.ini. psycopg2 (sync) is used here purely as alembic's own DBAPI —
# the running app still talks to Postgres over asyncpg; these are unrelated
# connections for unrelated purposes (migration tooling vs. runtime).
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


def _sqlalchemy_url() -> str:
    host = os.getenv("PGHOST", "localhost")
    port = os.getenv("PGPORT", os.getenv("POSTGRES_PORT", "5442"))
    user = os.getenv("PGUSER", os.getenv("POSTGRES_USER", "petfamily"))
    password = os.getenv("PGPASSWORD", os.getenv("POSTGRES_PASSWORD", "petfamily_dev_password"))
    dbname = os.getenv("PGDATABASE", os.getenv("POSTGRES_DB", "pet_family_memory"))
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{dbname}"


config.set_main_option("sqlalchemy.url", _sqlalchemy_url())

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
