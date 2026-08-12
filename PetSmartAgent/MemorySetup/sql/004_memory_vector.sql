-- Semantic memory — stands in for Vertex AI Vector Search.
-- Holds free-text you want to retrieve by *meaning*, not exact field match:
-- chat observations, vet narrative notes, conversation summaries, product
-- catalog blurbs, (later) skill rule text.
-- See: Pet Family Docs/memory/Pet Family - BigQuery & Vector Search Examples.md §2
--
-- IMPORTANT: vector(1536) matches OpenAI text-embedding-3-small / ada-002.
-- If you embed with a different model, change the dimension below BEFORE the
-- first `docker compose up` — init scripts only run once against an empty
-- data volume (see README "Changing the schema").

CREATE TABLE memory_embeddings (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id   UUID REFERENCES households(household_id) ON DELETE CASCADE,
  pet_id         UUID REFERENCES pets(pet_id) ON DELETE CASCADE,
  source_type    TEXT NOT NULL,   -- 'chat_observation' | 'vet_note' | 'conversation_summary' | 'product_catalog' | 'skill_rule_text'
  text           TEXT NOT NULL,
  metadata       JSONB NOT NULL DEFAULT '{}'::jsonb,
  embedding      vector(1536) NOT NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_memory_embeddings_household_id ON memory_embeddings(household_id);
CREATE INDEX idx_memory_embeddings_pet_id ON memory_embeddings(pet_id);
CREATE INDEX idx_memory_embeddings_source_type ON memory_embeddings(source_type);

-- HNSW + cosine distance for nearest-neighbor search. Always filter by
-- household_id/pet_id alongside the similarity query — unlike BigQuery's
-- row-level security, tenant isolation here is not automatic (see queries/examples.sql).
CREATE INDEX idx_memory_embeddings_hnsw
  ON memory_embeddings USING hnsw (embedding vector_cosine_ops);
