-- Interaction / Event Log — not memory about a pet, but the record that makes
-- rollback and replay possible. Logged per individual tool call, not per whole
-- conversation, so any single action can be undone independently.
-- See: Pet Family Docs/memory/Pet Family - Memory & Context Data Model.md §3.4

CREATE TABLE event_log (
  event_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id    UUID REFERENCES households(household_id) ON DELETE SET NULL,
  pet_id          UUID REFERENCES pets(pet_id) ON DELETE SET NULL,
  actor           TEXT NOT NULL,   -- 'agent' | 'pet_parent' | 'associate' | ...
  tool_name       TEXT,
  action          TEXT NOT NULL,
  input           JSONB NOT NULL DEFAULT '{}'::jsonb,
  output          JSONB NOT NULL DEFAULT '{}'::jsonb,
  status          TEXT NOT NULL DEFAULT 'success',   -- 'success' | 'failed' | 'rolled_back'
  rolled_back_at  TIMESTAMPTZ,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_event_log_household_id ON event_log(household_id);
CREATE INDEX idx_event_log_pet_id ON event_log(pet_id);
CREATE INDEX idx_event_log_created_at ON event_log(created_at);

COMMENT ON TABLE event_log IS
  'Per-tool-call log enabling replay/rollback of individual actions (not per-conversation).';
