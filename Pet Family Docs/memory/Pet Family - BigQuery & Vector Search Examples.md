# Pet Family Agent — BigQuery vs. Vector Search: What Each Actually Holds

**Note on sourcing:** as with the other doc in this folder, the source deck only names the services (BigQuery, Bigtable, Vertex AI Vector Search) — it gives no schema. Everything concrete below is a worked example from our conversation, meant to make the split tangible, not a confirmed design.

**The one-line split to keep in mind:** BigQuery/Bigtable store *facts you already know the shape of* (an allergy, a vaccine date, a subscription ID). Vector Search stores *things you'd want to find by meaning*, when the wording won't match exactly (an offhand remark, a vet's narrative note, a product description).

---

## 1. BigQuery — structured, queryable facts

One row per pet, using nested/repeated fields so the "pet → category → value" shape is contained inside a single row instead of spread across joined tables.

### Schema

```sql
CREATE TABLE pets (
  pet_id           STRING,
  household_id     STRING,
  name             STRING,
  species          STRING,
  breed            STRING,
  dob              DATE,
  weight_kg        FLOAT64,

  allergies        ARRAY<STRUCT<
                     allergen STRING,      -- 'grain', 'lactose'
                     source   STRING,      -- 'vet-confirmed' | 'owner-reported'
                     added_on TIMESTAMP
                   >>,

  dietary_prefs    ARRAY<STRUCT<
                     pref_type  STRING,    -- 'formula', 'flavor', 'brand'
                     pref_value STRING
                   >>,

  health_records   ARRAY<STRUCT<
                     record_type STRING,   -- 'vaccine', 'checkup'
                     value       STRING,   -- 'rabies'
                     record_date DATE,
                     source      STRING    -- 'banfield' (read-only, cached)
                   >>,

  boarding_prefs   STRUCT<
                     preferred_suite STRING,
                     notify_style    STRING,   -- 'photo_day_2'
                     notes           STRING
                   >,

  active_skills    ARRAY<STRUCT<
                     skill_id  STRING,
                     rule_text STRING       -- 'always grain-free'
                   >>
);
```

### Example row — Bella

```json
{
  "pet_id": "pet_bella",
  "household_id": "hh_9182",
  "name": "Bella",
  "species": "dog",
  "breed": "Labrador",
  "dob": "2021-03-14",
  "weight_kg": 24.5,
  "allergies": [
    { "allergen": "grain",   "source": "owner-reported", "added_on": "2026-06-01T10:00:00Z" },
    { "allergen": "lactose", "source": "vet-confirmed",  "added_on": "2025-11-20T00:00:00Z" }
  ],
  "dietary_prefs": [
    { "pref_type": "brand", "pref_value": "Blue Buffalo" }
  ],
  "health_records": [
    { "record_type": "vaccine", "value": "rabies", "record_date": "2026-02-10", "source": "banfield" }
  ],
  "boarding_prefs": {
    "preferred_suite": "suite_12",
    "notify_style": "photo_day_2",
    "notes": "gets anxious first night"
  },
  "active_skills": [
    { "skill_id": "sk_441", "rule_text": "Bella gets grain-free, always" }
  ]
}
```

One query (`SELECT * FROM pets WHERE pet_id = 'pet_bella'`) returns this whole subtree — matching the deck's "one lookup" detail. (The agent's actual request-time read would hit a fast mirror of this in Bigtable; BigQuery is the durable/historical/queryable copy.)

---

## 2. Vector Search — semantic memory

### What actually gets embedded

Anything where the *wording* is unpredictable and you want to retrieve it later by meaning, not by exact field match:

1. **Free-text observations from chat** — "Bella has been scratching a lot," "she seems tired lately"
2. **Unstructured vet narrative notes** — the parts of a health record that aren't a clean date/type (e.g. "mild dermatitis, monitor diet")
3. **Past conversation summaries** — so a later question can implicitly recall an earlier one
4. **Product catalog descriptions** — so "grain-free food" can match the right SKU semantically, not by exact keyword
5. *(possible, secondary use)* **Skill rule text** — so a new request can surface a relevant existing skill even if it's phrased differently than when it was taught

### What one entry actually contains

Each entry is **not** just a vector — it's a vector *plus* a metadata payload, because the numbers alone are meaningless to a human (and to the agent) without the text and identifiers attached.

```json
{
  "id": "obs_20260810_001",
  "embedding": [0.0123, -0.0871, 0.0456, 0.0219, -0.0033, "...", 0.0021],
  "metadata": {
    "pet_id": "pet_bella",
    "household_id": "hh_9182",
    "source_type": "chat_observation",
    "text": "Bella has been scratching a lot the past few days",
    "created_at": "2026-08-10T14:22:00Z"
  }
}
```

```json
{
  "id": "vetnote_bella_0007",
  "embedding": [0.0442, -0.0117, 0.0733, "...", -0.0198],
  "metadata": {
    "pet_id": "pet_bella",
    "household_id": "hh_9182",
    "source_type": "vet_note",
    "text": "Mild dermatitis observed on last visit; recommend monitoring diet, consider grain-free trial",
    "record_date": "2025-11-18",
    "source": "banfield"
  }
}
```

```json
{
  "id": "sku_gf_2201",
  "embedding": [-0.0056, 0.0289, -0.0341, "...", 0.0104],
  "metadata": {
    "source_type": "product_catalog",
    "text": "Blue Buffalo Grain-Free Chicken Formula, 24lb bag",
    "sku": "BB-GF-24"
  }
}
```

(Embeddings are typically hundreds to low-thousands of dimensions — shown truncated with `"..."` above; the actual numbers are never read directly by anything, human or LLM — they only drive the similarity search.)

### How retrieval actually plays out — "Bella is scratching a lot"

1. The new statement is embedded into a query vector.
2. Vector Search returns the nearest neighbors by similarity — likely surfacing the `vetnote_bella_0007` entry above (dermatitis note) even though neither statement uses the word "scratching" or "dermatitis" in common.
3. Results are filtered by `pet_id` / `household_id` metadata *before or alongside* the similarity ranking — this filter is what prevents one household's notes from ever surfacing in another's search. Unlike BigQuery's row-level security, this isn't automatic — it has to be applied explicitly on every query.
4. The agent gets back the **original text** of the top matches (from metadata), not the raw vectors — the LLM reasons over the retrieved sentences, never over numbers.

### The practical difference from BigQuery, restated

- Ask BigQuery: *"What are Bella's allergies?"* → exact field, exact answer.
- Ask Vector Search: *"Anything related to Bella scratching?"* → no exact field exists for that; it returns the closest-*meaning* notes on file, ranked, and it's the agent's job to judge whether any of them are actually relevant.
