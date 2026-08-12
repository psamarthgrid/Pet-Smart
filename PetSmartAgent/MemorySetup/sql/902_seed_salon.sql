-- Demo data for salon, tied to the household/pets seeded in 900_seed_example.sql.
-- Delete this file (or truncate the tables) if you don't want demo rows.

INSERT INTO salon.groomers (groomer_id, name, store_location) VALUES
  ('50000000-0000-0000-0000-000000000001', 'Jamie R.', 'Bentonville, AR');

INSERT INTO salon.services (service_id, name, description, duration_minutes, price, species_compatibility) VALUES
  ('50000000-0000-0000-0000-000000000101', 'Full Groom', 'Bath, haircut, nail trim, ear cleaning, and brush-out.', 90, 65.00, ARRAY['dog']),
  ('50000000-0000-0000-0000-000000000102', 'Nail Trim', 'Quick nail trim and file.', 15, 15.00, ARRAY['dog', 'cat']);

INSERT INTO salon.service_embeddings (service_id, source_text, embedding)
SELECT service_id, description,
       (SELECT array_agg(round((random() * 2 - 1)::numeric, 6)) FROM generate_series(1, 1536))::vector
FROM salon.services;

-- One past (completed) slot/appointment for Bella, one future (booked) slot/appointment for Max.
INSERT INTO salon.calendar_slots (slot_id, groomer_id, pet_id, slot_start, slot_end, status) VALUES
  ('50000000-0000-0000-0000-000000000201', '50000000-0000-0000-0000-000000000001', '22222222-2222-2222-2222-222222222222', now() - interval '14 days', now() - interval '14 days' + interval '90 minutes', 'booked'),
  ('50000000-0000-0000-0000-000000000202', '50000000-0000-0000-0000-000000000001', '33333333-3333-3333-3333-333333333333', now() + interval '5 days', now() + interval '5 days' + interval '15 minutes', 'booked');

INSERT INTO salon.appointments (appointment_id, household_id, pet_id, slot_id, service_id, groomer_id, status, price_charged, groomer_notes, rating, booked_at, completed_at) VALUES
  ('50000000-0000-0000-0000-000000000301', '11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
   '50000000-0000-0000-0000-000000000201', '50000000-0000-0000-0000-000000000101', '50000000-0000-0000-0000-000000000001',
   'completed', 65.00, 'Very well-behaved, no mats.', 5, now() - interval '20 days', now() - interval '14 days'),
  ('50000000-0000-0000-0000-000000000302', '11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333',
   '50000000-0000-0000-0000-000000000202', '50000000-0000-0000-0000-000000000102', '50000000-0000-0000-0000-000000000001',
   'scheduled', NULL, NULL, NULL, now() - interval '1 day', NULL);
