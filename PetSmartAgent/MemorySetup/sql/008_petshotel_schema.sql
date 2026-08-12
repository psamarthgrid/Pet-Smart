-- PetsHotel (boarding) domain. See ../schema-design-orders-salon-petshotel.md §3.

CREATE SCHEMA IF NOT EXISTS petshotel;

CREATE TABLE petshotel.suites (
  suite_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  suite_name   TEXT NOT NULL,
  suite_type   TEXT,   -- 'standard' | 'deluxe' | 'suite'
  capacity     INTEGER NOT NULL DEFAULT 1,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE petshotel.packages (
  package_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tier            TEXT NOT NULL UNIQUE CHECK (tier IN ('bronze', 'silver', 'gold', 'platinum')),
  name            TEXT NOT NULL,
  description     TEXT,
  daily_rate      NUMERIC(10, 2) NOT NULL,
  perks           JSONB NOT NULL DEFAULT '[]'::jsonb,   -- e.g. ["daily photo", "extra playtime"]
  is_active       BOOLEAN NOT NULL DEFAULT true,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE petshotel.package_embeddings (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  package_id   UUID NOT NULL REFERENCES petshotel.packages(package_id) ON DELETE CASCADE,
  source_text  TEXT NOT NULL,
  metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
  embedding    vector(1536) NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_package_embeddings_package_id ON petshotel.package_embeddings(package_id);
CREATE INDEX idx_package_embeddings_hnsw ON petshotel.package_embeddings USING hnsw (embedding vector_cosine_ops);

-- Future inventory: one row per suite per night, not the booking itself.
-- pet_id is nullable — empty while 'available', set once a specific pet
-- occupies that night (the app layer sets it alongside the reservations row,
-- which also carries pet_id since a reservation can't be a 1:1 FK to a slot).
CREATE TABLE petshotel.slots (
  slot_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  suite_id     UUID NOT NULL REFERENCES petshotel.suites(suite_id) ON DELETE CASCADE,
  pet_id       UUID REFERENCES public.pets(pet_id) ON DELETE SET NULL,
  slot_date    DATE NOT NULL,
  status       TEXT NOT NULL DEFAULT 'available',   -- 'available'|'held'|'booked'|'blocked'
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (suite_id, slot_date)
);
CREATE INDEX idx_petshotel_slots_suite_id ON petshotel.slots(suite_id);
CREATE INDEX idx_petshotel_slots_pet_id ON petshotel.slots(pet_id);
CREATE INDEX idx_petshotel_slots_date ON petshotel.slots(slot_date);
CREATE INDEX idx_petshotel_slots_status ON petshotel.slots(status);

-- The booking. Spans a date range across one suite, so it is NOT a 1:1 FK to
-- a single slots row (a stay covers several nights) — see design doc.
-- "Past orders" = reservations with status = 'checked_out' (or
-- check_out_date in the past) — no separate history table.
CREATE TABLE petshotel.reservations (
  reservation_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id      UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
  pet_id            UUID NOT NULL REFERENCES public.pets(pet_id) ON DELETE CASCADE,
  suite_id          UUID NOT NULL REFERENCES petshotel.suites(suite_id),
  package_id        UUID NOT NULL REFERENCES petshotel.packages(package_id),
  check_in_date     DATE NOT NULL,
  check_out_date    DATE NOT NULL,
  status            TEXT NOT NULL DEFAULT 'reserved',   -- 'reserved'|'checked_in'|'checked_out'|'cancelled'|'no_show'
  total_price       NUMERIC(10, 2),
  notes             TEXT,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT chk_reservation_dates CHECK (check_out_date > check_in_date)
);
CREATE INDEX idx_reservations_household_id ON petshotel.reservations(household_id);
CREATE INDEX idx_reservations_pet_id ON petshotel.reservations(pet_id);
CREATE INDEX idx_reservations_suite_id ON petshotel.reservations(suite_id);
CREATE INDEX idx_reservations_status ON petshotel.reservations(status);
