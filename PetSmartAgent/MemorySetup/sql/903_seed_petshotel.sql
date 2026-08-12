-- Demo data for petshotel, tied to the household/pets seeded in 900_seed_example.sql.
-- Delete this file (or truncate the tables) if you don't want demo rows.

INSERT INTO petshotel.suites (suite_id, suite_name, suite_type, capacity) VALUES
  ('90000000-0000-0000-0000-000000000001', 'Suite 12', 'deluxe', 1),
  ('90000000-0000-0000-0000-000000000002', 'Suite 4', 'standard', 1);

INSERT INTO petshotel.packages (package_id, tier, name, description, daily_rate, perks) VALUES
  ('90000000-0000-0000-0000-000000000101', 'bronze',   'Bronze Stay',   'Standard suite, daily walks, and fresh bedding.', 45.00, '["daily walk", "fresh bedding"]'::jsonb),
  ('90000000-0000-0000-0000-000000000102', 'silver',   'Silver Stay',   'Everything in Bronze plus one extra playtime session per day.', 60.00, '["daily walk", "fresh bedding", "extra playtime"]'::jsonb),
  ('90000000-0000-0000-0000-000000000103', 'gold',     'Gold Stay',     'Everything in Silver plus a daily photo update sent to the owner.', 75.00, '["daily walk", "fresh bedding", "extra playtime", "daily photo"]'::jsonb),
  ('90000000-0000-0000-0000-000000000104', 'platinum', 'Platinum Stay', 'Everything in Gold plus a deluxe suite and one-on-one enrichment time.', 95.00, '["daily walk", "fresh bedding", "extra playtime", "daily photo", "deluxe suite", "1:1 enrichment"]'::jsonb);

INSERT INTO petshotel.package_embeddings (package_id, source_text, embedding)
SELECT package_id, description || ' Perks: ' || (SELECT string_agg(value::text, ', ') FROM jsonb_array_elements_text(perks)),
       (SELECT array_agg(round((random() * 2 - 1)::numeric, 6)) FROM generate_series(1, 1536))::vector
FROM petshotel.packages;

-- Next 10 nights of inventory for Suite 12.
INSERT INTO petshotel.slots (suite_id, slot_date, status)
SELECT '90000000-0000-0000-0000-000000000001', (current_date + i), 'available'
FROM generate_series(0, 9) AS i;

-- Max's upcoming boarding hold (the trip-prep example) — Gold package, Suite 12.
UPDATE petshotel.slots
SET status = 'booked', pet_id = '33333333-3333-3333-3333-333333333333'
WHERE suite_id = '90000000-0000-0000-0000-000000000001'
  AND slot_date BETWEEN current_date + 4 AND current_date + 6;

INSERT INTO petshotel.reservations (reservation_id, household_id, pet_id, suite_id, package_id, check_in_date, check_out_date, status, total_price, notes) VALUES
  ('90000000-0000-0000-0000-000000000201', '11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333',
   '90000000-0000-0000-0000-000000000001', '90000000-0000-0000-0000-000000000103',
   current_date + 4, current_date + 7, 'reserved', 225.00, 'No boarding history for Max — first stay.');

-- A past (checked_out) stay for Bella, demonstrating "past orders".
INSERT INTO petshotel.reservations (reservation_id, household_id, pet_id, suite_id, package_id, check_in_date, check_out_date, status, total_price, notes) VALUES
  ('90000000-0000-0000-0000-000000000202', '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
   '90000000-0000-0000-0000-000000000002', '90000000-0000-0000-0000-000000000101',
   current_date - 30, current_date - 27, 'checked_out', 135.00, 'Anxious first night, settled by day two.');
