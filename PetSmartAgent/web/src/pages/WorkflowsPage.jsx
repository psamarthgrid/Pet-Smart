import { useState, useEffect } from 'react'
import { Play, Workflow } from 'lucide-react'
import { api } from '../lib/api'
import { deriveWorkflows, workflowBadge } from '../lib/workflows'
import './WorkflowsPage.css'

// Everything here is derived from real run history — see lib/workflows.js.
// Nothing on this page is a placeholder, which is why an account with no
// repeat requests correctly shows an empty state rather than demo cards.

function formatWhen(dateStr) {
  if (!dateStr) return ''
  const d = new Date(dateStr)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}

const OUTCOME = {
  completed: 'finished',
  running: 'running now',
  awaiting_approval: 'waiting on you',
  awaiting_input: 'waiting on you',
  failed: "didn't finish",
  cancelled: 'cancelled'
}

export default function WorkflowsPage({ onRunGoal }) {
  const [workflows, setWorkflows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(null)

  useEffect(() => {
    load()
  }, [])

  const load = async () => {
    try {
      setError('')
      setLoading(true)
      const runs = await api.listRuns(50)
      setWorkflows(deriveWorkflows(Array.isArray(runs) ? runs : []))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const runIt = async (workflow) => {
    setStarting(workflow.key)
    try {
      setError('')
      await onRunGoal(workflow.name)
    } catch (err) {
      setError(err.message)
    } finally {
      setStarting(null)
    }
  }

  if (loading) {
    return (
      <div className="page">
        <div className="page-loading">Loading workflows…</div>
      </div>
    )
  }

  return (
    <div className="page">
      <header className="page-header">
        <h2>Workflows</h2>
        <p>
          The things you ask for more than once. Run one again and the agent picks it up with
          everything it already knows about your pets.
        </p>
      </header>

      {error && <div className="page-error">{error}</div>}

      {workflows.length === 0 ? (
        <div className="page-empty">
          <Workflow size={30} />
          <p>Nothing recurring yet — anything you ask for more than once shows up here.</p>
        </div>
      ) : (
        <div className="workflow-grid">
          {workflows.map((wf) => {
            const badge = workflowBadge(wf)
            return (
              <div key={wf.key} className="workflow-card">
                <div className="workflow-card-top">
                  <span className="workflow-name">{wf.name}</span>
                  <span className={`rail-badge ${badge.tone}`}>{badge.text}</span>
                </div>
                <div className="workflow-meta">
                  Last run {formatWhen(wf.lastRunAt)} · {OUTCOME[wf.lastStatus] || wf.lastStatus}
                </div>
                <button className="workflow-run" onClick={() => runIt(wf)} disabled={starting === wf.key}>
                  <Play size={14} />
                  {starting === wf.key ? 'Starting…' : 'Run it again'}
                </button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
