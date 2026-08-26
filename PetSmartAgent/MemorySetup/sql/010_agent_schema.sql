-- Inner loop run state. See ../../src/INNER_LOOP.md (at the PetSmartAgent root).
--
-- This is the orchestrator's own bookkeeping — which run is active, what
-- tasks it planned, what's waiting on a human — as distinct from
-- public.event_log, which is the per-tool-call audit trail written by the
-- MCP layer. A task's `result` column IS its evidence (the tool's actual
-- response), so there's no FK back to event_log — see design doc for why.

CREATE SCHEMA IF NOT EXISTS agent;

CREATE TABLE agent.runs (
  run_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id    UUID REFERENCES public.households(household_id) ON DELETE CASCADE,
  goal            TEXT NOT NULL,                       -- the original one-sentence ask
  trigger_type    TEXT NOT NULL DEFAULT 'chat',         -- 'chat' | 'scheduled' | 'event'
  trigger_source  TEXT,                                 -- e.g. 'monthly_restock', or a channel id
  status          TEXT NOT NULL DEFAULT 'running',       -- 'running'|'awaiting_approval'|'completed'|'failed'|'cancelled'
  context         JSONB NOT NULL DEFAULT '{}'::jsonb,   -- snapshot of what the Context stage gathered
  final_response  TEXT,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at    TIMESTAMPTZ
);
CREATE INDEX idx_agent_runs_household_id ON agent.runs(household_id);
CREATE INDEX idx_agent_runs_status ON agent.runs(status);

CREATE TABLE agent.tasks (
  task_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id       UUID NOT NULL REFERENCES agent.runs(run_id) ON DELETE CASCADE,
  pet_id       UUID REFERENCES public.pets(pet_id) ON DELETE SET NULL,
  description  TEXT NOT NULL,                          -- "Top off Bella's Autoship order"
  tool_name    TEXT,                                    -- the MCP tool this task maps to
  tool_input   JSONB NOT NULL DEFAULT '{}'::jsonb,
  status       TEXT NOT NULL DEFAULT 'pending',          -- 'pending'|'in_progress'|'done'|'failed'|'awaiting_approval'|'skipped'
  result       JSONB,                                    -- the tool's actual response — the evidence backing any claim about this task
  sequence     INTEGER NOT NULL DEFAULT 0,                -- which Plan pass created this task, for ordering/iteration display
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_agent_tasks_run_id ON agent.tasks(run_id);
CREATE INDEX idx_agent_tasks_status ON agent.tasks(status);

-- The inner loop's side of the contract with the (not-yet-built) outer
-- loop's approval gate: it can only propose an action and record that it's
-- waiting — it never resolves this row itself. See "The boundary" doc.
CREATE TABLE agent.approvals (
  approval_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id        UUID NOT NULL REFERENCES agent.runs(run_id) ON DELETE CASCADE,
  task_id       UUID REFERENCES agent.tasks(task_id) ON DELETE CASCADE,
  reason        TEXT NOT NULL,                          -- e.g. "$86 charge crosses the $50 threshold"
  status        TEXT NOT NULL DEFAULT 'pending',          -- 'pending'|'approved'|'rejected'
  requested_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  resolved_at   TIMESTAMPTZ,
  resolved_by   TEXT                                     -- who approved/rejected; placeholder until the outer loop owns identity here
);
CREATE INDEX idx_agent_approvals_run_id ON agent.approvals(run_id);
CREATE INDEX idx_agent_approvals_status ON agent.approvals(status);
