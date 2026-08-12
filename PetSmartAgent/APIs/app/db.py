import json
import os
from contextlib import asynccontextmanager

import asyncpg

pool: asyncpg.Pool | None = None


async def _init_connection(conn: asyncpg.Connection) -> None:
    # asyncpg doesn't decode jsonb/json by default — wire up the codec so
    # routes get/pass plain Python dicts and lists, not raw JSON text.
    for type_name in ("jsonb", "json"):
        await conn.set_type_codec(
            type_name,
            encoder=json.dumps,
            decoder=json.loads,
            schema="pg_catalog",
            format="text",
        )


async def connect() -> None:
    global pool
    pool = await asyncpg.create_pool(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5442")),
        user=os.getenv("PGUSER", "petfamily"),
        password=os.getenv("PGPASSWORD", "petfamily_dev_password"),
        database=os.getenv("PGDATABASE", "pet_family_memory"),
        min_size=1,
        max_size=10,
        init=_init_connection,
    )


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
