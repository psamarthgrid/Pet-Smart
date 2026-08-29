// Baked in at build time. The default keeps `npm run dev` and the old
// hand-started stack working unchanged; docker-compose.yml sets VITE_API_BASE
// so a deployed frontend can point at a real host instead of localhost.
// This is the ORIGIN THE BROWSER USES, not a compose service name — the
// browser is outside the compose network and cannot resolve `api`.
const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:4000'

// Login and signup live on their OWN listener, on its own network, so the
// agent has no host it can address that answers /auth/login at all — see
// APIs/app/main.py's auth_app and the network layout in docker-compose.yml.
// Defaults to API_BASE so the non-compose dev flow (one process serving
// app.main:app, which still mounts auth.router) keeps working unchanged.
const AUTH_BASE = import.meta.env.VITE_AUTH_BASE || API_BASE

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

// One fetch wrapper for the pet-profile block below. The older methods above
// each hand-roll their own fetch and are left exactly as they were — this
// exists because the Pets page needs two dozen near-identical calls, and
// twenty-four copies of the same four lines is the thing worth avoiding, not
// the four lines themselves.
//
// A 1:1 read (get_pet, get_pet_boarding_preferences, ...) legitimately answers
// `null` when the row doesn't exist yet — db.fetchrow returns None and FastAPI
// serializes that as JSON null, which is a real "nothing on file for this pet
// yet" answer the caller has to handle, not an error.
async function request(path, { method = 'GET', body } = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: headers(),
    ...(body !== undefined && { body: JSON.stringify(body) })
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export const api = {
  async signup(email, password, name = '') {
    const res = await fetch(`${AUTH_BASE}/auth/signup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, contact_name: name })
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  },

  async login(email, password) {
    const res = await fetch(`${AUTH_BASE}/auth/login`, {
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

  // --- Pet profile — see APIs/app/routers/pets.py. Every route there takes
  // Depends(require_pet), which confirms the pet belongs to the caller's own
  // household in the same lookup that confirms it exists, so there is no
  // household_id to pass here and no client-side ownership check to forget.
  //
  // All of this existed server-side well before the Pets page did; the UI
  // simply had no way to reach it. Nothing below needed a new endpoint.
  async getPet(petId) {
    return request(`/pets/${petId}`)
  },

  async updatePet(petId, fields) {
    // PATCH answers 400 on an empty body (listing the allowed fields), so
    // callers send only what actually changed — see UpdatePetProfile's
    // model_dump(exclude_unset=True) on the server.
    return request(`/pets/${petId}`, { method: 'PATCH', body: fields })
  },

  async getPetAllergies(petId) {
    return request(`/pets/${petId}/allergies`)
  },

  async addPetAllergy(petId, { allergen, source }) {
    return request(`/pets/${petId}/allergies`, { method: 'POST', body: { allergen, source } })
  },

  async getPetMedicalConditions(petId) {
    return request(`/pets/${petId}/medical-conditions`)
  },

  async addPetMedicalCondition(petId, { condition, source, notes }) {
    return request(`/pets/${petId}/medical-conditions`, { method: 'POST', body: { condition, source, notes } })
  },

  async getPetMedications(petId) {
    return request(`/pets/${petId}/medications`)
  },

  async addPetMedication(petId, { medication, dosage, frequency, source }) {
    return request(`/pets/${petId}/medications`, { method: 'POST', body: { medication, dosage, frequency, source } })
  },

  async getPetBehavioralFlags(petId) {
    return request(`/pets/${petId}/behavioral-flags`)
  },

  async addPetBehavioralFlag(petId, { flag_text, severity, source }) {
    return request(`/pets/${petId}/behavioral-flags`, { method: 'POST', body: { flag_text, severity, source } })
  },

  // Read-only by design — this is a cache of the vet partner's own records
  // (single-use, read-only in the service map), not something the household
  // edits. There is deliberately no write wrapper here to pair with it.
  async getPetHealthRecords(petId) {
    return request(`/pets/${petId}/health-records`)
  },

  async getPetBoardingPreferences(petId) {
    return request(`/pets/${petId}/boarding-preferences`)
  },

  async updatePetBoardingPreferences(petId, fields) {
    return request(`/pets/${petId}/boarding-preferences`, { method: 'PATCH', body: fields })
  },

  async getPetGroomingPreferences(petId) {
    return request(`/pets/${petId}/grooming-preferences`)
  },

  async updatePetGroomingPreferences(petId, fields) {
    return request(`/pets/${petId}/grooming-preferences`, { method: 'PATCH', body: fields })
  },

  async getPetSubscriptions(petId) {
    return request(`/pets/${petId}/subscriptions`)
  },

  async pausePetSubscription(petId, subscriptionId) {
    return request(`/pets/${petId}/subscriptions/${subscriptionId}/pause`, { method: 'POST' })
  },

  async expeditePetSubscription(petId, subscriptionId) {
    return request(`/pets/${petId}/subscriptions/${subscriptionId}/expedite`, { method: 'POST' })
  },

  async updatePetDietaryPreference(petId, { pref_type, pref_value }) {
    return request(`/pets/${petId}/dietary-preference`, { method: 'PATCH', body: { pref_type, pref_value } })
  },

  async getPetAttributes(petId, category) {
    const qs = category ? `?category=${encodeURIComponent(category)}` : ''
    return request(`/pets/${petId}/attributes${qs}`)
  },

  async setPetAttribute(petId, { category, key, value }) {
    return request(`/pets/${petId}/attributes`, { method: 'POST', body: { category, key, value } })
  },

  async getPetGroomingAppointments(petId) {
    return request(`/pets/${petId}/grooming-appointments`)
  },

  async getPetBoardingReservations(petId) {
    return request(`/pets/${petId}/boarding-reservations`)
  },

  async getPetBookingHistory(petId) {
    return request(`/pets/${petId}/booking-history`)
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
  // Derived from API_BASE rather than hardcoded, so the socket always lands
  // on the same host the REST calls do — they were previously able to drift.
  const wsBase = API_BASE.replace(/^http/, 'ws')
  const ws = new WebSocket(`${wsBase}/ws/runs/${runId}?token=${encodeURIComponent(token)}`)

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
