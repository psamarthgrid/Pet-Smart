import { useState, useEffect } from 'react'
import { api } from '../lib/api'
import './PolicyPage.css'

// Only these two rule_types have a real checker wired into a route today
// (gateway.check_vaccination_requirement from petshotel.py, and forbid_tool
// via gateway.gate_action) — the other four have schema and API support but
// nothing yet calls a checker for them. Shown honestly in the UI rather than
// implying every row here actually blocks something.
const RULE_TYPES = [
  { value: 'require_vaccination', label: 'Require vaccination', enforced: true },
  { value: 'forbid_tool', label: 'Forbid a tool', enforced: true },
  { value: 'forbid_ingredient', label: 'Forbid an ingredient (allergen exclusion)', enforced: false },
  { value: 'require_species_match', label: 'Require species match', enforced: false },
  { value: 'gate_behavioral_flag', label: 'Gate on behavioral flag', enforced: false },
  { value: 'booking_horizon', label: 'Booking horizon limit', enforced: false }
]

// Mirrors gateway.policy_rules_pet_scope — these three require a pet_id, the
// other three must not carry one.
const PET_SCOPED_RULE_TYPES = ['forbid_ingredient', 'require_vaccination', 'gate_behavioral_flag']

function isEnforced(ruleType) {
  return RULE_TYPES.find((t) => t.value === ruleType)?.enforced ?? false
}

export default function PolicyPage() {
  const [policy, setPolicy] = useState(null)
  const [pets, setPets] = useState([])
  const [tools, setTools] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  const [thresholdUsd, setThresholdUsd] = useState('')
  const [thresholdPoints, setThresholdPoints] = useState('')
  const [autoAdapt, setAutoAdapt] = useState(false)

  const [newRuleType, setNewRuleType] = useState(RULE_TYPES[0].value)
  const [newRulePetId, setNewRulePetId] = useState('')
  const [newRuleRecordValue, setNewRuleRecordValue] = useState('rabies')
  const [newRuleToolNames, setNewRuleToolNames] = useState([])
  const [newRuleText, setNewRuleText] = useState('')

  useEffect(() => {
    load()
  }, [])

  const load = async () => {
    try {
      setError('')
      setLoading(true)
      const [policyData, petsData, toolsData] = await Promise.all([
        api.getPolicy(),
        api.getHouseholdPets(),
        api.listToolRiskClasses()
      ])
      setPolicy(policyData)
      setThresholdUsd(String(policyData.approval_threshold_usd))
      setThresholdPoints(String(policyData.approval_threshold_points))
      setAutoAdapt(policyData.auto_adapt_skills)
      setPets(Array.isArray(petsData) ? petsData : [])
      setTools(Array.isArray(toolsData) ? toolsData : [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const petName = (petId) => pets.find((p) => p.pet_id === petId)?.name || petId

  const handleSaveThresholds = async () => {
    try {
      setSaving(true)
      setError('')
      const updated = await api.updatePolicy({
        approval_threshold_usd: parseFloat(thresholdUsd),
        approval_threshold_points: parseInt(thresholdPoints, 10),
        auto_adapt_skills: autoAdapt
      })
      setPolicy((prev) => ({ ...prev, ...updated }))
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleAddRule = async (e) => {
    e.preventDefault()
    try {
      setError('')
      const config = {}
      if (newRuleType === 'require_vaccination') config.record_value = newRuleRecordValue
      if (newRuleType === 'forbid_tool') {
        config.tool_names = newRuleToolNames
        config.rule_text = newRuleText
      }
      const rule = await api.createPolicyRule({
        rule_type: newRuleType,
        pet_id: PET_SCOPED_RULE_TYPES.includes(newRuleType) ? newRulePetId : null,
        config
      })
      setPolicy((prev) => ({ ...prev, rules: [...prev.rules, rule] }))
      setNewRulePetId('')
      setNewRuleToolNames([])
      setNewRuleText('')
    } catch (err) {
      setError(err.message)
    }
  }

  const handleDeleteRule = async (ruleId) => {
    try {
      setError('')
      await api.deletePolicyRule(ruleId)
      setPolicy((prev) => ({ ...prev, rules: prev.rules.filter((r) => r.policy_rule_id !== ruleId) }))
    } catch (err) {
      setError(err.message)
    }
  }

  if (loading) {
    return (
      <div className="policy-page">
        <div className="loading">Loading policy...</div>
      </div>
    )
  }

  if (!policy) {
    return (
      <div className="policy-page">
        <div className="policy-header">
          <h2>Policy</h2>
        </div>
        <div className="error-banner">{error || 'Failed to load policy.'}</div>
      </div>
    )
  }

  return (
    <div className="policy-page">
      <div className="policy-header">
        <h2>Policy</h2>
        <p className="policy-subtitle">
          Real enforcement, at the moment an action would happen. There is no way for the agent to
          change anything on this page — only you can.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <section className="policy-section">
        <h3>Spending thresholds</h3>
        <div className="threshold-row">
          <label>
            Approval threshold (USD)
            <input
              type="number"
              min="0"
              step="0.01"
              value={thresholdUsd}
              onChange={(e) => setThresholdUsd(e.target.value)}
            />
          </label>
          <label>
            Approval threshold (points)
            <input
              type="number"
              min="0"
              step="1"
              value={thresholdPoints}
              onChange={(e) => setThresholdPoints(e.target.value)}
            />
          </label>
        </div>
        <label className="checkbox-row">
          <input type="checkbox" checked={autoAdapt} onChange={(e) => setAutoAdapt(e.target.checked)} />
          Let the agent refine skills it can already edit, without asking each time
        </label>
        <button className="save-btn" onClick={handleSaveThresholds} disabled={saving}>
          {saving ? 'Saving...' : 'Save'}
        </button>
      </section>

      <section className="policy-section">
        <h3>Rules</h3>
        {policy.rules.length === 0 ? (
          <div className="empty-state">No rules yet — add one below.</div>
        ) : (
          <div className="rules-list">
            {policy.rules.map((rule) => (
              <div key={rule.policy_rule_id} className="rule-card">
                <div className="rule-main">
                  <span className="rule-type">{RULE_TYPES.find((t) => t.value === rule.rule_type)?.label || rule.rule_type}</span>
                  {rule.pet_id && <span className="rule-pet">{petName(rule.pet_id)}</span>}
                  {!isEnforced(rule.rule_type) && <span className="not-enforced-tag">not yet enforced</span>}
                </div>
                <button className="remove-btn" onClick={() => handleDeleteRule(rule.policy_rule_id)}>
                  Remove
                </button>
              </div>
            ))}
          </div>
        )}

        <form className="add-rule-form" onSubmit={handleAddRule}>
          <h4>Add a rule</h4>
          <label>
            Rule type
            <select value={newRuleType} onChange={(e) => setNewRuleType(e.target.value)}>
              {RULE_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                  {!t.enforced ? ' (not yet enforced)' : ''}
                </option>
              ))}
            </select>
          </label>

          {PET_SCOPED_RULE_TYPES.includes(newRuleType) && (
            <label>
              Pet
              <select value={newRulePetId} onChange={(e) => setNewRulePetId(e.target.value)} required>
                <option value="">Select a pet...</option>
                {pets.map((p) => (
                  <option key={p.pet_id} value={p.pet_id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          {newRuleType === 'require_vaccination' && (
            <label>
              Required vaccine record value
              <input
                type="text"
                value={newRuleRecordValue}
                onChange={(e) => setNewRuleRecordValue(e.target.value)}
                placeholder="rabies"
              />
            </label>
          )}

          {newRuleType === 'forbid_tool' && (
            <>
              <label>
                Tools to forbid
                <select
                  multiple
                  value={newRuleToolNames}
                  onChange={(e) => setNewRuleToolNames(Array.from(e.target.selectedOptions, (o) => o.value))}
                  className="tool-multiselect"
                >
                  {tools.map((t) => (
                    <option key={t.tool_name} value={t.tool_name}>
                      {t.tool_name} ({t.risk_class})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Reason to show if this is ever hit
                <input
                  type="text"
                  value={newRuleText}
                  onChange={(e) => setNewRuleText(e.target.value)}
                  placeholder="e.g. Never auto-renew annual passes"
                />
              </label>
            </>
          )}

          <button type="submit" className="add-btn">
            Add rule
          </button>
        </form>
      </section>
    </div>
  )
}
