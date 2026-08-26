-- The Tool Gateway's own state. See ../../GATEWAY.md (at the PetSmartAgent
-- root) and Pet Family Docs/outer-loop/gateway/.
--
-- This is deliberately separate from agent.runs/tasks/approvals
-- (MemorySetup/sql/010_agent_schema.sql, src/state/): agent.* is the inner
-- loop's own bookkeeping about a run it's orchestrating; gateway.* is the
-- enforcement mechanism's source of truth, and holds regardless of whether
-- an inner-loop run is even involved — a hypothetical direct API call would
-- be gated the exact same way.

CREATE SCHEMA IF NOT EXISTS gateway;

-- Doc 02 "Risk Class": which tools skip the policy/approval check entirely
-- (read_only), which are validated but never threshold-checked
-- (write_low_risk), which only matter if they involve a cost
-- (write_operational), and which always get checked against the threshold
-- (write_financial). Seeded once per tool in 906_seed_gateway.sql; a
-- missing row is treated as write_financial (fail closed, not open — see
-- app/gateway.py).
CREATE TABLE gateway.tool_risk_classes (
  tool_name   TEXT PRIMARY KEY,
  risk_class  TEXT NOT NULL CHECK (risk_class IN ('read_only', 'write_low_risk', 'write_operational', 'write_financial')),
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Doc 00 "$50 baseline, tighten only": one row per household. There is no
-- lower bound enforced at the DB layer (household_skills doesn't exist yet
-- — see src/INNER_LOOP.md's own deferral of skills) — app/gateway.py's
-- update path is where "tighten only, never loosen" actually gets enforced
-- once that exists to call it.
CREATE TABLE gateway.household_policy (
  household_id               UUID PRIMARY KEY REFERENCES public.households(household_id) ON DELETE CASCADE,
  approval_threshold_usd     NUMERIC(10, 2) NOT NULL DEFAULT 50,
  approval_threshold_points  INTEGER NOT NULL DEFAULT 500,
  updated_at                 TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Doc 00/01 "it pauses itself... until the person actually responds."
-- tool_name doubles as the dispatch key for re-running the actual action
-- once approved (see app/gateway.py) — one row per gated call, holding
-- everything needed to execute it for real later, since nothing executes
-- before this is approved.
CREATE TABLE gateway.pending_actions (
  pending_action_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id        UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
  tool_name            TEXT NOT NULL,
  tool_input           JSONB NOT NULL,
  amount               NUMERIC(10, 2),
  currency             TEXT,                            -- 'usd' | 'points'
  reason               TEXT NOT NULL,
  status               TEXT NOT NULL DEFAULT 'pending',   -- 'pending'|'approved'|'rejected'
  result               JSONB,                             -- populated once approved and actually executed
  requested_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  resolved_at          TIMESTAMPTZ,
  resolved_by          UUID REFERENCES auth.users(user_id)
);
CREATE INDEX idx_gateway_pending_actions_household_id ON gateway.pending_actions(household_id);
CREATE INDEX idx_gateway_pending_actions_status ON gateway.pending_actions(status);
