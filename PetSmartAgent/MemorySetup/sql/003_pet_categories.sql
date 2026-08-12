-- Per-pet category tables. Each one answers a narrow question ("what are Bella's
-- allergies?") so the assembly step can pull only the categories a given task
-- needs instead of loading everything about a pet.
-- See: Pet Family Docs/memory/Pet Family - Memory & Context Data Model.md §3.2
--      Pet Family Docs/tools/Pet Family - Tool & Field Names Reference.md

CREATE TABLE pet_allergies (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id      UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  allergen    TEXT NOT NULL,                            -- 'grain', 'lactose'
  source      TEXT NOT NULL CHECK (source IN ('vet-confirmed', 'owner-reported')),
  added_on    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_allergies_pet_id ON pet_allergies(pet_id);

CREATE TABLE pet_dietary_prefs (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id      UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  pref_type   TEXT NOT NULL,   -- 'formula' | 'flavor' | 'brand'
  pref_value  TEXT NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_dietary_prefs_pet_id ON pet_dietary_prefs(pet_id);

CREATE TABLE pet_medical_conditions (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id      UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  condition   TEXT NOT NULL,   -- 'diabetes', 'arthritis', ...
  source      TEXT,
  notes       TEXT,
  added_on    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_medical_conditions_pet_id ON pet_medical_conditions(pet_id);

CREATE TABLE pet_medications (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id      UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  medication  TEXT NOT NULL,
  dosage      TEXT,
  frequency   TEXT,
  source      TEXT,
  added_on    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_medications_pet_id ON pet_medications(pet_id);

CREATE TABLE pet_behavioral_flags (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id      UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  flag_text   TEXT NOT NULL,   -- 'reactive to other dogs', 'bites when nail-trimmed'
  severity    TEXT,            -- 'low' | 'medium' | 'high'
  source      TEXT,
  added_on    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_behavioral_flags_pet_id ON pet_behavioral_flags(pet_id);

-- Read-only mirror of vet-partner data (e.g. Banfield). This table caches the
-- record, it does not own it — do not treat it as Petsmart-authoritative.
CREATE TABLE pet_health_records (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id       UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  record_type  TEXT NOT NULL,   -- 'vaccine' | 'checkup'
  value        TEXT NOT NULL,   -- 'rabies'
  record_date  DATE,
  expiry_date  DATE,
  source       TEXT NOT NULL,   -- 'banfield'
  synced_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_health_records_pet_id ON pet_health_records(pet_id);
COMMENT ON TABLE pet_health_records IS
  'Read-only mirror of vet-partner data (e.g. Banfield). Petsmart is not the source of truth for these rows.';

CREATE TABLE pet_boarding_prefs (
  pet_id           UUID PRIMARY KEY REFERENCES pets(pet_id) ON DELETE CASCADE,
  preferred_suite  TEXT,
  notify_style     TEXT,    -- 'photo_day_2'
  notes            TEXT,
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE pet_grooming_prefs (
  pet_id             UUID PRIMARY KEY REFERENCES pets(pet_id) ON DELETE CASCADE,
  preferred_groomer  TEXT,
  style_notes        TEXT,
  frequency          TEXT,
  updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE pet_subscriptions (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id          UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  autoship_id     TEXT NOT NULL,
  sku             TEXT NOT NULL,
  next_ship_date  DATE,
  status          TEXT NOT NULL DEFAULT 'active',   -- active | paused | cancelled
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_subscriptions_pet_id ON pet_subscriptions(pet_id);

CREATE TABLE pet_booking_history (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id        UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  booking_type  TEXT NOT NULL,   -- 'grooming' | 'boarding'
  booking_date  DATE NOT NULL,
  details       JSONB NOT NULL DEFAULT '{}'::jsonb,
  status        TEXT NOT NULL,   -- 'completed' | 'cancelled' | 'no_show'
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_booking_history_pet_id ON pet_booking_history(pet_id);

-- Generic low-stakes bucket: likes, dislikes, personality notes, nicknames.
CREATE TABLE pet_attributes (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pet_id      UUID NOT NULL REFERENCES pets(pet_id) ON DELETE CASCADE,
  category    TEXT NOT NULL,   -- 'like' | 'dislike' | 'note' | 'nickname'
  key         TEXT,
  value       TEXT NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_pet_attributes_pet_id ON pet_attributes(pet_id);
