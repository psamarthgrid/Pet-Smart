-- Expanded demo data: more food-order/delivery history, more grooming/boarding
-- booking history, and several months of future petshotel/salon bookings that
-- occupy real slots (so availability-checking tools have something to bump
-- into, not just empty calendars) — plus a second household with a cat.
-- Tied to the household/pets seeded in 900_seed_example.sql / signed up via
-- cli.py signup. Safe to delete this file (or its rows) if not wanted.

-- ---------------------------------------------------------------------------
-- New household + cat (Lance). The household row itself and its auth.users
-- login were created via `cli.py signup lance.household@example.com ...`
-- (see MemorySetup/README.md's auth flow) — this only fills in the profile
-- and adds the pet, same as a real signup would prompt for next.
-- ---------------------------------------------------------------------------

UPDATE households
SET treats_loyalty_id = 'demo-hh-4471',
    contact_name = 'Lance Household',
    channel_prefs = '{"channel": "app"}'::jsonb
WHERE household_id = '42dae274-1d79-4f74-8406-de748beb9a3e';

INSERT INTO pets (pet_id, household_id, name, species, breed, dob, weight_kg, sex, spay_neuter_status)
VALUES
  ('44444444-4444-4444-4444-444444444444', '42dae274-1d79-4f74-8406-de748beb9a3e', 'Lance', 'cat', 'Domestic Shorthair', '2022-05-30', 4.8, 'male', 'neutered');

INSERT INTO pet_dietary_prefs (pet_id, pref_type, pref_value) VALUES
  ('44444444-4444-4444-4444-444444444444', 'brand', 'Purina Pro Plan');

INSERT INTO pet_attributes (pet_id, category, key, value) VALUES
  ('44444444-4444-4444-4444-444444444444', 'like', 'toy', 'crinkle balls'),
  ('44444444-4444-4444-4444-444444444444', 'note', NULL, 'indoor-only cat, skittish around new people');

-- ---------------------------------------------------------------------------
-- Food supplies (products) — round out the catalog with cat items (Lance
-- needs food/litter) and one more dog item, beyond 901_seed_food_orders.sql's
-- original two products.
-- ---------------------------------------------------------------------------

INSERT INTO food_orders.products (product_id, sku, name, brand, category, species_compatibility, description, price, attributes) VALUES
  ('c0000000-0000-0000-0000-000000000103', 'PP-CAT-16', 'Purina Pro Plan Chicken & Rice Formula, 16lb', 'Purina Pro Plan', 'food', ARRAY['cat'],
   'Dry cat food with real chicken as the first ingredient, plus probiotics for digestive health.', 39.99,
   '{"weight_options": ["7lb", "16lb"]}'::jsonb),
  ('c0000000-0000-0000-0000-000000000104', 'FS-LIT-25', 'Fresh Step Scented Clumping Cat Litter, 25lb', 'Fresh Step', 'supply', ARRAY['cat'],
   'Clumping clay litter with odor control.', 18.99, '{}'::jsonb),
  ('c0000000-0000-0000-0000-000000000105', 'TMP-CAT-TR', 'Temptations Classic Cat Treats, 3oz', 'Temptations', 'treat', ARRAY['cat'],
   'Crunchy outside, soft inside cat treats.', 3.49, '{}'::jsonb),
  ('c0000000-0000-0000-0000-000000000106', 'PED-DRY-30', 'Pedigree Complete Nutrition Adult Dry Dog Food, 30lb', 'Pedigree', 'food', ARRAY['dog'],
   'Complete and balanced dry dog food for adult dogs.', 32.99, '{"weight_options": ["15lb", "30lb"]}'::jsonb);

INSERT INTO food_orders.product_embeddings (product_id, source_text, embedding)
SELECT product_id, description,
       (SELECT array_agg(round((random() * 2 - 1)::numeric, 6)) FROM generate_series(1, 1536))::vector
FROM food_orders.products
WHERE product_id IN (
  'c0000000-0000-0000-0000-000000000103', 'c0000000-0000-0000-0000-000000000104',
  'c0000000-0000-0000-0000-000000000105', 'c0000000-0000-0000-0000-000000000106'
);

-- food_orders customer record for Max (existing household, no customer row
-- yet — 901_seed_food_orders.sql only created one for Bella/the household as
-- a whole) is unnecessary: customers is keyed by household_id, one per
-- household, already covers Max. Lance's household needs its own.
INSERT INTO food_orders.customers (customer_id, household_id, full_name, email, shipping_addresses)
VALUES (
  'c0000000-0000-0000-0000-000000000002',
  '42dae274-1d79-4f74-8406-de748beb9a3e',
  'Lance Household',
  'lance.household@example.com',
  '[{"label": "home", "line1": "77 Ocean Ave", "city": "Bentonville", "state": "AR", "zip": "72712"}]'::jsonb
);

-- ---------------------------------------------------------------------------
-- Food delivery history — past delivered orders (autoship history) and
-- upcoming orders with future expected_delivery_date, across all three pets.
-- ---------------------------------------------------------------------------

INSERT INTO food_orders.orders (order_id, household_id, customer_id, pet_id, order_type, autoship_id, status, total_amount, placed_at, expected_delivery_date, delivered_at) VALUES
  -- Bella's earlier autoship cycles (before the "10 days ago" one in 901).
  ('c0000000-0000-0000-0000-000000000202', '11111111-1111-1111-1111-111111111111', 'c0000000-0000-0000-0000-000000000001',
   '22222222-2222-2222-2222-222222222222', 'autoship', 'as_bella_001', 'delivered', 54.99,
   now() - interval '40 days', (now() - interval '33 days')::date, now() - interval '33 days'),
  ('c0000000-0000-0000-0000-000000000203', '11111111-1111-1111-1111-111111111111', 'c0000000-0000-0000-0000-000000000001',
   '22222222-2222-2222-2222-222222222222', 'one_time', NULL, 'delivered', 24.98,
   now() - interval '70 days', (now() - interval '65 days')::date, now() - interval '65 days'),
  -- Max: dry food autoship history + a one-time treat order.
  ('c0000000-0000-0000-0000-000000000204', '11111111-1111-1111-1111-111111111111', 'c0000000-0000-0000-0000-000000000001',
   '33333333-3333-3333-3333-333333333333', 'autoship', 'as_max_001', 'delivered', 32.99,
   now() - interval '5 days', (now() - interval '1 days')::date, now() - interval '1 days'),
  ('c0000000-0000-0000-0000-000000000205', '11111111-1111-1111-1111-111111111111', 'c0000000-0000-0000-0000-000000000001',
   '33333333-3333-3333-3333-333333333333', 'one_time', NULL, 'delivered', 12.49,
   now() - interval '35 days', (now() - interval '31 days')::date, now() - interval '31 days'),
  -- Lance: first order (food + litter), delivered, plus his autoship pipeline.
  ('c0000000-0000-0000-0000-000000000206', '42dae274-1d79-4f74-8406-de748beb9a3e', 'c0000000-0000-0000-0000-000000000002',
   '44444444-4444-4444-4444-444444444444', 'one_time', NULL, 'delivered', 58.98,
   now() - interval '9 days', (now() - interval '5 days')::date, now() - interval '5 days'),
  -- Upcoming deliveries (not yet delivered) — food delivery dates in the future.
  ('c0000000-0000-0000-0000-000000000207', '42dae274-1d79-4f74-8406-de748beb9a3e', 'c0000000-0000-0000-0000-000000000002',
   '44444444-4444-4444-4444-444444444444', 'autoship', 'as_lance_001', 'processing', 39.99,
   now() - interval '1 days', (now() + interval '10 days')::date, NULL),
  ('c0000000-0000-0000-0000-000000000208', '11111111-1111-1111-1111-111111111111', 'c0000000-0000-0000-0000-000000000001',
   '33333333-3333-3333-3333-333333333333', 'autoship', 'as_max_001', 'placed', 32.99,
   now(), (now() + interval '18 days')::date, NULL);

INSERT INTO food_orders.order_items (order_id, product_id, quantity, unit_price, line_total) VALUES
  ('c0000000-0000-0000-0000-000000000202', 'c0000000-0000-0000-0000-000000000101', 1, 54.99, 54.99),
  ('c0000000-0000-0000-0000-000000000203', 'c0000000-0000-0000-0000-000000000102', 2, 12.49, 24.98),
  ('c0000000-0000-0000-0000-000000000204', 'c0000000-0000-0000-0000-000000000106', 1, 32.99, 32.99),
  ('c0000000-0000-0000-0000-000000000205', 'c0000000-0000-0000-0000-000000000102', 1, 12.49, 12.49),
  ('c0000000-0000-0000-0000-000000000206', 'c0000000-0000-0000-0000-000000000103', 1, 39.99, 39.99),
  ('c0000000-0000-0000-0000-000000000206', 'c0000000-0000-0000-0000-000000000104', 1, 18.99, 18.99),
  ('c0000000-0000-0000-0000-000000000207', 'c0000000-0000-0000-0000-000000000103', 1, 39.99, 39.99),
  ('c0000000-0000-0000-0000-000000000208', 'c0000000-0000-0000-0000-000000000106', 1, 32.99, 32.99);

-- Autoship subscriptions for Max and Lance (Bella's already exists from 900_seed_example.sql).
INSERT INTO pet_subscriptions (pet_id, autoship_id, sku, next_ship_date, status) VALUES
  ('33333333-3333-3333-3333-333333333333', 'as_max_001', 'PED-DRY-30', current_date + 18, 'active'),
  ('44444444-4444-4444-4444-444444444444', 'as_lance_001', 'PP-CAT-16', current_date + 10, 'active');

-- ---------------------------------------------------------------------------
-- Grooming — more past (completed) history, plus future bookings spread
-- across the next few months that occupy real calendar_slots.
-- ---------------------------------------------------------------------------

INSERT INTO salon.calendar_slots (slot_id, groomer_id, pet_id, slot_start, slot_end, status) VALUES
  ('50000000-0000-0000-0000-000000000203', '50000000-0000-0000-0000-000000000001', '33333333-3333-3333-3333-333333333333',
   now() - interval '30 days', now() - interval '30 days' + interval '15 minutes', 'booked'),
  ('50000000-0000-0000-0000-000000000204', '50000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222',
   now() - interval '60 days', now() - interval '60 days' + interval '90 minutes', 'booked'),
  ('50000000-0000-0000-0000-000000000205', '50000000-0000-0000-0000-000000000001', '44444444-4444-4444-4444-444444444444',
   now() + interval '10 days', now() + interval '10 days' + interval '15 minutes', 'booked'),
  ('50000000-0000-0000-0000-000000000206', '50000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222',
   now() + interval '35 days', now() + interval '35 days' + interval '90 minutes', 'booked'),
  ('50000000-0000-0000-0000-000000000207', '50000000-0000-0000-0000-000000000001', '33333333-3333-3333-3333-333333333333',
   now() + interval '65 days', now() + interval '65 days' + interval '15 minutes', 'booked'),
  ('50000000-0000-0000-0000-000000000208', '50000000-0000-0000-0000-000000000001', '44444444-4444-4444-4444-444444444444',
   now() + interval '95 days', now() + interval '95 days' + interval '15 minutes', 'booked');

INSERT INTO salon.appointments (appointment_id, household_id, pet_id, slot_id, service_id, groomer_id, status, price_charged, groomer_notes, rating, booked_at, completed_at) VALUES
  ('50000000-0000-0000-0000-000000000303', '11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333',
   '50000000-0000-0000-0000-000000000203', '50000000-0000-0000-0000-000000000102', '50000000-0000-0000-0000-000000000001',
   'completed', 15.00, 'Quick and easy, no issues.', 4, now() - interval '35 days', now() - interval '30 days'),
  ('50000000-0000-0000-0000-000000000304', '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
   '50000000-0000-0000-0000-000000000204', '50000000-0000-0000-0000-000000000101', '50000000-0000-0000-0000-000000000001',
   'completed', 65.00, 'A bit matted behind the ears, extra brush-out needed.', 5, now() - interval '65 days', now() - interval '60 days'),
  ('50000000-0000-0000-0000-000000000305', '42dae274-1d79-4f74-8406-de748beb9a3e', '44444444-4444-4444-4444-444444444444',
   '50000000-0000-0000-0000-000000000205', '50000000-0000-0000-0000-000000000102', '50000000-0000-0000-0000-000000000001',
   'scheduled', NULL, NULL, NULL, now() - interval '2 days', NULL),
  ('50000000-0000-0000-0000-000000000306', '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
   '50000000-0000-0000-0000-000000000206', '50000000-0000-0000-0000-000000000101', '50000000-0000-0000-0000-000000000001',
   'scheduled', NULL, NULL, NULL, now() - interval '1 days', NULL),
  ('50000000-0000-0000-0000-000000000307', '11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333',
   '50000000-0000-0000-0000-000000000207', '50000000-0000-0000-0000-000000000102', '50000000-0000-0000-0000-000000000001',
   'scheduled', NULL, NULL, NULL, now(), NULL),
  ('50000000-0000-0000-0000-000000000308', '42dae274-1d79-4f74-8406-de748beb9a3e', '44444444-4444-4444-4444-444444444444',
   '50000000-0000-0000-0000-000000000208', '50000000-0000-0000-0000-000000000102', '50000000-0000-0000-0000-000000000001',
   'scheduled', NULL, NULL, NULL, now(), NULL);

-- ---------------------------------------------------------------------------
-- Boarding — extend petshotel.slots inventory out to ~120 days (903 only
-- covered Suite 12's first 10 days and never touched Suite 4's future
-- inventory), then book real date ranges across the next few months so
-- availability-checking tools see genuinely blocked slots, not an empty
-- calendar. Plus two more past (checked_out) stays for booking history.
-- ---------------------------------------------------------------------------

-- Suite 12: fill in day 10 through day 119 (0-9 already exist from 903).
-- ON CONFLICT DO NOTHING: a long-lived dev database can already have sparse
-- future rows from real app usage, not just the frozen 900s seed files.
INSERT INTO petshotel.slots (suite_id, slot_date, status)
SELECT '90000000-0000-0000-0000-000000000001', (current_date + i), 'available'
FROM generate_series(10, 119) AS i
ON CONFLICT (suite_id, slot_date) DO NOTHING;

-- Suite 4: had no future inventory at all yet — fill day 0 through 119.
INSERT INTO petshotel.slots (suite_id, slot_date, status)
SELECT '90000000-0000-0000-0000-000000000002', (current_date + i), 'available'
FROM generate_series(0, 119) AS i
ON CONFLICT (suite_id, slot_date) DO NOTHING;

-- Book real ranges spread across the next ~4 months, each backed by a
-- reservation. (Max's existing +4..+6 Suite 12 hold from 903 is untouched.)
UPDATE petshotel.slots SET status = 'booked', pet_id = '22222222-2222-2222-2222-222222222222'
  WHERE suite_id = '90000000-0000-0000-0000-000000000002' AND slot_date BETWEEN current_date + 15 AND current_date + 17;
UPDATE petshotel.slots SET status = 'booked', pet_id = '44444444-4444-4444-4444-444444444444'
  WHERE suite_id = '90000000-0000-0000-0000-000000000002' AND slot_date BETWEEN current_date + 40 AND current_date + 42;
UPDATE petshotel.slots SET status = 'booked', pet_id = '33333333-3333-3333-3333-333333333333'
  WHERE suite_id = '90000000-0000-0000-0000-000000000001' AND slot_date BETWEEN current_date + 50 AND current_date + 54;
UPDATE petshotel.slots SET status = 'booked', pet_id = '22222222-2222-2222-2222-222222222222'
  WHERE suite_id = '90000000-0000-0000-0000-000000000002' AND slot_date BETWEEN current_date + 80 AND current_date + 84;
UPDATE petshotel.slots SET status = 'booked', pet_id = '44444444-4444-4444-4444-444444444444'
  WHERE suite_id = '90000000-0000-0000-0000-000000000001' AND slot_date BETWEEN current_date + 100 AND current_date + 102;

INSERT INTO petshotel.reservations (reservation_id, household_id, pet_id, suite_id, package_id, check_in_date, check_out_date, status, total_price, notes) VALUES
  ('90000000-0000-0000-0000-000000000203', '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
   '90000000-0000-0000-0000-000000000002', '90000000-0000-0000-0000-000000000102',
   current_date + 15, current_date + 18, 'reserved', 180.00, 'Long weekend trip.'),
  ('90000000-0000-0000-0000-000000000204', '42dae274-1d79-4f74-8406-de748beb9a3e', '44444444-4444-4444-4444-444444444444',
   '90000000-0000-0000-0000-000000000002', '90000000-0000-0000-0000-000000000101',
   current_date + 40, current_date + 43, 'reserved', 135.00, 'First boarding stay — indoor-only cat, keep away from dog play areas.'),
  ('90000000-0000-0000-0000-000000000205', '11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333',
   '90000000-0000-0000-0000-000000000001', '90000000-0000-0000-0000-000000000103',
   current_date + 50, current_date + 55, 'reserved', 375.00, 'Family vacation week.'),
  ('90000000-0000-0000-0000-000000000206', '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
   '90000000-0000-0000-0000-000000000002', '90000000-0000-0000-0000-000000000104',
   current_date + 80, current_date + 84, 'reserved', 380.00, 'Platinum package, requested daily photo updates.'),
  ('90000000-0000-0000-0000-000000000207', '42dae274-1d79-4f74-8406-de748beb9a3e', '44444444-4444-4444-4444-444444444444',
   '90000000-0000-0000-0000-000000000001', '90000000-0000-0000-0000-000000000102',
   current_date + 100, current_date + 102, 'reserved', 180.00, 'Short stay while owner travels.'),
  -- Past (checked_out) stays, for booking history.
  ('90000000-0000-0000-0000-000000000208', '11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333',
   '90000000-0000-0000-0000-000000000002', '90000000-0000-0000-0000-000000000101',
   current_date - 45, current_date - 42, 'checked_out', 135.00, 'First stay for Max, went smoothly.'),
  ('90000000-0000-0000-0000-000000000209', '42dae274-1d79-4f74-8406-de748beb9a3e', '44444444-4444-4444-4444-444444444444',
   '90000000-0000-0000-0000-000000000002', '90000000-0000-0000-0000-000000000101',
   current_date - 10, current_date - 8, 'checked_out', 90.00, 'Settled in well for a first-time boarder.');
