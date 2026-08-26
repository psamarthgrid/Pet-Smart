const API_BASE = 'http://localhost:4000'

export const getToken = () => localStorage.getItem('token')
export const setToken = (token) => localStorage.setItem('token', token)
export const clearToken = () => localStorage.removeItem('token')

export const getHouseholdId = () => localStorage.getItem('household_id')
export const setHouseholdId = (id) => localStorage.setItem('household_id', id)

export const getEmail = () => localStorage.getItem('email')
export const setEmail = (email) => localStorage.setItem('email', email)

const headers = () => {
  const token = getToken()
  return {
    'Content-Type': 'application/json',
    ...(token && { 'Authorization': `Bearer ${token}` })
  }
}

export const api = {
  async signup(email, password, name = '') {
    const res = await fetch(`${API_BASE}/auth/signup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, contact_name: name })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async login(email, password) {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async createRun(goal) {
    // Actually spawns the inner loop (see APIs' /agent/chat), not just a
    // bare DB row — POST /agent/runs by itself is the inner loop's own
    // plumbing and nothing ever picks it up if called directly.
    const res = await fetch(`${API_BASE}/agent/chat`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ goal })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async getRun(runId) {
    const res = await fetch(`${API_BASE}/agent/runs/${runId}`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async listRuns(limit = 20) {
    const res = await fetch(`${API_BASE}/agent/runs?limit=${limit}`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  // The full audit trail for one run: tasks (what it did) plus llm_calls
  // (what it was asked and what it answered) plus a timing summary.
  // Deliberately separate from getRun — the WebSocket broadcasts getRun's
  // payload on every state change, and prompts are far too big to ride along.
  async getRunTrace(runId) {
    const res = await fetch(`${API_BASE}/agent/runs/${runId}/trace`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async continueRun(runId, message) {
    const res = await fetch(`${API_BASE}/agent/runs/${runId}/continue`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ message })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async approveApproval(approvalId) {
    // Resolves the real gateway hold (executes the mutation), refreshes the
    // task's evidence, and resumes the run — not just a bookkeeping flag.
    const res = await fetch(`${API_BASE}/agent/approvals/${approvalId}/resolve`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ status: 'approved' })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async rejectApproval(approvalId) {
    const res = await fetch(`${API_BASE}/agent/approvals/${approvalId}/resolve`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ status: 'rejected' })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async getHouseholdPets() {
    const res = await fetch(`${API_BASE}/households/${getHouseholdId()}/pets`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  // --- Policy — see APIs/app/routers/gateway_admin.py. Every write here is
  // require_human_actor-gated server-side; there is no agent path to any of
  // these, by design (Policy vs Skill split).
  async getPolicy() {
    const res = await fetch(`${API_BASE}/gateway/policy`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async updatePolicy(fields) {
    const res = await fetch(`${API_BASE}/gateway/policy`, {
      method: 'PUT',
      headers: headers(),
      body: JSON.stringify(fields)
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async listToolRiskClasses() {
    const res = await fetch(`${API_BASE}/gateway/tool-risk-classes`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async createPolicyRule(rule) {
    const res = await fetch(`${API_BASE}/gateway/policy/rules`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify(rule)
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async deletePolicyRule(ruleId) {
    const res = await fetch(`${API_BASE}/gateway/policy/rules/${ruleId}`, {
      method: 'DELETE',
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  // --- Skills — see APIs/app/routers/skills.py. teach/update apply
  // immediately here (every call from this UI is a human token); revoke and
  // the immutable toggle are require_human_actor-gated the same way policy
  // writes are.
  async listSkills(params = {}) {
    const qs = new URLSearchParams(
      Object.fromEntries(Object.entries(params).filter(([, v]) => v != null))
    ).toString()
    const res = await fetch(`${API_BASE}/skills${qs ? `?${qs}` : ''}`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async teachSkill(payload) {
    const res = await fetch(`${API_BASE}/skills`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify(payload)
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async updateSkill(skillId, ruleText) {
    const res = await fetch(`${API_BASE}/skills/${skillId}`, {
      method: 'PATCH',
      headers: headers(),
      body: JSON.stringify({ rule_text: ruleText })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async setSkillImmutable(skillId, immutable) {
    const res = await fetch(`${API_BASE}/skills/${skillId}/immutable`, {
      method: 'PATCH',
      headers: headers(),
      body: JSON.stringify({ immutable })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async revokeSkill(skillId) {
    const res = await fetch(`${API_BASE}/skills/${skillId}/revoke`, {
      method: 'POST',
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async getSkillRevisions(skillId) {
    const res = await fetch(`${API_BASE}/skills/${skillId}/revisions`, {
      headers: headers()
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  }
}

export function connectWebSocket(runId, token, onMessage, onError) {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const ws = new WebSocket(`${protocol}//localhost:4000/ws/runs/${runId}?token=${encodeURIComponent(token)}`)

  ws.onopen = () => console.log('WebSocket connected')
  ws.onmessage = (e) => {
    try {
      const data = JSON.parse(e.data)
      onMessage(data)
    } catch (err) {
      console.error('Failed to parse WebSocket message:', err)
    }
  }
  ws.onerror = (err) => {
    console.error('WebSocket error:', err)
    onError?.(err)
  }

  return ws
}
