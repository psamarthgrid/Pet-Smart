import { useState, useEffect } from 'react'
import { api } from '../lib/api'
import './SkillsPage.css'

// Mirrors APIs/app/skills_policy.py's DOMAINS_BY_SCOPE exactly — kept in
// sync by hand since the browser has no way to import that module.
const DOMAINS_BY_SCOPE = {
  pet: ['food', 'boarding', 'grooming', 'behavior'],
  household: ['food', 'communication']
}

function groupByDomain(skills) {
  const groups = {}
  for (const skill of skills) {
    ;(groups[skill.domain] ||= []).push(skill)
  }
  return groups
}

// `pets` comes in as a prop — App fetches the household's pets once and shares
// them with the sidebar, the chat header and the Pets page. This page used to
// fetch them a second time for its own pet dropdown.
export default function SkillsPage({ pets = [] }) {
  const [skills, setSkills] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [editingId, setEditingId] = useState(null)
  const [editText, setEditText] = useState('')

  const [expandedRevisionsId, setExpandedRevisionsId] = useState(null)
  const [revisions, setRevisions] = useState({})

  const [newScope, setNewScope] = useState('household')
  const [newDomain, setNewDomain] = useState(DOMAINS_BY_SCOPE.household[0])
  const [newPetId, setNewPetId] = useState('')
  const [newRuleText, setNewRuleText] = useState('')

  useEffect(() => {
    load()
  }, [])

  const load = async () => {
    try {
      setError('')
      setLoading(true)
      const skillsData = await api.listSkills()
      setSkills(Array.isArray(skillsData) ? skillsData : [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const petName = (petId) => pets.find((p) => p.pet_id === petId)?.name || petId

  const handleScopeChange = (scope) => {
    setNewScope(scope)
    setNewDomain(DOMAINS_BY_SCOPE[scope][0])
    setNewPetId('')
  }

  const handleTeach = async (e) => {
    e.preventDefault()
    try {
      setError('')
      const created = await api.teachSkill({
        scope: newScope,
        domain: newDomain,
        rule_text: newRuleText,
        pet_id: newScope === 'pet' ? newPetId : null
      })
      setSkills((prev) => [created, ...prev])
      setNewRuleText('')
      setNewPetId('')
    } catch (err) {
      setError(err.message)
    }
  }

  const startEdit = (skill) => {
    setEditingId(skill.skill_id)
    setEditText(skill.rule_text)
  }

  const saveEdit = async (skillId) => {
    try {
      setError('')
      const updated = await api.updateSkill(skillId, editText)
      setSkills((prev) => prev.map((s) => (s.skill_id === skillId ? { ...s, ...updated } : s)))
      setEditingId(null)
    } catch (err) {
      setError(err.message)
    }
  }

  const toggleImmutable = async (skill) => {
    try {
      setError('')
      const updated = await api.setSkillImmutable(skill.skill_id, !skill.immutable)
      setSkills((prev) => prev.map((s) => (s.skill_id === skill.skill_id ? { ...s, ...updated } : s)))
    } catch (err) {
      setError(err.message)
    }
  }

  const handleRevoke = async (skill) => {
    if (!window.confirm(`Revoke "${skill.rule_text}"? This can't be undone from here.`)) return
    try {
      setError('')
      const updated = await api.revokeSkill(skill.skill_id)
      setSkills((prev) => prev.map((s) => (s.skill_id === skill.skill_id ? { ...s, ...updated } : s)))
    } catch (err) {
      setError(err.message)
    }
  }

  const toggleRevisions = async (skillId) => {
    if (expandedRevisionsId === skillId) {
      setExpandedRevisionsId(null)
      return
    }
    setExpandedRevisionsId(skillId)
    if (!revisions[skillId]) {
      try {
        const data = await api.getSkillRevisions(skillId)
        setRevisions((prev) => ({ ...prev, [skillId]: Array.isArray(data) ? data : [] }))
      } catch (err) {
        setError(err.message)
      }
    }
  }

  if (loading) {
    return (
      <div className="skills-page">
        <div className="loading">Loading skills...</div>
      </div>
    )
  }

  const groups = groupByDomain(skills.filter((s) => s.status === 'active'))

  return (
    <div className="skills-page">
      <div className="skills-header">
        <h2>Skills</h2>
        <p className="skills-subtitle">
          Standing preferences the agent honors — advisory, not enforced by code. A skill you
          teach is locked to your own wording until you unlock it; one the agent teaches starts
          unlocked.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {Object.keys(groups).length === 0 ? (
        <div className="empty-state">No skills taught yet — add one below.</div>
      ) : (
        Object.entries(groups).map(([domain, domainSkills]) => (
          <section key={domain} className="domain-group">
            <h3 className="domain-title">{domain}</h3>
            <div className="skills-list">
              {domainSkills.map((skill) => (
                <div key={skill.skill_id} className="skill-card">
                  <div className="skill-main">
                    <div className="skill-badges">
                      <span className="scope-badge">{skill.scope === 'pet' ? petName(skill.pet_id) : 'Household'}</span>
                      <span className={`actor-badge actor-${skill.created_by_actor}`}>{skill.created_by_actor}</span>
                      <button
                        className={`lock-btn ${skill.immutable ? 'locked' : 'unlocked'}`}
                        onClick={() => toggleImmutable(skill)}
                        title={skill.immutable ? 'Locked — click to unlock' : 'Unlocked — click to lock'}
                      >
                        {skill.immutable ? '🔒' : '🔓'}
                      </button>
                    </div>

                    {editingId === skill.skill_id ? (
                      <div className="edit-row">
                        <textarea value={editText} onChange={(e) => setEditText(e.target.value)} />
                        <div className="edit-buttons">
                          <button className="save-btn" onClick={() => saveEdit(skill.skill_id)}>
                            Save
                          </button>
                          <button className="cancel-btn" onClick={() => setEditingId(null)}>
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="skill-text" onClick={() => startEdit(skill)}>
                        {skill.rule_text}
                      </p>
                    )}
                  </div>

                  <div className="skill-actions">
                    <button className="link-btn" onClick={() => toggleRevisions(skill.skill_id)}>
                      History
                    </button>
                    <button className="revoke-btn" onClick={() => handleRevoke(skill)}>
                      Revoke
                    </button>
                  </div>

                  {expandedRevisionsId === skill.skill_id && (
                    <div className="revisions-timeline">
                      {(revisions[skill.skill_id] || []).map((rev) => (
                        <div key={rev.revision_id} className="revision-row">
                          <span className={`revision-action action-${rev.action}`}>{rev.action}</span>
                          <span className="revision-actor">{rev.actor}</span>
                          <span className="revision-text">{rev.rule_text}</span>
                          <span className="revision-date">{new Date(rev.created_at).toLocaleString()}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        ))
      )}

      <section className="teach-section">
        <h3>Teach a new skill</h3>
        <form className="teach-form" onSubmit={handleTeach}>
          <label>
            Scope
            <select value={newScope} onChange={(e) => handleScopeChange(e.target.value)}>
              <option value="household">Household</option>
              <option value="pet">One pet</option>
            </select>
          </label>

          {newScope === 'pet' && (
            <label>
              Pet
              <select value={newPetId} onChange={(e) => setNewPetId(e.target.value)} required>
                <option value="">Select a pet...</option>
                {pets.map((p) => (
                  <option key={p.pet_id} value={p.pet_id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label>
            Domain
            <select value={newDomain} onChange={(e) => setNewDomain(e.target.value)}>
              {DOMAINS_BY_SCOPE[newScope].map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </label>

          <label>
            Rule, in your own words
            <textarea
              value={newRuleText}
              onChange={(e) => setNewRuleText(e.target.value)}
              placeholder="e.g. Bella = grain-free, never substitute"
              required
            />
          </label>

          <button type="submit" className="add-btn">
            Teach skill
          </button>
        </form>
      </section>
    </div>
  )
}
