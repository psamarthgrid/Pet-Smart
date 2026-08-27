-- Bookable grooming inventory.
--
-- Until this file existed, salon.calendar_slots only ever received rows with
-- status='booked' (902_seed_salon.sql, 907_seed_expanded_demo.sql) — there was
-- no generator for AVAILABLE slots, unlike petshotel.slots which gets a rolling
-- window via generate_series in 903_seed_petshotel.sql. The consequence was
-- that /salon/availability (which filters status='available') returned an empty
-- list for every date, forever: the query was correct, the inventory simply
-- never existed. Every "book me a grooming appointment" request was therefore
-- unsatisfiable.
--
-- Generates a rolling ~90-day window of weekday business-hours slots at 30-min
-- granularity for each groomer. 30 minutes is the booking granularity, not the
-- service length — a 90-minute Full Groom occupies consecutive slots, which is
-- why the window is dense rather than one-slot-per-day.
--
-- Idempotent and non-destructive: the WHERE NOT EXISTS guard skips any slot
-- that would collide with a row already there, so re-running never duplicates
-- inventory and never overwrites a real booking. (calendar_slots has no unique
-- constraint on (groomer_id, slot_start), so this is a guard rather than an
-- ON CONFLICT clause.)

-- A second groomer, so "which groomer?" is a real choice with real options
-- rather than a question with one possible answer.
INSERT INTO salon.groomers (groomer_id, name, store_location)
SELECT '50000000-0000-0000-0000-000000000002', 'Priya S.', 'Bentonville, AR'
WHERE NOT EXISTS (
  SELECT 1 FROM salon.groomers WHERE groomer_id = '50000000-0000-0000-0000-000000000002'
);

INSERT INTO salon.calendar_slots (groomer_id, slot_start, slot_end, status)
SELECT
  g.groomer_id,
  candidate.slot_start,
  candidate.slot_start + interval '30 minutes',
  'available'
FROM salon.groomers g
CROSS JOIN (
  SELECT (current_date + d) + (t || ' hours')::interval AS slot_start
  FROM generate_series(0, 89) AS d
  -- 9am-4:30pm in 30-minute steps; 16.5 is the last start, ending at 5pm.
  CROSS JOIN generate_series(9.0, 16.5, 0.5) AS t
  -- Weekdays only. EXTRACT(ISODOW) is 1=Mon..7=Sun, so <= 5 excludes weekends.
  WHERE EXTRACT(ISODOW FROM (current_date + d)) <= 5
) AS candidate
WHERE NOT EXISTS (
  SELECT 1 FROM salon.calendar_slots existing
  WHERE existing.groomer_id = g.groomer_id
    AND existing.slot_start < candidate.slot_start + interval '30 minutes'
    AND existing.slot_end > candidate.slot_start
);
