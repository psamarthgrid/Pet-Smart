# Food Orders, Salon, PetsHotel & Loyalty — Schema Design

**Status:** our own design, not sourced from the deck — same caveat as the docs
in `Pet Family Docs/memory/`. Treat this as a working proposal.

## Why these live in the same database

`household_id` (and `pet_id`) needs to mean the same thing everywhere an
agent might touch — an order, a grooming appointment, a boarding reservation.
Postgres can't enforce a foreign key across two separate databases, so the
only way to make "household_id is consistent across schemas" actually
*enforced* rather than just a naming convention is to keep everything in one
database and use **Postgres schemas** (namespaces) to separate the domains:

- `public` — the core memory model (`households`, `pets`, ...) from the first
  setup pass
- `food_orders` — commerce
- `salon` — grooming
- `petshotel` — boarding
- `loyalty` — Treats points balance and redemptions

Every table below that's scoped to a household or pet has a real `FOREIGN
KEY` into `public.households(household_id)` / `public.pets(pet_id)`. There's
exactly one `households` table in the whole system; the other schemas never
duplicate it.

---

## 1. `food_orders`

```
customers ──1:1── public.households
products ──1:N── product_embeddings
orders ──N:1── customers, public.households, public.pets (optional)
orders ──1:N── order_items ──N:1── products
```

| Table | Purpose |
|---|---|
| `customers` | The commerce-side profile for a household (shipping addresses, tokenized default payment method). One per household — `household_id` is `UNIQUE`. Kept separate from `public.households` because it's owned/written by the order system, not the core memory model. |
| `products` | Catalog: SKU, brand, category, species compatibility, price, free-form `attributes` JSONB (e.g. `grain_free`, weight options). |
| `product_embeddings` | Vector rows for product descriptions (or title, or both — one product can have more than one embedded text). `vector(1536)` + HNSW index, same pattern as `public.memory_embeddings`. |
| `orders` | One row per order. `order_type` is `'one_time'` or `'autoship'`; `autoship_id` is a free-text link back to `public.pet_subscriptions.autoship_id` when applicable. `pet_id` is nullable — not every order is pet-specific. |
| `order_items` | Line items: product, quantity, unit price, line total. |

**Why a `customers` table separate from `households`:** the core memory
model's `households` row is the durable, cross-domain identity record. The
commerce system likely has its own account fields (shipping addresses,
saved-payment tokens) that change independently and aren't relevant to, say,
the grooming agent. Keeping them apart means the order system can evolve its
own customer fields without touching the shared identity table — but the
`UNIQUE household_id` FK means there's still exactly one commerce profile per
household.

---

## 2. `salon` (grooming)

```
groomers ──1:N── calendar_slots ──1:1── appointments
services ──1:N── service_embeddings
appointments ──N:1── public.households, public.pets, services, groomers
```

| Table | Purpose |
|---|---|
| `groomers` | Staff resource a slot belongs to. |
| `services` | Service catalog: Full Groom, Bath & Brush, Nail Trim — duration, price, species compatibility. |
| `service_embeddings` | Vector rows for service descriptions, same `vector(1536)` + HNSW pattern. |
| `calendar_slots` | The actual bookable calendar: one row per groomer per time window, `status` = `available` / `held` / `booked` / `blocked`. Carries a nullable `pet_id` — empty while `available`, set once held/booked for a specific pet. |
| `appointments` | The booking itself — 1:1 with a `calendar_slot` (`slot_id UNIQUE`), and carries its own `pet_id` (`NOT NULL`) so the booking record is self-sufficient without joining back to the slot. Carries `status`, and once done, `price_charged` / `groomer_notes` / `rating` / `completed_at`. |

**"Past orders/visits" is not a separate table** — it's
`appointments WHERE status = 'completed'` (or `slot_start` in the past via
the joined `calendar_slots` row). Splitting "the booking" from "the
historical record of what happened" would just duplicate pet/household/service
FKs for no benefit here; the appointment row already carries both the
schedule and, once it happens, the outcome.

---

## 3. `petshotel` (boarding)

```
suites ──1:N── slots (one row per suite per night)
packages ──1:N── package_embeddings
reservations ──N:1── public.households, public.pets, suites, packages
```

| Table | Purpose |
|---|---|
| `suites` | Physical inventory: suite name/type/capacity. |
| `packages` | The four tiers — `tier` is constrained to `bronze` / `silver` / `gold` / `platinum`, with `daily_rate` and a `perks` JSONB array. |
| `package_embeddings` | Vector rows per package (e.g. embedding the tier's description + perks list), so "what's a package with extra playtime and a daily photo" can resolve semantically to the right tier. |
| `slots` | Future inventory: one row per `(suite_id, slot_date)` — `status` = `available` / `held` / `booked` / `blocked`. This is *inventory*, not the booking. Carries a nullable `pet_id` — empty while `available`, set once a specific pet occupies that night. |
| `reservations` | The actual booking — carries its own `pet_id` (`NOT NULL`); `check_in_date` / `check_out_date` span multiple `slots` rows. **Not** a 1:1 FK to `slots` (a stay spans several nights); the app layer is responsible for flipping the covered `slots` rows to `booked` (and setting their `pet_id`) when a reservation is created, and back to `available`/`NULL` on cancellation. No DB trigger enforces this in v1 — noted as an open question below. |

**"Past orders" is `reservations WHERE status = 'checked_out'`** (or
`check_out_date` in the past) — same reasoning as the salon domain, no
separate history table.

**Why boarding uses per-night `slots` but grooming uses per-appointment
`calendar_slots` tied 1:1 to a booking:** grooming appointments are discrete,
short, single-resource bookings (one groomer, one hour) — a slot *is* the
appointment. Boarding stays span a date range across one suite — modeling
per-night inventory rows lets the system answer "is suite 12 free from the
10th to the 14th" without a bespoke range-overlap query, at the cost of the
reservation not being a clean 1:1 FK to a single slot row.

---

## 4. `loyalty` (Treats)

```
accounts ──1:1── public.households
redemptions ──N:1── public.households
```

| Table | Purpose |
|---|---|
| `accounts` | One row per household: `points_balance`, `lifetime_points_earned`, `lifetime_points_redeemed`, optional `tier_name`. `household_id` is the primary key — genuinely 1:1, unlike `food_orders.customers` which uses a `UNIQUE` FK on a separate surrogate key. |
| `redemptions` | History of redeem events: points spent, a human-readable reward description, a `reference` JSONB blob (discount code, related order, etc.), and `status` (`pending`/`fulfilled`/`cancelled`). |

`public.households.treats_loyalty_id` is the external member id for the
70M+ member Treats program (per the core memory doc) — that's the identity.
This schema is the operational side of the membership inside this system:
what the balance currently is and what's been redeemed against it.

**No separate "earn" ledger yet** — this was scoped to balance + redeems.
`points_balance` / `lifetime_points_earned` are expected to be incremented by
the application layer wherever points get awarded (e.g. on order delivery),
not derived from a transaction table. See open questions below for the
tradeoff this leaves on the table.

---

## Embedding pattern (repeated across all three domains)

Every `*_embeddings` table follows the same shape as `public.memory_embeddings`
from the core setup:

```sql
id           UUID PRIMARY KEY
<parent>_id  UUID REFERENCES <parent table>
source_text  TEXT        -- the exact text that was embedded
metadata     JSONB        -- anything else useful at retrieval time
embedding    vector(1536) -- same dimension as the rest of the system
created_at   TIMESTAMPTZ
```

Kept as separate tables (not a column on `products`/`services`/`packages`)
so a single product/service/package can have more than one embedded text
(e.g. title embedding + description embedding) without schema changes.

`vector(1536)` matches the dimension already chosen for `public.memory_embeddings`
— change all four tables together if the embedding model changes.

---

## Open questions

- Should `slots`/`calendar_slots` availability be enforced by a trigger when
  a reservation/appointment is made, instead of relying on the app layer to
  keep them in sync? Fine for a single-writer demo; a real concurrent booking
  system would want this enforced in the DB (e.g. an exclusion constraint on
  `(suite_id, daterange(check_in_date, check_out_date))`).
- `orders.autoship_id` and `public.pet_subscriptions.autoship_id` are both
  free text today — should be a real FK once autoship ownership (order system
  vs. core memory model) is settled.
- Do grooming/boarding need their own `customers`-style table (like
  `food_orders.customers`), or is `public.households` contact info sufficient
  for those domains? Left out for now since neither asked for shipping
  addresses or stored payment tokens the way commerce does.
- `loyalty.accounts.points_balance` has no ledger backing it — a bug in
  whatever code increments/decrements it silently corrupts the balance with
  no audit trail. If points-earning sources multiply (orders, referrals,
  promotions), worth adding a `loyalty.points_transactions` table (type
  `earn`/`redeem`/`adjustment`) and deriving the balance from it — `redemptions`
  would then just be the human-facing view of the `redeem` rows.
