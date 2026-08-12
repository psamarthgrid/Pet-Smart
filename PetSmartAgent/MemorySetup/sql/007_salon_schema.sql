-- Salon (grooming) domain. See ../schema-design-orders-salon-petshotel.md §2.

CREATE SCHEMA IF NOT EXISTS salon;

CREATE TABLE salon.groomers (
  groomer_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name             TEXT NOT NULL,
  store_location   TEXT,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE salon.services (
  service_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name                     TEXT NOT NULL,   -- 'Full Groom', 'Bath & Brush', 'Nail Trim'
  description              TEXT,
  duration_minutes         INTEGER NOT NULL,
  price                    NUMERIC(10, 2) NOT NULL,
  species_compatibility    TEXT[],
  is_active                BOOLEAN NOT NULL DEFAULT true,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE salon.service_embeddings (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  service_id   UUID NOT NULL REFERENCES salon.services(service_id) ON DELETE CASCADE,
  source_text  TEXT NOT NULL,
  metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
  embedding    vector(1536) NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_service_embeddings_service_id ON salon.service_embeddings(service_id);
CREATE INDEX idx_service_embeddings_hnsw ON salon.service_embeddings USING hnsw (embedding vector_cosine_ops);

-- The bookable calendar: one row per groomer per time window. pet_id is
-- nullable — it's empty while the slot is 'available' and gets set as soon
-- as it's held/booked for a specific pet (ahead of/alongside the appointment
-- row, which also carries pet_id once it exists).
CREATE TABLE salon.calendar_slots (
  slot_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  groomer_id   UUID NOT NULL REFERENCES salon.groomers(groomer_id) ON DELETE CASCADE,
  pet_id       UUID REFERENCES public.pets(pet_id) ON DELETE SET NULL,
  slot_start   TIMESTAMPTZ NOT NULL,
  slot_end     TIMESTAMPTZ NOT NULL,
  status       TEXT NOT NULL DEFAULT 'available',   -- 'available'|'held'|'booked'|'blocked'
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT chk_slot_time CHECK (slot_end > slot_start)
);
CREATE INDEX idx_calendar_slots_groomer_id ON salon.calendar_slots(groomer_id);
CREATE INDEX idx_calendar_slots_pet_id ON salon.calendar_slots(pet_id);
CREATE INDEX idx_calendar_slots_start ON salon.calendar_slots(slot_start);
CREATE INDEX idx_calendar_slots_status ON salon.calendar_slots(status);

-- The booking itself. "Past visits" = appointments with status = 'completed'
-- (or slot_start in the past via the joined calendar_slots row) — no separate
-- history table, see design doc.
CREATE TABLE salon.appointments (
  appointment_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id     UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
  pet_id           UUID NOT NULL REFERENCES public.pets(pet_id) ON DELETE CASCADE,
  slot_id          UUID NOT NULL UNIQUE REFERENCES salon.calendar_slots(slot_id) ON DELETE CASCADE,
  service_id       UUID NOT NULL REFERENCES salon.services(service_id),
  groomer_id       UUID NOT NULL REFERENCES salon.groomers(groomer_id),
  status           TEXT NOT NULL DEFAULT 'scheduled',   -- 'scheduled'|'completed'|'cancelled'|'no_show'
  price_charged    NUMERIC(10, 2),
  groomer_notes    TEXT,
  rating           INTEGER CHECK (rating BETWEEN 1 AND 5),
  booked_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at     TIMESTAMPTZ,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_appointments_household_id ON salon.appointments(household_id);
CREATE INDEX idx_appointments_pet_id ON salon.appointments(pet_id);
CREATE INDEX idx_appointments_status ON salon.appointments(status);
