import { useState } from 'react'
import { LogOut } from 'lucide-react'
import { getEmail } from '../lib/api'
import PolicyPage from './PolicyPage'
import AuditPage from './AuditPage'
import './SettingsPage.css'

// The mock's sidebar has no Policy or Audit entry — but both are real,
// working surfaces that a pet parent occasionally needs (spend limits, and
// "what did it actually do"). They live here as tabs rather than being deleted
// or promoted into the mock's five-item nav.
//
// PolicyPage and AuditPage are rendered untouched. They pick up the new
// palette for free: theme.css re-points the same --color-* names their
// stylesheets already reference, so neither needed a CSS edit.
const TABS = [
  { key: 'account', label: 'Account' },
  { key: 'policy', label: 'Spending & limits' },
  { key: 'audit', label: 'Activity log' }
]

export default function SettingsPage({ onLogout }) {
  const [tab, setTab] = useState('account')

  return (
    <div className="settings-shell">
      <div className="settings-tabs">
        {TABS.map(({ key, label }) => (
          <button
            key={key}
            className={`settings-tab ${tab === key ? 'active' : ''}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'account' && (
        <div className="page">
          <header className="page-header">
            <h2>Account</h2>
            <p>Who you're signed in as, and how to leave.</p>
          </header>
          <div className="card settings-account">
            <div className="field">
              <span className="field-label">Signed in as</span>
              <span className="field-value">{getEmail() || '—'}</span>
            </div>
            <button className="btn-ghost settings-logout" onClick={onLogout}>
              <LogOut size={15} />
              Log out
            </button>
          </div>
        </div>
      )}

      {tab === 'policy' && <PolicyPage />}
      {tab === 'audit' && <AuditPage />}
    </div>
  )
}
