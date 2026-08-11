# Pet Family Agent — Memory & Context Data Model

**Note on sourcing:** The source deck (`Pet Family Magazine.html`) only names the *services* behind "Context graph & assembly" — BigQuery, Vertex AI Vector Search, Bigtable — and gives one concrete data point: pet resolution happens "in one lookup." It does **not** specify an actual schema. Everything below is a reasonable extension of that, worked out in conversation, not a spec taken from the deck. Treat it as a starting proposal to validate in the scoping session, not a confirmed design.

---

## 1. What this memory is for

Every time the agent gets a request ("get us ready for the trip"), it needs to answer, in one fast round-trip: *who is this household, who are its pets, and what do we already know about each one that changes how the request should be carried out.* This document lays out what that "who/what we know" store contains and how it's organized — this is the thing the deck calls the **context graph**.

Important framing carried over from the last discussion: this is **not** a Neo4j-style graph database. Nothing here is stored or queried as literal nodes and edges. It's a set of structured records, organized to *feel* graph-shaped (household → pet → attributes) but retrieved as flat, targeted lookups.

---

## 2. The shape, at a glance

```
Household (1 Treats account)
 ├─ Pet: Bella
 │   ├─ Profile        (species, breed, DOB, weight...)
 │   ├─ Allergies       [grain, ...]
 │   ├─ Dietary prefs    [formula, flavor, brand...]
 │   ├─ Health / Vaccine records   (read-only, from vet partner)
 │   ├─ Boarding / Grooming prefs  (suite, photo-on-day-2, groomer...)
 │   ├─ Orders & subscriptions     (Autoship IDs, SKUs)
 │   └─ Skills taught about Bella  ("always grain-free")
 ├─ Pet: Max
 │   └─ (same categories)
 └─ Household-level skills          ("ask before any charge over $50")
```

Each box above is a **category**, not a graph node you traverse — the assembly step fetches the categories a given task needs (a food-reorder task needs Allergies + Dietary prefs + Orders; a vet-record pull needs only Health) rather than walking the whole tree every time.

---

## 3. Entity definitions — what each thing contains

### 3.1 Household / Account
The root record, tied 1:1 to a Treats loyalty ID.

| Field | Contents |
|---|---|
| `household_id` | Primary key |
| `treats_loyalty_id` | Link to the 70M+ member Treats program |
| `contact_info` | Name, email, phone (for approvals/notifications) |
| `payment_methods` | Tokenized reference only — never raw card data in this store |
| `pet_ids[]` | Pointer to each pet record below |
| `household_skills[]` | Rules taught at the account level, not tied to one pet (e.g. "ask before any charge over $50") |
| `channel_prefs` | App / web / chat-voice preference, notification settings |

### 3.2 Pet
One record per pet, the core unit the agent reasons about.

| Field | Contents |
|---|---|
| `pet_id` | Primary key |
| `household_id` | Back-link to owner |
| `name`, `species`, `breed`, `dob_or_age`, `weight` | Basic profile |
| `allergies[]` | e.g. `grain`, `lactose` — each with `source` (vet-confirmed vs. owner-reported), `added_on` |
| `dietary_prefs[]` | Preferred formula/flavor/brand, current Autoship SKU |
| `health_records[]` | Vaccine type, date, expiry, issuing vet — **read-only**, sourced externally (per the deck: vet data lives at a partner like Banfield, not Petsmart; this table mirrors/caches it, it doesn't own it) |
| `boarding_prefs` | Preferred PetsHotel suite, notification style ("photo on day two"), anxiety/behavior notes |
| `grooming_prefs` | Preferred groomer/store, style notes, frequency |
| `active_subscriptions[]` | Autoship subscription IDs, next-ship dates |
| `booking_history[]` | Past grooming/boarding bookings (structured, for pattern-matching — e.g. "no boarding history" as seen in the trip-prep example) |
| `pet_skills[]` | Skills taught specifically about this pet (see §3.3) |

### 3.3 Skill / Rule (the outer-loop object, per the deck's own "Skills" section)
This is the durable, user-taught rule object referenced throughout the deck.

| Field | Contents |
|---|---|
| `skill_id` | Primary key |
| `scope` | `household`, `pet`, or (for internal users) `merchandiser` / `ops-role` |
| `taught_by` | Role of the author: pet parent, associate, merchandiser |
| `rule_text` | The natural-language statement as taught, e.g. *"Bella gets grain-free, always — never suggest a substitute with grain."* |
| `structured_rule` | The parsed condition/action pair the inner loop actually executes against (e.g. `IF food_substitution AND contains(grain) THEN reject`) |
| `tightens_only` | Boolean/flag enforced by the Policy Engine — a skill can only add restriction, never relax the baseline policy |
| `channel_taught` | Where it was said (chat, voice, app) |
| `status` | active / paused / retired |
| `created_at` / `last_applied_at` | For the Skills UI panel and for audit/replay |

### 3.4 Interaction / Event Log
Not "memory" about the pet exactly, but the record that makes rollback and replay possible (per the deck's Observability section) — logged per individual tool call, not per whole conversation, so any single action can be undone independently.

---

## 4. Which store holds what

Mapping each category above onto the three services the deck actually names:

| Store | Holds | Why |
|---|---|---|
| **Bigtable** | The "hot" per-pet bundle: allergies, dietary prefs, active skills, current subscriptions | Needs to answer "everything about Bella" as a single fast key→value lookup — matches the deck's "one lookup" resolution |
| **BigQuery** | Historical/structured data: booking history, vaccine record cache, the household record, the skill registry's audit trail, the harness event log | SQL-queryable, supports row-level security for per-tenant isolation, good for analytics ("no boarding history for Max") and for the event log the deck describes reusing for replay |
| **Vertex AI Vector Search** | Embeddings of free-text notes, past chat turns, vet notes, product catalog — anything you'd want to match by *meaning* rather than by exact field | Used for fuzzy retrieval — e.g. matching "she's been itchy lately" to an allergy-relevant memory, or matching a product to a dietary restriction semantically |
| **Firestore** *(per the deck's own service map, under the outer loop)* | The Agent & Skill Registry itself — i.e., the canonical, namespaced list of which skills exist for which tenant | Separate from the *content* of a skill's effect on a pet's record — Firestore holds the registry entry; the pet record just references which skills apply to it |

---

## 5. How a request actually pulls from this (assembly step)

Using the deck's own trip-prep example as the walkthrough:

1. Request mentions "Bella and Max" → planner resolves both `pet_id`s from the household record in one Bigtable lookup.
2. Task-decomposition determines which categories are needed: Autoship top-off → pull `dietary_prefs` + `active_subscriptions` for Bella; boarding hold → pull `boarding_prefs` + `booking_history` for Max; vaccine pull → pull `health_records` for Bella only (read-only, single-use, per the deck's "one honest seam" callout).
3. Any relevant `pet_skills` are pulled alongside — this is how "Bella = grain-free" gets enforced automatically without the user restating it.
4. Nothing outside the categories the task actually touches gets fetched — this keeps the "one lookup" fast and keeps unrelated data out of the prompt context.

---

## 6. Isolation & governance (carried over from the deck's multi-tenancy section)

- **Row-level security** in BigQuery and **per-key scoping** in Bigtable ensure a session can only ever read its own household's records — this is where "one household's skills never leak into another's" is actually enforced at the data layer.
- **Skills only tighten, never loosen** — enforced by the Policy Engine reading `tightens_only` before letting a taught rule take effect, so a runtime-created memory entry can't be used to bypass a mandated approval threshold.
- **Read-only external data** (vaccine/health records) is cached, not owned — the design should make clear which fields are Petsmart-authoritative vs. mirrored from a partner, so nobody mistakes a stale cache for the source of truth.

---

## 7. Open questions for the scoping session

- Does the vaccine/health cache get refreshed on read (pull-through) or on a sync schedule (push from partner)? Affects staleness risk.
- How far back does `booking_history` / event log retain data, and does that interact with any pet-data retention policy?
- Where do *inferred* preferences (not explicitly taught as a skill, but noticed from order history) live — same `pet_skills` list with a different `source`, or a separate "suggested skill, unconfirmed" state?
