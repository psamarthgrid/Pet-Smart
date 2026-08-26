-- Login layer. See ../../GATEWAY.md (at the PetSmartAgent root).
--
-- One row per person who can log in; household_id is what every identity
-- check in the gateway (public.households already existed, this is what
-- lets a person actually prove they're allowed to act as one) resolves to.
-- Not unique per household — more than one person (e.g. both parents) can
-- log in as the same household.

CREATE SCHEMA IF NOT EXISTS auth;

CREATE TABLE auth.users (
  user_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id   UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
  email          TEXT NOT NULL UNIQUE,
  password_hash  TEXT NOT NULL,
  role           TEXT NOT NULL DEFAULT 'pet_parent',   -- 'pet_parent' | 'associate' | 'merchandiser'
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_login_at  TIMESTAMPTZ
);
CREATE INDEX idx_auth_users_household_id ON auth.users(household_id);
