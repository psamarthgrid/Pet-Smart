"""skills schema

Revision ID: 247f6a4b829d
Revises: ff30597409d4
Create Date: 2026-08-25 17:50:08.650504

The third memory type — Pet Family Docs/outer-loop/skills/01: "a skill is
really the third type in that same family [alongside fact-type and
observation-type memory], not a separate concept." One polymorphic
skills.skills table, not household_skills + pet_skills: gather_context
(src/loop/context.py) wants household- and pet-scope rules in one query,
and splitting the table would make every read a UNION and every write path
duplicated.

Two deliberate omissions versus the plan's very first draft, both replaced
by the Policy vs Skill split (see ff30597409d4's docstring):
  - No `compiled_rule` column. Skills never reach the policy engine — they
    are Tier-1-contextual-only now, loaded into the planner's prompt
    (src/loop/plan.py) as advisory text, never checked by real code. There
    is nothing here for real code to check, so nothing to compile.
  - No `strength` (directive/preference) column and no tighten-only
    validation on skill edits. That enforcement question only existed
    because the original draft let deterministic (spending) skills reach
    the gateway; now that spending is policy, the only property an agent's
    skill edit needs is `immutable`, below — which is about auditability
    (can the household see what THEY taught, in their own words), not
    safety enforcement. See skills.skills.immutable's own comment.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '247f6a4b829d'
down_revision: Union[str, Sequence[str], None] = 'ff30597409d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS skills")

    op.execute(
        """
        CREATE TABLE skills.skills (
          skill_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),

          -- The docs' outer-loop/skills/04 sk_<scope>_<domain>_<slug>
          -- convention — kept visible, NOT the primary key:
          -- 'sk_household_spending_threshold' is the docs' own most common
          -- example and would collide across every household that taught
          -- it, on day one, if it were.
          skill_slug         TEXT NOT NULL,

          scope              TEXT NOT NULL CHECK (scope IN ('pet', 'household')),
          -- Always set, on both scopes — the tenant key every read filters
          -- on, so isolation never depends on parsing scope out of a
          -- polymorphic id the way the docs' own scope_id string would.
          household_id       UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
          -- Set iff scope = 'pet' — see skills_scope_pet below.
          pet_id              UUID REFERENCES public.pets(pet_id) ON DELETE CASCADE,

          domain             TEXT NOT NULL CHECK (domain IN (
                                'food', 'boarding', 'grooming', 'behavior', 'communication'
                              )),
          rule_text          TEXT NOT NULL,

          -- Auditability, not enforcement — a skill is advisory prompt text
          -- either way (see module docstring). This is about whether the
          -- HOUSEHOLD can trust that the Skills UI shows what they actually
          -- said: a human-taught row defaults immutable=true, so an
          -- agent's later "refinement" can't silently reword "never
          -- substitute grain" into "prefers grain-free" out from under the
          -- person who taught it. An agent-authored row (created_by_actor
          -- = 'agent') defaults immutable=false, since there's no human
          -- wording to protect yet — only the household can flip this
          -- either direction afterward (APIs/app/routers/skills.py's
          -- PATCH .../immutable, gated by require_human_actor same as
          -- every other write in this table an agent token cannot make).
          immutable          BOOLEAN NOT NULL,

          status             TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),

          -- Doc 00's three authoring roles, restated for scope: 'agent' is
          -- new here (the docs never anticipated the agent teaching its
          -- own skill from a repeated signal — outer-loop/skills/00's
          -- three rows are all human roles) and is exactly what
          -- assert_agent_may_edit / auto_adapt_skills gate.
          created_by_actor   TEXT NOT NULL CHECK (created_by_actor IN ('human', 'agent')),
          created_by_user_id UUID NOT NULL REFERENCES auth.users(user_id),

          created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
          revoked_at         TIMESTAMPTZ,
          revoked_by         UUID REFERENCES auth.users(user_id),

          CONSTRAINT skills_scope_pet CHECK (
            (scope = 'pet' AND pet_id IS NOT NULL) OR
            (scope = 'household' AND pet_id IS NULL)
          ),
          -- Doc 02: boarding/grooming/behavior are pet-level by nature;
          -- communication is inherently household-wide ("text, don't
          -- call" isn't a per-pet preference); food is the one domain the
          -- docs show at BOTH scopes ("Bella = grain-free" is per-pet,
          -- but a household could plausibly teach "always ask about new
          -- food brands" at the household level) — deliberately the only
          -- domain in both lists below, not an oversight.
          CONSTRAINT skills_domain_fits_scope CHECK (
            (scope = 'pet' AND domain IN ('food', 'boarding', 'grooming', 'behavior')) OR
            (scope = 'household' AND domain IN ('food', 'communication'))
          )
        );

        CREATE UNIQUE INDEX idx_skills_slug_unique
          ON skills.skills(scope, COALESCE(pet_id, household_id), skill_slug);
        CREATE INDEX idx_skills_household ON skills.skills(household_id) WHERE status = 'active';
        CREATE INDEX idx_skills_pet ON skills.skills(pet_id) WHERE status = 'active' AND pet_id IS NOT NULL;
        """
    )

    op.execute(
        """
        -- Append-only. 'proposed' (not just taught/updated/revoked) is what
        -- makes the auto-adapt-off path reviewable: an agent edit that
        -- didn't apply (immutable=true, or auto_adapt_skills=false) still
        -- writes a row here with the text it WOULD have applied, so the
        -- household's Skills UI can show "the agent suggested..." rather
        -- than the edit vanishing with no trace.
        CREATE TABLE skills.skill_revisions (
          revision_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          skill_id       UUID NOT NULL REFERENCES skills.skills(skill_id) ON DELETE CASCADE,
          action         TEXT NOT NULL CHECK (action IN ('taught', 'updated', 'revoked', 'proposed')),
          rule_text      TEXT,
          actor          TEXT NOT NULL CHECK (actor IN ('human', 'agent')),
          actor_user_id  UUID REFERENCES auth.users(user_id),
          created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_skill_revisions_skill ON skills.skill_revisions(skill_id);
        """
    )

    op.execute(
        """
        -- Doc 02's own "Skills (governance mechanism)" tool list names
        -- teach_skill/list_skills/revoke_skill/update_skill — revoke_skill
        -- is deliberately NOT implemented as an MCP tool (see MCP/app/
        -- tools/skills.py and the plan's Phase 6): the household revokes
        -- through the UI, gated the same require_human_actor way as every
        -- policy write, never through a tool an agent token could call.
        -- Without a row here, gateway.get_risk_class would fail these
        -- three closed to write_financial (012_gateway_schema.sql's
        -- fail-closed default) and list_skills would be threshold-checked
        -- as if it were a charge.
        INSERT INTO gateway.tool_risk_classes (tool_name, risk_class) VALUES
          ('list_skills', 'read_only'),
          ('teach_skill', 'write_low_risk'),
          ('update_skill', 'write_low_risk');
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM gateway.tool_risk_classes WHERE tool_name IN ('list_skills', 'teach_skill', 'update_skill')")
    op.execute("DROP TABLE skills.skill_revisions")
    op.execute("DROP TABLE skills.skills")
    op.execute("DROP SCHEMA skills")
