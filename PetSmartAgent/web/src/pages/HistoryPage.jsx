import { useState, useEffect } from 'react'
import { api } from '../lib/api'
import './HistoryPage.css'

export default function HistoryPage({ token, onSelectRun }) {
  const [runs, setRuns] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    loadRuns()
  }, [])

  const loadRuns = async () => {
    try {
      setError('')
      setLoading(true)
      const data = await api.listRuns(50)
      setRuns(Array.isArray(data) ? data : [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const formatDate = (dateStr) => {
    try {
      return new Date(dateStr).toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
      })
    } catch {
      return dateStr
    }
  }

  if (loading) {
    return (
      <div className="history-page">
        <div className="loading">Loading history...</div>
      </div>
    )
  }

  return (
    <div className="history-page">
      <div className="history-header">
        <h2>Conversation History</h2>
        <button className="refresh-btn" onClick={loadRuns}>
          ↻ Refresh
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {runs.length === 0 ? (
        <div className="empty-state">No conversations yet. Start one in the Chat tab!</div>
      ) : (
        <div className="runs-list">
          {runs.map((run) => (
            <div
              key={run.run_id}
              className={`run-card status-${run.status}`}
              onClick={() => onSelectRun(run.run_id)}
            >
              <div className="run-header">
                <h3 className="run-goal">{run.goal}</h3>
                <span className={`run-status status-${run.status}`}>{run.status}</span>
              </div>

              <div className="run-meta">
                <span className="run-date">
                  {formatDate(run.created_at)}
                </span>
                {run.tasks && run.tasks.length > 0 && (
                  <span className="run-tasks">
                    {run.tasks.filter(t => t.status === 'done').length}/{run.tasks.length} tasks
                  </span>
                )}
              </div>

              {run.final_response && (
                <p className="run-preview">{run.final_response.substring(0, 150)}...</p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
