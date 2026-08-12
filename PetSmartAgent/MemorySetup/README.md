# Pet Family Agent — Memory DB Setup

Local Postgres + pgvector instance implementing the data model described in
`Pet Family Docs/memory/`. Runs on Docker, not GCP — this collapses the
deck's three-service split (Bigtable / BigQuery / Vertex AI Vector Search)
into one Postgres database, since pgvector gives us structured tables and
semantic vector search in the same engine.

Skills (`household_skills`, `pet_skills`, the skill registry) are **not**
included yet — those get designed and added once the skills themselves are
scoped, per the plan.

Four more domains — food orders, salon (grooming), PetsHotel (boarding), and
Treats loyalty — live in their own Postgres **schemas** (`food_orders`,
`salon`, `petshotel`, `loyalty`) in this same database, each with real foreign
keys back into `public.households` / `public.pets` so `household_id` stays
the one consistent identity key across every domain. Design rationale and
table-by-table detail:
[`schema-design-orders-salon-petshotel.md`](./schema-design-orders-salon-petshotel.md).

## Service mapping

| Doc's service | Here |
|---|---|
| Bigtable (hot per-pet lookup) | Same Postgres tables — indexed on `pet_id`/`household_id`, no separate hot store at this scale |
| BigQuery (structured/historical) | `households`, `pets`, and the `pet_*` category tables |
| Vertex AI Vector Search (semantic) | `memory_embeddings`, using pgvector's HNSW index |
| Firestore (skill registry) | Deferred — comes with the skills work |
| Event log (replay/rollback) | `event_log` |

## Prerequisites

- Docker Desktop running
- `docker compose` v2 (bundled with recent Docker Desktop)

## First-time setup

```bash
cd PetSmartAgent/MemorySetup
cp .env.example .env      # edit credentials if you want non-default ones
make up                   # or: docker compose up -d
```

The files in `sql/` run once, in filename order, against a **fresh** data
volume — that's how the official Postgres image's
`/docker-entrypoint-initdb.d` mechanism works. They will not re-run on a
container restart.

Check it came up healthy:

```bash
make status
make logs
```

Connect with `make psql`, or from any Postgres client:

```
host:     localhost
port:     5432 (or $POSTGRES_PORT)
db:       pet_family_memory
user/pw:  from your .env
```

## Schema files (`sql/`)

| File | Contents |
|---|---|
| `001_extensions.sql` | `vector`, `pgcrypto` |
| `002_households_pets.sql` | `households`, `pets` — the two root entities |
| `003_pet_categories.sql` | Allergies, dietary prefs, medical conditions, medications, behavioral flags, health records (read-only vet cache), boarding/grooming prefs, subscriptions, booking history, generic attributes |
| `004_memory_vector.sql` | `memory_embeddings` — pgvector table + HNSW index for semantic recall |
| `005_event_log.sql` | `event_log` — per-tool-call log for replay/rollback |
| `006_food_orders_schema.sql` | `food_orders` schema — `customers`, `products`, `product_embeddings`, `orders`, `order_items` |
| `007_salon_schema.sql` | `salon` schema — `groomers`, `services`, `service_embeddings`, `calendar_slots` (carries `pet_id`), `appointments` |
| `008_petshotel_schema.sql` | `petshotel` schema — `suites`, `packages` (bronze/silver/gold/platinum), `package_embeddings`, `slots` (carries `pet_id`), `reservations` |
| `009_loyalty_schema.sql` | `loyalty` schema — `accounts` (points balance), `redemptions` |
| `900_seed_example.sql` | Demo household + Bella/Max, matching the docs' worked examples. Delete this file (or truncate the tables) if you don't want demo rows. |
| `901_seed_food_orders.sql` | Demo customer/products/order for the seeded household |
| `902_seed_salon.sql` | Demo groomer/services/appointments (one past + completed, one upcoming) |
| `903_seed_petshotel.sql` | Demo suites/packages/reservations (Max's upcoming hold, Bella's past stay) |
| `904_seed_loyalty.sql` | Demo points balance + one redemption for the seeded household |

`queries/examples.sql` is **not** auto-run — it's a set of hand-run examples
(structured lookup, task-scoped pulls, semantic search, event log replay).
Run it via `make psql` and paste statements in as needed.

## Changing the schema

- Edit the relevant file under `sql/`.
- Since init scripts only run once per data volume, apply the change with:
  ```bash
  make reset     # docker compose down -v && docker compose up -d
  ```
  This **deletes all data** in the local container — fine for dev, not for
  anything you care about keeping.

## Embedding dimension

All embedding columns are `vector(1536)`, matching OpenAI's
`text-embedding-3-small` / `ada-002`: `memory_embeddings.embedding`,
`food_orders.product_embeddings.embedding`, `salon.service_embeddings.embedding`,
`petshotel.package_embeddings.embedding`. If your embedding pipeline uses a
different model, change the dimension in all four files **before** the first
`make up` (or `make reset` after editing) — they need to match each other.

## Tenant isolation

- Structured tables: enforced by foreign keys + always filtering by
  `household_id` in application queries. (Add Postgres row-level security
  policies later if this DB is ever shared across tenants at the connection
  level — not needed for a single local dev setup.)
- `memory_embeddings`: **not automatic** — every similarity query must filter
  by `household_id`/`pet_id` explicitly (see `queries/examples.sql` #3),
  otherwise one household's notes can surface in another's search results.
