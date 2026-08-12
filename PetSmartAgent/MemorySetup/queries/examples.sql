-- Example queries. Not auto-run — this folder is not mounted into the
-- container's init path. Run these by hand via `make psql`, adapting the
-- ids/parameters as needed.

-- 1. "Everything about Bella" in one round-trip (the doc's "one lookup" case).
--    In production this would be a single application-layer call that fans
--    out to each table below for the pet_id resolved from the household record.
SELECT
  p.*,
  (SELECT jsonb_agg(a) FROM pet_allergies a WHERE a.pet_id = p.pet_id) AS allergies,
  (SELECT jsonb_agg(d) FROM pet_dietary_prefs d WHERE d.pet_id = p.pet_id) AS dietary_prefs,
  (SELECT jsonb_agg(h) FROM pet_health_records h WHERE h.pet_id = p.pet_id) AS health_records,
  (SELECT to_jsonb(b) FROM pet_boarding_prefs b WHERE b.pet_id = p.pet_id) AS boarding_prefs,
  (SELECT jsonb_agg(s) FROM pet_subscriptions s WHERE s.pet_id = p.pet_id) AS active_subscriptions
FROM pets p
WHERE p.pet_id = '22222222-2222-2222-2222-222222222222';

-- 2. Task-scoped pulls (assembly step) — only fetch what the task needs.
--    Autoship top-off for Bella:
SELECT * FROM pet_dietary_prefs WHERE pet_id = '22222222-2222-2222-2222-222222222222';
SELECT * FROM pet_subscriptions WHERE pet_id = '22222222-2222-2222-2222-222222222222';

--    Boarding hold for Max:
SELECT * FROM pet_boarding_prefs WHERE pet_id = '33333333-3333-3333-3333-333333333333';
SELECT * FROM pet_booking_history WHERE pet_id = '33333333-3333-3333-3333-333333333333';

-- 3. Semantic search — "anything related to Bella scratching?"
--    Replace the embedding literal below with a real query embedding from
--    your embedding model (same dimension as memory_embeddings.embedding).
--    Tenant isolation is NOT automatic here (unlike row-level security on the
--    structured tables) — always filter by household_id/pet_id explicitly.
WITH query_vec AS (
  SELECT (SELECT array_agg(round((random() * 2 - 1)::numeric, 6)) FROM generate_series(1, 1536))::vector AS v
)
SELECT
  m.id,
  m.source_type,
  m.text,
  m.metadata,
  1 - (m.embedding <=> query_vec.v) AS similarity
FROM memory_embeddings m, query_vec
WHERE m.household_id = '11111111-1111-1111-1111-111111111111'
  AND m.pet_id = '22222222-2222-2222-2222-222222222222'
ORDER BY m.embedding <=> query_vec.v
LIMIT 5;

-- 4. Event log — replay/rollback a single action.
SELECT * FROM event_log
WHERE household_id = '11111111-1111-1111-1111-111111111111'
ORDER BY created_at DESC
LIMIT 20;
