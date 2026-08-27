import { useState, useEffect } from 'react'
import { Dog, Cat, Plus, Stethoscope, Sparkles, Lock } from 'lucide-react'
import { api } from '../lib/api'
import { petTintIndex, isCat, petSubtitle } from '../lib/pets'
import './PetsPage.css'

// A profile page per pet, backed entirely by endpoints that already existed in
// APIs/app/routers/pets.py — the browser simply had no route to them before.
// Nothing here needed a new endpoint or a migration.
//
// Editing follows the click-to-edit / Save-Cancel interaction SkillsPage
// already uses for rule_text, rather than introducing a second editing idiom
// in the same app.

// PATCH /pets/{id} accepts exactly these (UpdatePetProfile). Anything else in
// the body is rejected, so the form is driven off this list rather than off
// whatever columns the GET happens to return.
const PROFILE_FIELDS = [
  { key: 'name', label: 'Name', type: 'text' },
  { key: 'breed', label: 'Breed', type: 'text' },
  { key: 'dob', label: 'Date of birth', type: 'date' },
  { key: 'weight_kg', label: 'Weight (kg)', type: 'number' },
  { key: 'sex', label: 'Sex', type: 'select', options: ['', 'male', 'female'] },
  {
    key: 'spay_neuter_status',
    label: 'Spayed / neutered',
    type: 'select',
    options: ['', 'spayed', 'neutered', 'intact', 'unknown']
  },
  { key: 'microchip_id', label: 'Microchip ID', type: 'text' }
]

function dateOnly(value) {
  // dob comes back as a full ISO timestamp but the input needs YYYY-MM-DD.
  if (!value) return ''
  return String(value).slice(0, 10)
}

/** Card of editable profile fields. Sends only what changed — PATCH answers
 * 400 on an empty body, and an unchanged field has no business being written
 * back anyway. */
function ProfileCard({ pet, onSave, error }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState({})
  const [saving, setSaving] = useState(false)

  const startEdit = () => {
    setDraft(
      Object.fromEntries(
        PROFILE_FIELDS.map(({ key, type }) => [key, type === 'date' ? dateOnly(pet[key]) : (pet[key] ?? '')])
      )
    )
    setEditing(true)
  }

  const save = async () => {
    const changed = {}
    for (const { key, type } of PROFILE_FIELDS) {
      const current = type === 'date' ? dateOnly(pet[key]) : (pet[key] ?? '')
      const next = draft[key]
      if (String(next) === String(current)) continue
      if (next === '') continue // clearing a field isn't something this form offers
      changed[key] = type === 'number' ? Number(next) : next
    }
    if (Object.keys(changed).length === 0) {
      setEditing(false)
      return
    }
    setSaving(true)
    const ok = await onSave(changed)
    setSaving(false)
    if (ok) setEditing(false)
  }

  return (
    <div className="card">
      <div className="card-title">
        Details
        {!editing && (
          <button className="card-title-action" onClick={startEdit}>
            Edit
          </button>
        )}
      </div>

      {error && <div className="inline-error">{error}</div>}

      {editing ? (
        <>
          <div className="field-grid">
            {PROFILE_FIELDS.map(({ key, label, type, options }) => (
              <label key={key} className="field">
                <span className="field-label">{label}</span>
                {type === 'select' ? (
                  <select value={draft[key]} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}>
                    {options.map((o) => (
                      <option key={o} value={o}>
                        {o || '—'}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type={type}
                    step={type === 'number' ? '0.1' : undefined}
                    value={draft[key]}
                    onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                  />
                )}
              </label>
            ))}
          </div>
          <div className="edit-actions">
            <button className="btn-primary" onClick={save} disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button className="btn-ghost" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <div className="field-grid">
          {PROFILE_FIELDS.map(({ key, label, type }) => (
            <div key={key} className="field">
              <span className="field-label">{label}</span>
              <span className="field-value">
                {type === 'date' ? dateOnly(pet[key]) || '—' : (pet[key] ?? '—')}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/** Append-only list with an add form — the shape every append-only pet
 * endpoint shares (allergies, conditions, medications, behavior flags,
 * attributes). One component instead of five near-identical ones.
 *
 * These endpoints are POST-only server-side: there is no DELETE for a
 * recorded allergy or condition, so this offers no remove affordance rather
 * than a button that would 405. */
function ListCard({ title, items, fields, renderItem, onAdd }) {
  const [adding, setAdding] = useState(false)
  const [draft, setDraft] = useState({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const open = () => {
    setDraft(Object.fromEntries(fields.map((f) => [f.key, f.options ? f.options[0] : ''])))
    setError('')
    setAdding(true)
  }

  const submit = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      setError('')
      await onAdd(draft)
      setAdding(false)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="card">
      <div className="card-title">
        {title}
        {!adding && (
          <button className="card-title-action" onClick={open}>
            <Plus size={12} /> Add
          </button>
        )}
      </div>

      {items.length === 0 && !adding && <div className="card-empty">Nothing on file.</div>}

      {items.length > 0 && <ul className="item-list">{items.map(renderItem)}</ul>}

      {adding && (
        <form className="add-form" onSubmit={submit}>
          {error && <div className="inline-error">{error}</div>}
          {fields.map((f) => (
            <label key={f.key} className="field">
              <span className="field-label">{f.label}</span>
              {f.options ? (
                <select value={draft[f.key]} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })}>
                  {f.options.map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  value={draft[f.key]}
                  placeholder={f.placeholder}
                  required={f.required}
                  onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })}
                />
              )}
            </label>
          ))}
          <div className="edit-actions">
            <button type="submit" className="btn-primary" disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setAdding(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}
    </div>
  )
}

/** The two 1:1 preference rows (boarding, grooming). Both endpoints upsert
 * server-side (INSERT ... ON CONFLICT DO UPDATE with COALESCE), so a pet with
 * no row yet is edited exactly like one that has one. */
function PrefsCard({ title, prefs, fields, onSave }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const startEdit = () => {
    setDraft(Object.fromEntries(fields.map((f) => [f.key, prefs?.[f.key] ?? ''])))
    setError('')
    setEditing(true)
  }

  const save = async () => {
    const changed = {}
    for (const f of fields) {
      if (draft[f.key] !== (prefs?.[f.key] ?? '') && draft[f.key] !== '') changed[f.key] = draft[f.key]
    }
    if (Object.keys(changed).length === 0) {
      setEditing(false)
      return
    }
    setSaving(true)
    try {
      setError('')
      await onSave(changed)
      setEditing(false)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="card">
      <div className="card-title">
        {title}
        {!editing && (
          <button className="card-title-action" onClick={startEdit}>
            Edit
          </button>
        )}
      </div>

      {error && <div className="inline-error">{error}</div>}

      {editing ? (
        <>
          <div className="field-grid one-col">
            {fields.map((f) => (
              <label key={f.key} className="field">
                <span className="field-label">{f.label}</span>
                <input
                  value={draft[f.key]}
                  placeholder={f.placeholder}
                  onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })}
                />
              </label>
            ))}
          </div>
          <div className="edit-actions">
            <button className="btn-primary" onClick={save} disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button className="btn-ghost" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <div className="field-grid one-col">
          {fields.map((f) => (
            <div key={f.key} className="field">
              <span className="field-label">{f.label}</span>
              <span className="field-value">{prefs?.[f.key] || '—'}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default function PetsPage({ pets, selectedPetId, onSelectPet, onNavigate }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [profileError, setProfileError] = useState('')
  const [skills, setSkills] = useState([])

  const petId = selectedPetId || pets[0]?.pet_id
  const petIndex = Math.max(0, pets.findIndex((p) => p.pet_id === petId))

  useEffect(() => {
    if (petId) load(petId)
  }, [petId])

  useEffect(() => {
    api
      .listSkills()
      .then((rows) => setSkills(Array.isArray(rows) ? rows : []))
      .catch(() => setSkills([]))
  }, [])

  const load = async (id) => {
    setLoading(true)
    setError('')
    try {
      // Every read for this pet in one pass. allSettled, not all: a single
      // section failing (an empty vet cache, say) shouldn't blank the whole
      // profile — that section just renders empty.
      const keys = [
        'profile', 'allergies', 'conditions', 'medications', 'flags', 'healthRecords',
        'boarding', 'grooming', 'subscriptions', 'attributes', 'groomingAppts', 'boardingRes', 'bookings'
      ]
      const results = await Promise.allSettled([
        api.getPet(id),
        api.getPetAllergies(id),
        api.getPetMedicalConditions(id),
        api.getPetMedications(id),
        api.getPetBehavioralFlags(id),
        api.getPetHealthRecords(id),
        api.getPetBoardingPreferences(id),
        api.getPetGroomingPreferences(id),
        api.getPetSubscriptions(id),
        api.getPetAttributes(id),
        api.getPetGroomingAppointments(id),
        api.getPetBoardingReservations(id),
        api.getPetBookingHistory(id)
      ])
      const next = {}
      results.forEach((r, i) => {
        next[keys[i]] = r.status === 'fulfilled' ? r.value : null
      })
      if (!next.profile) throw new Error("Couldn't load this pet's profile.")
      setData(next)
    } catch (err) {
      setError(err.message)
      setData(null)
    } finally {
      setLoading(false)
    }
  }

  const list = (key) => (Array.isArray(data?.[key]) ? data[key] : [])

  const saveProfile = async (fields) => {
    try {
      setProfileError('')
      const updated = await api.updatePet(petId, fields)
      setData((prev) => ({ ...prev, profile: { ...prev.profile, ...updated } }))
      return true
    } catch (err) {
      setProfileError(err.message)
      return false
    }
  }

  const reloadKey = async (key, fetcher) => {
    const value = await fetcher(petId)
    setData((prev) => ({ ...prev, [key]: value }))
  }

  if (pets.length === 0) {
    return (
      <div className="page">
        <div className="page-empty">
          <Dog size={30} />
          <p>No pets on file for this household yet.</p>
        </div>
      </div>
    )
  }

  const pet = data?.profile
  const petSkills = skills.filter((s) => s.pet_id === petId && s.status === 'active')

  return (
    <div className="page">
      {/* Pet switcher — the same chips as the sidebar, same tint per pet. */}
      <div className="pet-switcher">
        {pets.map((p, i) => (
          <button
            key={p.pet_id}
            className={`switcher-chip ${p.pet_id === petId ? 'active' : ''}`}
            onClick={() => onSelectPet(p.pet_id)}
          >
            <span className={`pet-avatar tint-${petTintIndex(i)}`}>
              {isCat(p) ? <Cat size={20} /> : <Dog size={20} />}
            </span>
            {p.name}
          </button>
        ))}
      </div>

      {error && <div className="page-error">{error}</div>}
      {loading && <div className="page-loading">Loading profile…</div>}

      {pet && !loading && (
        <>
          <header className="pet-hero">
            <span className={`pet-avatar large tint-${petTintIndex(petIndex)}`}>
              {isCat(pet) ? <Cat size={38} /> : <Dog size={38} />}
            </span>
            <div>
              <h2>{pet.name}</h2>
              <p>{petSubtitle(pet) || 'Fill in the details below and the agent will use them.'}</p>
            </div>
          </header>

          <div className="pet-grid">
            <ProfileCard pet={pet} onSave={saveProfile} error={profileError} />

            {/* Read-only: what the agent has been taught about this pet. */}
            <div className="card">
              <div className="card-title">
                What the agent remembers
                <button className="card-title-action" onClick={() => onNavigate('skills')}>
                  Manage
                </button>
              </div>
              {petSkills.length === 0 ? (
                <div className="card-empty">
                  Nothing taught yet — tell the agent in chat how you like things done for {pet.name}.
                </div>
              ) : (
                <ul className="item-list">
                  {petSkills.map((s) => (
                    <li key={s.skill_id}>
                      <Sparkles size={13} className="item-icon" />
                      <span className="item-main">{s.rule_text}</span>
                      <span className="item-tag">{s.domain}</span>
                      {s.immutable && <Lock size={12} className="item-icon" title="Locked to your wording" />}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <ListCard
              title="Allergies"
              items={list('allergies')}
              fields={[
                { key: 'allergen', label: 'Allergen', placeholder: 'e.g. chicken', required: true },
                { key: 'source', label: 'Source', options: ['owner-reported', 'vet-confirmed'] }
              ]}
              onAdd={async (draft) => {
                await api.addPetAllergy(petId, draft)
                await reloadKey('allergies', api.getPetAllergies)
              }}
              renderItem={(a) => (
                <li key={a.id || a.allergen}>
                  <span className="item-main">{a.allergen}</span>
                  <span className="item-tag">{a.source}</span>
                </li>
              )}
            />

            <ListCard
              title="Medical conditions"
              items={list('conditions')}
              fields={[
                { key: 'condition', label: 'Condition', placeholder: 'e.g. hip dysplasia', required: true },
                { key: 'source', label: 'Source', placeholder: 'e.g. vet' },
                { key: 'notes', label: 'Notes', placeholder: 'optional' }
              ]}
              onAdd={async (draft) => {
                await api.addPetMedicalCondition(petId, draft)
                await reloadKey('conditions', api.getPetMedicalConditions)
              }}
              renderItem={(c) => (
                <li key={c.id || c.condition}>
                  <span className="item-main">{c.condition}</span>
                  {c.notes && <span className="item-sub">{c.notes}</span>}
                </li>
              )}
            />

            <ListCard
              title="Medications"
              items={list('medications')}
              fields={[
                { key: 'medication', label: 'Medication', placeholder: 'e.g. Apoquel', required: true },
                { key: 'dosage', label: 'Dosage', placeholder: 'e.g. 16mg' },
                { key: 'frequency', label: 'Frequency', placeholder: 'e.g. twice daily' },
                { key: 'source', label: 'Source', placeholder: 'e.g. vet' }
              ]}
              onAdd={async (draft) => {
                await api.addPetMedication(petId, draft)
                await reloadKey('medications', api.getPetMedications)
              }}
              renderItem={(m) => (
                <li key={m.id || m.medication}>
                  <span className="item-main">{m.medication}</span>
                  <span className="item-sub">{[m.dosage, m.frequency].filter(Boolean).join(' · ')}</span>
                </li>
              )}
            />

            <ListCard
              title="Behavior notes"
              items={list('flags')}
              fields={[
                { key: 'flag_text', label: 'Note', placeholder: 'e.g. nervous around clippers', required: true },
                { key: 'severity', label: 'Severity', options: ['low', 'medium', 'high'] },
                { key: 'source', label: 'Source', placeholder: 'e.g. groomer' }
              ]}
              onAdd={async (draft) => {
                await api.addPetBehavioralFlag(petId, draft)
                await reloadKey('flags', api.getPetBehavioralFlags)
              }}
              renderItem={(f) => (
                <li key={f.id || f.flag_text}>
                  <span className="item-main">{f.flag_text}</span>
                  {f.severity && <span className={`item-tag sev-${f.severity}`}>{f.severity}</span>}
                </li>
              )}
            />

            <ListCard
              title="Likes, dislikes & notes"
              items={list('attributes')}
              fields={[
                { key: 'category', label: 'Category', options: ['like', 'dislike', 'note', 'nickname'] },
                { key: 'key', label: 'Label', placeholder: 'optional' },
                { key: 'value', label: 'Value', placeholder: 'e.g. squeaky tennis balls', required: true }
              ]}
              onAdd={async (draft) => {
                await api.setPetAttribute(petId, draft)
                await reloadKey('attributes', api.getPetAttributes)
              }}
              renderItem={(a) => (
                <li key={a.id || `${a.category}-${a.value}`}>
                  <span className="item-tag">{a.category}</span>
                  <span className="item-main">{a.value}</span>
                </li>
              )}
            />

            <PrefsCard
              title="Boarding preferences"
              prefs={data.boarding}
              fields={[
                { key: 'preferred_suite', label: 'Preferred suite', placeholder: 'e.g. Cozy Suite' },
                { key: 'notify_style', label: 'How to update you', placeholder: 'e.g. text a photo on day two' },
                { key: 'notes', label: 'Notes', placeholder: 'anything the staff should know' }
              ]}
              onSave={async (fields) => {
                await api.updatePetBoardingPreferences(petId, fields)
                await reloadKey('boarding', api.getPetBoardingPreferences)
              }}
            />

            <PrefsCard
              title="Grooming preferences"
              prefs={data.grooming}
              fields={[
                { key: 'preferred_groomer', label: 'Preferred groomer', placeholder: 'e.g. Dana' },
                { key: 'style_notes', label: 'Style notes', placeholder: 'e.g. short on the body, leave the tail' },
                { key: 'frequency', label: 'How often', placeholder: 'e.g. every 6 weeks' }
              ]}
              onSave={async (fields) => {
                await api.updatePetGroomingPreferences(petId, fields)
                await reloadKey('grooming', api.getPetGroomingPreferences)
              }}
            />

            {/* Food & Autoship — the one card with real actions on it. */}
            <div className="card">
              <div className="card-title">Food &amp; Autoship</div>
              {list('subscriptions').length === 0 ? (
                <div className="card-empty">No subscriptions on file.</div>
              ) : (
                <ul className="item-list">
                  {list('subscriptions').map((s) => (
                    <li key={s.id}>
                      {/* pet_subscriptions carries sku + autoship_id, not a
                          product name — show the sku rather than inventing a
                          friendlier label the row doesn't have. */}
                      <span className="item-main">{s.sku}</span>
                      <span className="item-sub">
                        {s.status}
                        {s.next_ship_date ? ` · next ${String(s.next_ship_date).slice(0, 10)}` : ''}
                      </span>
                      {s.status === 'active' && (
                        <span className="item-actions">
                          <button
                            className="btn-tiny"
                            onClick={async () => {
                              await api.expeditePetSubscription(petId, s.id)
                              await reloadKey('subscriptions', api.getPetSubscriptions)
                            }}
                          >
                            Ship sooner
                          </button>
                          <button
                            className="btn-tiny"
                            onClick={async () => {
                              await api.pausePetSubscription(petId, s.id)
                              await reloadKey('subscriptions', api.getPetSubscriptions)
                            }}
                          >
                            Pause
                          </button>
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              <DietaryPref petId={petId} />
            </div>

            {/* Read-only, and said so plainly — this is the vet partner's own
                record, cached single-use. Nothing here is editable by design;
                there is no write endpoint to pair with it. */}
            <div className="card">
              <div className="card-title">
                <Stethoscope size={13} /> Health records
                <span className="card-title-note">from your vet · read-only</span>
              </div>
              {list('healthRecords').length === 0 ? (
                <div className="card-empty">Nothing on file from your vet yet.</div>
              ) : (
                <ul className="item-list">
                  {list('healthRecords').map((r) => (
                    <li key={r.id}>
                      <span className="item-main">{r.value}</span>
                      <span className="item-sub">
                        {r.record_type}
                        {r.record_date ? ` · ${String(r.record_date).slice(0, 10)}` : ''}
                        {r.expiry_date ? ` · expires ${String(r.expiry_date).slice(0, 10)}` : ''}
                      </span>
                      {r.source && <span className="item-tag">{r.source}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="card">
              <div className="card-title">Appointments &amp; stays</div>
              {list('groomingAppts').length === 0 && list('boardingRes').length === 0 ? (
                <div className="card-empty">Nothing booked.</div>
              ) : (
                <ul className="item-list">
                  {list('groomingAppts').map((a) => (
                    <li key={`g-${a.appointment_id}`}>
                      <span className="item-main">{a.service_name}</span>
                      <span className="item-sub">
                        {a.slot_start ? new Date(a.slot_start).toLocaleString() : ''}
                        {a.groomer_name ? ` · ${a.groomer_name}` : ''}
                      </span>
                      <span className="item-tag">{a.status}</span>
                    </li>
                  ))}
                  {list('boardingRes').map((r) => (
                    <li key={`b-${r.reservation_id}`}>
                      <span className="item-main">{r.package_name || r.suite_name}</span>
                      <span className="item-sub">
                        {r.check_in_date ? String(r.check_in_date).slice(0, 10) : ''}
                        {r.check_out_date ? ` → ${String(r.check_out_date).slice(0, 10)}` : ''}
                      </span>
                      <span className="item-tag">{r.status}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  )
}

/** Dietary preference is a PATCH that replaces one (pref_type, pref_value)
 * pair — deliberately its own small control rather than a row in the profile
 * form, because it writes to a different table with different semantics. */
function DietaryPref({ petId }) {
  const [type, setType] = useState('formula')
  const [value, setValue] = useState('')
  const [saved, setSaved] = useState('')
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    if (!value.trim()) return
    try {
      setError('')
      await api.updatePetDietaryPreference(petId, { pref_type: type, pref_value: value.trim() })
      setSaved(`${type}: ${value.trim()}`)
      setValue('')
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <form className="dietary-form" onSubmit={submit}>
      {error && <div className="inline-error">{error}</div>}
      {saved && <div className="inline-ok">Saved — {saved}</div>}
      <span className="field-label">Set a food preference</span>
      <div className="dietary-row">
        <select value={type} onChange={(e) => setType(e.target.value)}>
          <option value="formula">formula</option>
          <option value="flavor">flavor</option>
          <option value="brand">brand</option>
        </select>
        <input value={value} placeholder="e.g. grain-free" onChange={(e) => setValue(e.target.value)} />
        <button type="submit" className="btn-tiny" disabled={!value.trim()}>
          Save
        </button>
      </div>
    </form>
  )
}
