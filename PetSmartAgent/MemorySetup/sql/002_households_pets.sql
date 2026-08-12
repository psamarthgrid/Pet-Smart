-- Household / Account — the root record, tied 1:1 to a Treats loyalty ID.
-- See: Pet Family Docs/memory/Pet Family - Memory & Context Data Model.md §3.1

CREATE TABLE households (
  household_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  treats_loyalty_id  TEXT UNIQUE,
  contact_name        TEXT,
  contact_email       TEXT,
  contact_phone       TEXT,
  payment_methods     JSONB NOT NULL DEFAULT '[]'::jsonb,  -- tokenized references only, never raw card data
  channel_prefs       JSONB NOT NULL DEFAULT '{}'::jsonb,  -- e.g. {"channel": "app", "notifications": {...}}
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Pet — one record per pet, the core unit the agent reasons about.
-- See: Pet Family Docs/memory/Pet Family - Memory & Context Data Model.md §3.2

CREATE TABLE pets (
  pet_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id        UUID NOT NULL REFERENCES households(household_id) ON DELETE CASCADE,
  name                 TEXT NOT NULL,
  species              TEXT NOT NULL,
  breed                TEXT,
  dob                  DATE,
  weight_kg            NUMERIC(6, 2),
  sex                  TEXT,
  spay_neuter_status   TEXT,
  microchip_id         TEXT,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_pets_household_id ON pets(household_id);
