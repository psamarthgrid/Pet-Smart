# Pet Family Agent — APIs

FastAPI service over the Postgres DB in `../MemorySetup`. One router per
domain, each filtering by `household_id`/`pet_id` as required — this is the
"pull data from the DB for the respective household/pet" layer that the MCP
server (`../MCP`) calls into.

**Every route below now requires a bearer token** (`Authorization: Bearer
<token>` from `POST /auth/login`) and enforces that any `household_id`/
`pet_id` involved actually belongs to that token — see `../GATEWAY.md` for
the full design. There is no unauthenticated route left except `/health`,
`/auth/signup`, and `/auth/login` themselves.

## Prerequisites

- `../MemorySetup` running (`cd ../MemorySetup && make up`) — this API reads
  the exact same Postgres container (`localhost:5442` by default).
- Python 3.12+ (needs modern `X | Y` union type syntax and asyncpg's async
  connection pooling).

## Setup

```bash
cd PetSmartAgent/APIs
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python run.py        # listens on :4000 by default
```

Or with the reload-on-change dev server: `.venv/bin/uvicorn app.main:app --reload --port 4000`.

Interactive API docs (FastAPI's built-in Swagger UI): `http://localhost:4000/docs`.

## Routes, by domain

All list endpoints return JSON arrays; all single-resource endpoints return
JSON objects or `404`. Write endpoints validate the body with `pydantic` and
return `422` with FastAPI's standard validation-error shape on bad input.
Query params and JSON body fields are all `snake_case`.

| Domain | Routes |
|---|---|
| Household / pet identity | `GET /households`, `GET /households/{id}`, `GET /households/{id}/pets` |
| Pet profile | `GET/PATCH /pets/{id}`, `GET/POST /pets/{id}/allergies`, `GET/POST /pets/{id}/medical-conditions`, `GET/POST /pets/{id}/medications`, `GET/POST /pets/{id}/behavioral-flags`, `GET /pets/{id}/health-records` (read-only) |
| Preferences | `GET/PATCH /pets/{id}/boarding-preferences`, `GET/PATCH /pets/{id}/grooming-preferences` |
| Autoship | `GET /pets/{id}/subscriptions`, `POST /pets/{id}/subscriptions/{subId}/expedite`, `POST /pets/{id}/subscriptions/{subId}/pause`, `PATCH /pets/{id}/dietary-preference` |
| Generic attributes | `GET/POST /pets/{id}/attributes` |
| Booking views | `GET /pets/{id}/booking-history`, `GET /pets/{id}/grooming-appointments`, `GET /pets/{id}/boarding-reservations` |
| Semantic memory | `GET /memory/search`, `POST /memory` |
| Food orders | `GET /food-orders/products` (search with `?q=`), `GET /food-orders/orders`, `GET /food-orders/orders/{id}` |
| Salon (grooming) | `GET /salon/services`, `GET /salon/services/search`, `GET /salon/availability`, `POST /salon/appointments`, `PATCH /salon/appointments/{id}/reschedule`, `POST /salon/appointments/{id}/cancel` |
| PetsHotel (boarding) | `GET /petshotel/packages`, `GET /petshotel/packages/search`, `GET /petshotel/availability`, `POST /petshotel/reservations`, `POST /petshotel/reservations/{id}/cancel` |
| Agent run state | `POST/GET /agent/runs`, `GET/PATCH /agent/runs/{id}`, `POST /agent/runs/{id}/tasks`, `PATCH /agent/tasks/{id}`, `POST /agent/runs/{id}/approvals`, `PATCH /agent/approvals/{id}` — the inner loop's (`../src`) own persisted run state, not agent-facing tools; see `../src/INNER_LOOP.md` |
| Loyalty | `GET /loyalty/{householdId}/balance`, `POST /loyalty/{householdId}/redeem` (write_financial — see Gateway below) |
| Event log | `POST /event-log`, `GET /event-log` (always scoped to the caller's own household) |
| Auth | `POST /auth/signup`, `POST /auth/login`, `GET /auth/me` — see `../GATEWAY.md` |
| Gateway / policy engine | `GET /gateway/pending-actions`, `POST /gateway/pending-actions/{id}/resolve` — see `../GATEWAY.md` |

## Semantic search endpoints

`/memory/search`, `/food-orders/products?q=`, `/salon/services/search`,
`/petshotel/packages/search` all embed the query text and rank by pgvector
cosine similarity. Without `OPENAI_API_KEY` set (see `.env.example`), search
uses a deterministic **placeholder** embedding (`app/embeddings.py`) —
functionally runnable end-to-end, but not actually semantic, matching the
same caveat noted on the seed data in `../MemorySetup`. Set
`OPENAI_API_KEY` for real semantic ranking.

## Booking transactions

`POST /salon/appointments` / `.../reschedule` / `.../cancel` and
`POST /petshotel/reservations` / `.../cancel` each run inside a single DB
transaction (`asyncpg` connection + `SELECT ... FOR UPDATE` on the
slot/inventory rows they touch), so two concurrent bookings can't
double-book the same slot or suite night.

## Auth & Gateway

`app/auth.py` (JWT issue/verify, password hashing, the `require_household`/
`require_pet` FastAPI dependencies added to every route) and
`app/gateway.py` (risk-class lookup, threshold check, the
approve/reject-and-execute pending-action flow) are the two new modules
behind all of this. `JWT_SECRET` in `.env` must be set — there's no
fallback, unlike the DB connection settings. Full design, verified
end-to-end test results, and the bugs found while building this in
`../GATEWAY.md`.

## Event log

`POST /event-log` writes directly to `public.event_log`. The MCP server
calls this once per tool invocation (success or failure) — this API itself
never calls it automatically, so any other caller hitting these routes
directly won't be logged unless it also calls `/event-log`.

## asyncpg param binding — two gotchas worth knowing if you extend this

- **`uuid`**: a plain Python `str` binds fine against a `uuid` column
  (asyncpg parses it), and malformed strings raise `asyncpg.DataError`
  client-side — caught by the global exception handler in `app/errors.py`
  and turned into a `400`.
- **`date` / `timestamptz`**: asyncpg's codecs for these do **not** parse
  ISO strings — not even with an explicit `::date`/`::timestamptz` cast in
  the SQL text. You must parse to a real `datetime.date`/`datetime.datetime`
  in Python first (see `app/routers/petshotel.py`, `app/routers/salon.py`).
  Passing a raw string raises `'str' object has no attribute 'toordinal'`
  (or similar) — a confusing error if you don't know this in advance.

## Known limitation

Demo/seed IDs from `../MemorySetup` (e.g. `11111111-1111-1111-1111-111111111111`)
are deliberately readable but not RFC 4122-compliant UUIDs (wrong variant
nibble) — this is a non-issue here since Python's `uuid`/asyncpg's UUID
parsing doesn't check variant bits the way some strict validators do.
