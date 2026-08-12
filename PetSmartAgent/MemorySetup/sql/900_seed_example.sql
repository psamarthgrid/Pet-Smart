-- Optional demo data mirroring the Bella/Max example in the docs, so a fresh
-- setup has something to query immediately. Safe to delete this file (or
-- TRUNCATE the tables) if you don't want demo rows.

INSERT INTO households (household_id, treats_loyalty_id, contact_name, contact_email, channel_prefs)
VALUES ('11111111-1111-1111-1111-111111111111', 'demo-hh-9182', 'Demo Household', 'demo@example.com', '{"channel": "app"}'::jsonb);

INSERT INTO pets (pet_id, household_id, name, species, breed, dob, weight_kg)
VALUES
  ('22222222-2222-2222-2222-222222222222', '11111111-1111-1111-1111-111111111111', 'Bella', 'dog', 'Labrador', '2021-03-14', 24.5),
  ('33333333-3333-3333-3333-333333333333', '11111111-1111-1111-1111-111111111111', 'Max',   'dog', 'Beagle',   '2020-07-02', 12.0);

INSERT INTO pet_allergies (pet_id, allergen, source, added_on) VALUES
  ('22222222-2222-2222-2222-222222222222', 'grain',   'owner-reported', '2026-06-01T10:00:00Z'),
  ('22222222-2222-2222-2222-222222222222', 'lactose', 'vet-confirmed',  '2025-11-20T00:00:00Z');

INSERT INTO pet_dietary_prefs (pet_id, pref_type, pref_value) VALUES
  ('22222222-2222-2222-2222-222222222222', 'brand', 'Blue Buffalo');

INSERT INTO pet_health_records (pet_id, record_type, value, record_date, source) VALUES
  ('22222222-2222-2222-2222-222222222222', 'vaccine', 'rabies', '2026-02-10', 'banfield');

INSERT INTO pet_boarding_prefs (pet_id, preferred_suite, notify_style, notes) VALUES
  ('22222222-2222-2222-2222-222222222222', 'suite_12', 'photo_day_2', 'gets anxious first night');

-- Matches the food_orders.orders autoship row for Bella (901_seed_food_orders.sql,
-- autoship_id = 'as_bella_001') — this is the record the expedite/pause tools act on.
INSERT INTO pet_subscriptions (pet_id, autoship_id, sku, next_ship_date, status) VALUES
  ('22222222-2222-2222-2222-222222222222', 'as_bella_001', 'BB-GF-24', current_date + 21, 'active');

-- Max has no boarding history yet — mirrors the "no boarding history" case in the trip-prep example.

-- One placeholder embedding so the vector index/query path can be exercised.
-- This is a RANDOM vector, not a real embedding — swap in actual model output
-- once an embedding pipeline exists.
INSERT INTO memory_embeddings (household_id, pet_id, source_type, text, metadata, embedding)
SELECT
  '11111111-1111-1111-1111-111111111111',
  '22222222-2222-2222-2222-222222222222',
  'chat_observation',
  'Bella has been scratching a lot the past few days',
  '{"demo": true}'::jsonb,
  (SELECT array_agg(round((random() * 2 - 1)::numeric, 6)) FROM generate_series(1, 1536))::vector;
