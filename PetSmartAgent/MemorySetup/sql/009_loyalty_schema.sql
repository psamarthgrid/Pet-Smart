-- Treats loyalty domain. See ../schema-design-orders-salon-petshotel.md §4.
--
-- public.households.treats_loyalty_id is the external member id for the
-- 70M+ member Treats program (per the core memory doc). This schema is the
-- operational side of that membership within this system: the current
-- points balance and the redemption history that moves it.

CREATE SCHEMA IF NOT EXISTS loyalty;

-- One row per household. points_balance is a cached/materialized value —
-- see design doc "Open questions" for how it's expected to stay in sync.
CREATE TABLE loyalty.accounts (
  household_id             UUID PRIMARY KEY REFERENCES public.households(household_id) ON DELETE CASCADE,
  points_balance           INTEGER NOT NULL DEFAULT 0 CHECK (points_balance >= 0),
  lifetime_points_earned   INTEGER NOT NULL DEFAULT 0,
  lifetime_points_redeemed INTEGER NOT NULL DEFAULT 0,
  tier_name                TEXT,   -- e.g. 'standard' | 'premier', if the program tiers members
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE loyalty.redemptions (
  redemption_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id        UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
  points_redeemed      INTEGER NOT NULL CHECK (points_redeemed > 0),
  reward_description   TEXT NOT NULL,   -- e.g. '$5 off next order'
  reference            JSONB NOT NULL DEFAULT '{}'::jsonb,   -- e.g. {"discount_code": "...", "order_id": "..."}
  status               TEXT NOT NULL DEFAULT 'fulfilled',   -- 'pending'|'fulfilled'|'cancelled'
  redeemed_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_redemptions_household_id ON loyalty.redemptions(household_id);
CREATE INDEX idx_redemptions_redeemed_at ON loyalty.redemptions(redeemed_at);
