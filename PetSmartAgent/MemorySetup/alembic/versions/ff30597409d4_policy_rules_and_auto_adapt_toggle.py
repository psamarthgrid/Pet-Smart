"""policy rules and auto-adapt toggle

Revision ID: ff30597409d4
Revises: a57cea59468a
Create Date: 2026-08-25 17:50:08.425628

Policy vs Skill split (see /Users/psamarth/.claude/plans/
i-want-to-evaluate-partitioned-platypus.md): the docs' outer-loop/skills/02
files "Ask before charges over $50" as a household SKILL; here it — and
everything else with a real safety/financial consequence — is POLICY
instead: user-owned via a dedicated UI, with NO agent write path at all (no
MCP tool, no route an agent token can call — see APIs/app/auth.py's
require_human_actor). That is what replaces the docs' "tighten only, never
loosen" validator: the agent has no verb that reaches any table this
migration creates, so there is nothing to validate against loosening in the
first place.

gateway.household_policy already holds the two threshold columns
(approval_threshold_usd/points) from 012_gateway_schema.sql — this revision
only adds the toggle next to them, plus the non-threshold policy types the
Policy Set table in the plan calls out: allergen exclusion, species
incompatibility, vaccination prerequisite, behavioral-flag gate, booking
horizon, and forbid_tool (the only one of the six governance pieces that
gives write_operational tools a real gating path — see the plan's Phase 5).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ff30597409d4'
down_revision: Union[str, Sequence[str], None] = 'a57cea59468a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        -- The toggle governing whether an agent's OWN skill edits (never
        -- policy edits — no toggle affects that) apply immediately or land
        -- as 'proposed' — see 247f6a4b829d's skills.skills.immutable and
        -- APIs/app/skills_policy.py::assert_agent_may_edit. Lives on this
        -- row because it's already the household's one governance-settings
        -- record, and — like every column already here — is written only
        -- through a route gated by require_human_actor.
        ALTER TABLE gateway.household_policy
          ADD COLUMN auto_adapt_skills BOOLEAN NOT NULL DEFAULT false;
        """
    )

    op.execute(
        """
        -- Non-threshold policies. A closed whitelist of restrictive
        -- rule_type values — there is no 'permit_tool' or 'raise_threshold'
        -- counterpart, the same "unrepresentable, not just rejected" design
        -- as the threshold columns' own enforcement in APIs/app/gateway.py.
        -- pet_id is required for the three rule_types that are inherently
        -- per-pet (allergen exclusion, vaccination requirement, behavioral-
        -- flag gate — each pet has its own allergy list/vaccine records/
        -- flags) and forbidden for the three that are household-wide
        -- (species match and booking horizon apply generically to whatever
        -- pet_id the GATED CALL provides, not one fixed here; forbid_tool
        -- has no pet dimension at all). Note forbid_ingredient's allergen
        -- LIST itself still lives in public.pet_allergies and stays
        -- authoritative — this table only records that enforcement is on
        -- for that pet, never a duplicated copy of the list.
        CREATE TABLE gateway.policy_rules (
          policy_rule_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          household_id    UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
          pet_id          UUID REFERENCES public.pets(pet_id) ON DELETE CASCADE,
          rule_type       TEXT NOT NULL CHECK (rule_type IN (
                             'forbid_ingredient', 'require_species_match',
                             'require_vaccination', 'gate_behavioral_flag',
                             'booking_horizon', 'forbid_tool'
                           )),
          config          JSONB NOT NULL DEFAULT '{}'::jsonb,
          enabled         BOOLEAN NOT NULL DEFAULT true,
          created_by      UUID NOT NULL REFERENCES auth.users(user_id),
          created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

          CONSTRAINT policy_rules_pet_scope CHECK (
            (rule_type IN ('forbid_ingredient', 'require_vaccination', 'gate_behavioral_flag') AND pet_id IS NOT NULL) OR
            (rule_type IN ('require_species_match', 'booking_horizon', 'forbid_tool') AND pet_id IS NULL)
          )
        );
        CREATE INDEX idx_policy_rules_household ON gateway.policy_rules(household_id) WHERE enabled;
        CREATE INDEX idx_policy_rules_pet ON gateway.policy_rules(pet_id) WHERE enabled AND pet_id IS NOT NULL;
        CREATE INDEX idx_policy_rules_type ON gateway.policy_rules(household_id, rule_type) WHERE enabled;
        """
    )

    op.execute(
        """
        -- Append-only, for the same reason 012's pending_actions never
        -- overwrites a row in place: a policy that silently changed value
        -- is exactly what the (not-yet-built) audit-trail governance piece
        -- will need to replay. Covers both household_policy's threshold/
        -- toggle columns (field = column name, e.g. 'approval_threshold_usd')
        -- and policy_rules (field = 'policy_rules', policy_rule_id in
        -- new_value's own JSON) in one table rather than two, since both are
        -- "a human changed a policy setting" at the same grain.
        CREATE TABLE gateway.policy_revisions (
          revision_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          household_id   UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
          field          TEXT NOT NULL,
          old_value      JSONB,
          new_value      JSONB,
          actor_user_id  UUID NOT NULL REFERENCES auth.users(user_id),
          created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_policy_revisions_household ON gateway.policy_revisions(household_id);
        """
    )

    op.execute(
        """
        -- So the approval prompt can name the user's OWN rule back to them
        -- ('crosses the $20 limit you set') instead of a bare threshold
        -- number — see APIs/app/gateway.py::gate_financial_action. TEXT,
        -- not a policy_rules FK: a threshold crossing is reported by
        -- gateway.household_policy, which this column has no natural FK
        -- target for (household_policy's PK is household_id, already on
        -- this row) — freeform is simpler than a nullable-FK-to-either-table.
        ALTER TABLE gateway.pending_actions ADD COLUMN triggered_by_policy TEXT;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE gateway.pending_actions DROP COLUMN triggered_by_policy")
    op.execute("DROP TABLE gateway.policy_revisions")
    op.execute("DROP TABLE gateway.policy_rules")
    op.execute("ALTER TABLE gateway.household_policy DROP COLUMN auto_adapt_skills")
