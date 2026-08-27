import { useState, useEffect } from 'react'
import { WheatOff, Hotel, ShieldCheck, Sparkles, Scissors, MessageSquare } from 'lucide-react'
import { api } from '../lib/api'
import { deriveWorkflows, workflowBadge } from '../lib/workflows'
import './RightRail.css'

// The mock's right rail (#ch13b): ACTIVE SKILLS with pill toggles, then
// WORKFLOWS cards. Both are real data — the skills come from GET /skills, the
// workflows from run history (see lib/workflows.js).

// The mock picks an icon per skill by what the rule is about. `domain` is the
// column that already says that (skills_policy.DOMAINS_BY_SCOPE), so map on it
// rather than trying to read the rule text.
const DOMAIN_ICON = {
  food: WheatOff,
  boarding: Hotel,
  grooming: Scissors,
  behavior: ShieldCheck,
  communication: MessageSquare
}

export default function RightRail({ onNavigate, onRunGoal }) {
  const [skills, setSkills] = useState([])
  const [workflows, setWorkflows] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    load()
  }, [])

  const load = async () => {
    try {
      const [skillsData, runsData] = await Promise.all([api.listSkills(), api.listRuns(50)])
      setSkills((Array.isArray(skillsData) ? skillsData : []).filter((s) => s.status === 'active'))
      setWorkflows(deriveWorkflows(Array.isArray(runsData) ? runsData : []).slice(0, 3))
    } catch (err) {
      setError(err.message)
    }
  }

  // The mock's toggle. It drives `immutable` — "this is my wording, don't
  // touch it" — which is the only per-skill switch that exists; there is no
  // enable/disable, because an active skill is one the agent honors. Labelled
  // as locking rather than as on/off so the control doesn't imply otherwise.
  const toggleLock = async (skill) => {
    try {
      setError('')
      const updated = await api.setSkillImmutable(skill.skill_id, !skill.immutable)
      setSkills((prev) => prev.map((s) => (s.skill_id === skill.skill_id ? { ...s, ...updated } : s)))
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <aside className="right-rail">
      <div className="rail-heading">Active skills</div>

      {error && <div className="rail-error">{error}</div>}

      {skills.length === 0 ? (
        <div className="rail-empty">
          Nothing taught yet. Tell the agent how you like things done and it'll remember.
        </div>
      ) : (
        skills.slice(0, 6).map((skill) => {
          const Icon = DOMAIN_ICON[skill.domain] || Sparkles
          return (
            <div key={skill.skill_id} className="rail-skill">
              <span className="rail-skill-icon">
                <Icon size={16} />
              </span>
              <div className="rail-skill-text">{skill.rule_text}</div>
              <button
                className={`rail-toggle ${skill.immutable ? 'on' : ''}`}
                onClick={() => toggleLock(skill)}
                title={
                  skill.immutable
                    ? 'Locked to your wording — the agent can propose changes but not apply them'
                    : 'Unlocked — the agent may refine this wording'
                }
                aria-label={skill.immutable ? 'Locked' : 'Unlocked'}
              >
                <span className="rail-toggle-knob" />
              </button>
            </div>
          )
        })
      )}

      {skills.length > 0 && (
        <button className="rail-link" onClick={() => onNavigate('skills')}>
          Manage all skills
        </button>
      )}

      <div className="rail-heading spaced">Workflows</div>

      {workflows.length === 0 ? (
        <div className="rail-empty">Anything you ask for more than once shows up here.</div>
      ) : (
        workflows.map((wf) => {
          const badge = workflowBadge(wf)
          return (
            <button key={wf.key} className="rail-workflow" onClick={() => onRunGoal(wf.name)}>
              <span className="rail-workflow-name">{wf.name}</span>
              <span className={`rail-badge ${badge.tone}`}>{badge.text}</span>
            </button>
          )
        })
      )}

      {workflows.length > 0 && (
        <button className="rail-link" onClick={() => onNavigate('workflows')}>
          See all workflows
        </button>
      )}
    </aside>
  )
}
