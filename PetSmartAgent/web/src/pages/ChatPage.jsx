import { useState, useEffect, useRef } from 'react'
import { api, connectWebSocket } from '../lib/api'
import './ChatPage.css'

export default function ChatPage({ token, currentRunId, onSelectRun }) {
  const [goal, setGoal] = useState('')
  const [runId, setRunId] = useState(currentRunId)
  const [run, setRun] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  // Shown immediately on send, before the round trip to the server lands —
  // continue_run writes the message into run.context.follow_up_messages
  // almost right away (before planning even starts), but "almost right
  // away" is still a network round trip; this makes it feel instant.
  // Reconciled below once the server's own list catches up.
  const [pendingMessages, setPendingMessages] = useState([])
  const wsRef = useRef(null)
  const messagesEndRef = useRef(null)

  useEffect(() => {
    const serverFollowUps = run?.context?.follow_up_messages || []
    setPendingMessages((prev) => prev.filter((m) => !serverFollowUps.includes(m)))
  }, [run?.context?.follow_up_messages])

  useEffect(() => {
    if (currentRunId && currentRunId !== runId) {
      setRunId(currentRunId)
    }
  }, [currentRunId])

  // Open one WebSocket per run_id — the server sends the full current state
  // as soon as it connects, then again after every mutation the running
  // agent process makes (see APIs' notify_run wiring). No polling.
  useEffect(() => {
    if (!runId) return

    setWsConnected(false)
    const ws = connectWebSocket(
      runId,
      token,
      (data) => {
        if (data.type === 'state') {
          setRun(data.data)
          setWsConnected(true)
        }
      },
      () => setWsConnected(false)
    )
    wsRef.current = ws

    return () => ws.close()
  }, [runId, token])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [run?.tasks, run?.final_response, run?.context?.follow_up_messages, pendingMessages])

  const handleStartRun = async (e) => {
    e.preventDefault()
    if (!goal.trim()) return

    setLoading(true)
    setError('')

    try {
      const started = await api.createRun(goal)
      setRun({ goal, status: 'running', tasks: [], approvals: [], final_response: null })
      setRunId(started.run_id)
      onSelectRun(started.run_id)
      setGoal('')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleSendMessage = async (e) => {
    e.preventDefault()
    const text = message.trim()
    if (!text || !runId || sending) return

    setSending(true)
    setPendingMessages((prev) => [...prev, text])
    setMessage('')
    try {
      setError('')
      await api.continueRun(runId, text)
      // The running process's own state updates (including this message,
      // once it lands in run.context.follow_up_messages) arrive over the
      // WebSocket — nothing further to fetch here.
    } catch (err) {
      setError(err.message)
      setPendingMessages((prev) => prev.filter((m) => m !== text))
    } finally {
      setSending(false)
    }
  }

  const handleApprove = async (approvalId) => {
    try {
      setError('')
      await api.approveApproval(approvalId)
    } catch (err) {
      setError(err.message)
    }
  }

  const handleReject = async (approvalId) => {
    try {
      setError('')
      await api.rejectApproval(approvalId)
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="chat-page">
      <div className="chat-main">
        <div className="chat-container">
          {!run ? (
            <div className="start-new">
              <h2>Start a new conversation</h2>
              <form onSubmit={handleStartRun} className="goal-form">
                <input
                  type="text"
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  placeholder="e.g., Book Bella a grooming appointment for this Friday..."
                  disabled={loading}
                />
                <button type="submit" disabled={loading || !goal.trim()}>
                  {loading ? 'Starting...' : 'Start'}
                </button>
              </form>
              {error && <div className="error-banner">{error}</div>}
            </div>
          ) : (
            <>
              <div className="chat-header">
                <div>
                  <h2>{run.goal}</h2>
                  <p className="run-status">
                    Status: <span className={`status-${run.status}`}>{run.status}</span>
                    {' · '}
                    <span className={wsConnected ? 'ws-live' : 'ws-connecting'}>
                      {wsConnected ? '● live' : '○ connecting...'}
                    </span>
                  </p>
                </div>
              </div>

              {run.status === 'running' && run.context?._activity && (
                <div className="activity-banner">
                  <span className="activity-spinner" />
                  {run.context._activity}
                </div>
              )}

              <div className="chat-messages">
                <div className="message user">
                  <p>{run.goal}</p>
                </div>
                {(run.context?.follow_up_messages || []).map((text, i) => (
                  <div key={`followup-${i}`} className="message user">
                    <p>{text}</p>
                  </div>
                ))}
                {pendingMessages.map((text, i) => (
                  <div key={`pending-${i}`} className="message user pending">
                    <p>{text}</p>
                  </div>
                ))}

                {run.tasks && run.tasks.length > 0 ? (
                  <>
                    {run.tasks.map((task) => (
                      <div key={task.task_id} className={`message task ${task.status}`}>
                        <div className="message-header">
                          <span className={`status-badge ${task.status}`}>{task.status}</span>
                          <span className="tool-name">{task.tool_name || 'subtask'}</span>
                        </div>
                        <p className="message-content">{task.description}</p>
                        {task.result && (
                          <div className="message-result">
                            <details>
                              <summary>Result</summary>
                              <pre>{JSON.stringify(task.result, null, 2)}</pre>
                            </details>
                          </div>
                        )}
                      </div>
                    ))}
                  </>
                ) : (
                  <div className="empty-state">
                    {run.status === 'running' ? 'Thinking...' : 'No tasks yet'}
                  </div>
                )}

                {run.approvals && run.approvals.filter(a => a.status === 'pending').length > 0 && (
                  <div className="approval-section">
                    <h3>⚠️ Action requires approval</h3>
                    {run.approvals.filter(a => a.status === 'pending').map((approval) => (
                      <div key={approval.approval_id} className="approval-card">
                        <p className="approval-reason">{approval.reason}</p>
                        <div className="approval-buttons">
                          <button className="approve-btn" onClick={() => handleApprove(approval.approval_id)}>
                            Approve
                          </button>
                          <button className="reject-btn" onClick={() => handleReject(approval.approval_id)}>
                            Reject
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {run.final_response && (
                  <div className="message assistant">
                    <p>{run.final_response}</p>
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>

              {error && <div className="error-banner">{error}</div>}

              {/* Always available — a completed/failed run can still be
                  continued (see InnerLoop.continue_run, which resumes a
                  finished run rather than requiring a new one). Only
                  actually blocked while a decision is pending, since a
                  message can't do anything until that's resolved. */}
              <form onSubmit={handleSendMessage} className="message-input">
                <input
                  type="text"
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  placeholder={
                    run.status === 'awaiting_approval'
                      ? 'Resolve the approval above before continuing...'
                      : 'Send a follow-up message...'
                  }
                  disabled={run.status === 'awaiting_approval' || sending}
                />
                <button type="submit" disabled={!message.trim() || run.status === 'awaiting_approval' || sending}>
                  {sending ? 'Sending...' : 'Send'}
                </button>
              </form>
            </>
          )}
        </div>
      </div>

      {run && run.tasks && (
        <aside className="plan-sidebar">
          <div className="plan-header">
            <h3>Plan</h3>
          </div>
          <div className="plan-items">
            {run.tasks.length === 0 ? (
              <div className="plan-empty">No plan yet</div>
            ) : (
              run.tasks.map((task) => (
                <div key={task.task_id} className={`plan-item ${task.status}`}>
                  <input
                    type="checkbox"
                    checked={task.status === 'done'}
                    readOnly
                    className="plan-checkbox"
                  />
                  <span className="plan-text">{task.description}</span>
                </div>
              ))
            )}
          </div>
        </aside>
      )}
    </div>
  )
}
