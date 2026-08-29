import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal

import asyncpg

pool: asyncpg.Pool | None = None


def _json_default(value):
    """Handles the types that show up when a route stores a whole fetched
    row (e.g. gateway.resolve_pending_action saving an executor's result)
    back into another jsonb column — asyncpg decodes uuid/numeric/date
    columns into real Python objects, but plain json.dumps has no idea how
    to re-encode them. Verified against a real failure: saving a redemption
    result containing a UUID raised 'Object of type UUID is not JSON
    serializable' — the redemption had already gone through by that point,
    so this isn't cosmetic, it's what keeps a pending action from getting
    stuck un-resolved (and therefore re-runnable) after succeeding once."""
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _dumps(value) -> str:
    return json.dumps(value, default=_json_default)


async def _init_connection(conn: asyncpg.Connection) -> None:
    # asyncpg doesn't decode jsonb/json by default — wire up the codec so
    # routes get/pass plain Python dicts and lists, not raw JSON text.
    for type_name in ("jsonb", "json"):
        await conn.set_type_codec(
            type_name,
            encoder=_dumps,
            decoder=json.loads,
            schema="pg_catalog",
            format="text",
        )


def _connection_kwargs() -> dict:
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5442")),
        "user": os.getenv("PGUSER", "petfamily"),
        "password": os.getenv("PGPASSWORD", "petfamily_dev_password"),
        "database": os.getenv("PGDATABASE", "pet_family_memory"),
    }


async def connect() -> None:
    global pool
    pool = await asyncpg.create_pool(**_connection_kwargs(), min_size=1, max_size=10, init=_init_connection)


async def dedicated_connection() -> asyncpg.Connection:
    """A connection OUTSIDE the pool, for a caller that needs to hold one
    open indefinitely — currently just ws_manager's LISTEN.

    Not a pooled acquire: a LISTEN connection is held for the whole life of
    the process, and parking one of only ten pooled connections there
    permanently would quietly shrink the pool every request shares."""
    conn = await asyncpg.connect(**_connection_kwargs())
    await _init_connection(conn)
    return conn


async def disconnect() -> None:
    global pool
    if pool is not None:
        await pool.close()
        pool = None


async def fetch(query: str, *args) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(query, *args)
        return [dict(r) for r in rows]


async def fetchrow(query: str, *args) -> dict | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(query, *args)
        return dict(row) if row else None


async def execute(query: str, *args) -> str:
    async with pool.acquire() as conn:
        return await conn.execute(query, *args)


@asynccontextmanager
async def transaction():
    """Yields a raw asyncpg connection inside BEGIN/COMMIT (rolled back on
    any exception) — use for any multi-statement write that must not leave
    the DB half-applied (bookings, redemptions)."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            yield conn
