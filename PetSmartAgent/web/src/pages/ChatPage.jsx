import { useState, useEffect, useRef } from 'react'
import { Sparkles, ArrowUp, Plus, History } from 'lucide-react'
import { api, connectWebSocket } from '../lib/api'
import { loadRiskClasses } from '../lib/taskView'
import PlanCard from '../components/PlanCard'
import ApprovalCard from '../components/ApprovalCard'
import QuestionCard from '../components/QuestionCard'
import './ChatPage.css'

// Tools that record a standing preference. A done task calling one of these is
// the only honest basis for the mock's "Saved as a skill" chip — it's evidence
// the skill was actually written, not an inference from the prose.
// See MCP/app/tools/skills.py.
const SKILL_TOOLS = ['teach_skill', 'update_skill']

function savedSkills(tasks) {
  return (tasks || [])
    .filter((t) => SKILL_TOOLS.includes(t.tool_name) && t.status === 'done')
    .map((t) => t.result?.rule_text || t.tool_input?.rule_text)
    .filter(Boolean)
}

// One chronological transcript, rather than "every user message, then every
// agent message". The turns come from run.messages (agent.messages —
// timestamped per turn), because run.context.follow_up_messages is an
// untimestamped string[] and run.final_response is a single column the server
// overwrites on every turn, so between them they can only ever reconstruct
// "all the questions, then the last answer". Same merge-and-sort shape as
// AuditPage's buildTimeline.
//
// Questions and approvals are included whatever their status, NOT just the
// pending ones. A question the agent asked IS its turn in the conversation —
// filtering it out on answer is what made the transcript collapse into a run
// of consecutive user bubbles with a single reply at the end: in a run whose
// agent turns were all questions, every one of them vanished the moment it
// was answered. `resolved` lets the card drop its live controls without
// dropping the history.
function buildTranscript(run) {
  const entries = [
    ...(run.messages || []).map((m) => ({
      kind: m.role === 'assistant' ? 'agent' : 'user',
      at: m.created_at,
      key: `msg-${m.message_id}`,
      data: m
    })),
    ...(run.approvals || []).map((a) => ({
      kind: 'approval',
      at: a.requested_at,
      key: `apr-${a.approval_id}`,
      resolved: a.status !== 'pending',
      data: a
    })),
    ...(run.questions || []).map((q) => ({
      kind: 'question',
      at: q.requested_at,
      key: `qst-${q.question_id}`,
      resolved: q.status !== 'pending',
      data: q
    }))
  ]
  // Fall back to the goal for a run that predates message persistence and
  // somehow has no rows, so the transcript is never blank.
  if (!entries.some((e) => e.kind === 'user') && run.goal) {
    entries.unshift({ kind: 'user', at: run.created_at, key: 'goal', data: { content: run.goal } })
  }
  return entries.sort((a, b) => new Date(a.at) - new Date(b.at))
}

function relativeTime(dateStr) {
  if (!dateStr) return ''
  const then = new Date(dateStr)
  if (Number.isNaN(then.getTime())) return ''
  const mins = Math.round((Date.now() - then.getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  if (mins < 1440) return `${Math.round(mins / 60)}h ago`
  return then.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

export default function ChatPage({ token, currentRunId, onSelectRun, pets }) {
  const [runId, setRunId] = useState(currentRunId)
  const [run, setRun] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [error, setError] = useState('')
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [resolving, setResolving] = useState(null)
  const [riskMap, setRiskMap] = useState(null)
  const [recentRuns, setRecentRuns] = useState([])
  const [showRuns, setShowRuns] = useState(false)
  // Shown immediately on send, before the round trip to the server lands —
  // the continue route records the turn almost right away (before planning
  // even starts), but "almost right away" is still a network round trip;
  // this makes it feel instant. Reconciled below once the server echoes it.
  const [pendingMessages, setPendingMessages] = useState([])
  const wsRef = useRef(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)

  // The read-only/write split for the plan card. One fetch per page load,
  // memoized in lib/taskView — see loadRiskClasses.
  useEffect(() => {
    loadRiskClasses().then(setRiskMap)
  }, [])

  useEffect(() => {
    loadRecentRuns()
  }, [])

  const loadRecentRuns = async () => {
    try {
      const data = await api.listRuns(20)
      setRecentRuns(Array.isArray(data) ? data : [])
    } catch {
      // A failed history load must not break the chat itself — the strip just
      // stays empty.
    }
  }

  // Reconcile against run.messages, which is what the transcript actually
  // renders from. The continue route writes that row synchronously, whereas
  // context.follow_up_messages is written later by the spawned agent process —
  // dropping the optimistic copy on the slower of the two would leave the
  // message on screen twice in between.
  useEffect(() => {
    const recorded = (run?.messages || []).filter((m) => m.role === 'user').map((m) => m.content)
    setPendingMessages((prev) => prev.filter((m) => !recorded.includes(m)))
  }, [run?.messages])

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
  }, [run?.tasks, run?.messages, run?.questions, pendingMessages])

  // Typing is the ONLY way to answer a text-only question (no buttons to
  // tap), so pull focus into the composer the moment one appears — but never
  // steal it for a question that has options, where tapping is the norm.
  useEffect(() => {
    const openQuestion = (run?.questions || []).find(
      (q) => q.status === 'pending' && (q.options || []).length === 0
    )
    if (openQuestion) inputRef.current?.focus()
  }, [run?.questions])

  // One composer for both cases — starting a run and continuing one. The old
  // UI had a separate "Start a new conversation" form, which meant the landing
  // state didn't look like a chat at all.
  const handleSubmit = async (e) => {
    e.preventDefault()
    const text = draft.trim()
    if (!text || sending) return

    setSending(true)
    setError('')

    if (!runId) {
      try {
        const started = await api.createRun(text)
        setRun({ goal: text, status: 'running', tasks: [], approvals: [], final_response: null })
        setRunId(started.run_id)
        onSelectRun(started.run_id)
        setDraft('')
        loadRecentRuns()
      } catch (err) {
        setError(err.message)
      } finally {
        setSending(false)
      }
      return
    }

    setPendingMessages((prev) => [...prev, text])
    setDraft('')
    try {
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

  // Clicking an option is just sending that text as a normal follow-up —
  // answering a question has always been an ordinary chat message (the loop's
  // continue_run resolves the pending question itself), so the buttons are a
  // shortcut over the same path the composer uses, not a separate mechanism.
  // Typing an answer instead keeps working exactly as before.
  const handleAnswer = async (text) => {
    if (!runId || sending) return
    setSending(true)
    setError('')
    setPendingMessages((prev) => [...prev, text])
    try {
      await api.continueRun(runId, text)
    } catch (err) {
      setError(err.message)
      setPendingMessages((prev) => prev.filter((m) => m !== text))
    } finally {
      setSending(false)
    }
  }

  const handleApprove = async (approvalId) => {
    setResolving(approvalId)
    try {
      setError('')
      await api.approveApproval(approvalId)
    } catch (err) {
      setError(err.message)
    } finally {
      setResolving(null)
    }
  }

  const handleReject = async (approvalId) => {
    setResolving(approvalId)
    try {
      setError('')
      await api.rejectApproval(approvalId)
    } catch (err) {
      setError(err.message)
    } finally {
      setResolving(null)
    }
  }

  const startNewChat = () => {
    setRunId(null)
    setRun(null)
    setPendingMessages([])
    setError('')
    setShowRuns(false)
    onSelectRun(null)
  }

  const openRun = (id) => {
    setRun(null)
    setPendingMessages([])
    setRunId(id)
    onSelectRun(id)
    setShowRuns(false)
  }

  const pendingQuestions = (run?.questions || []).filter((q) => q.status === 'pending')
  const transcript = run ? buildTranscript(run) : []
  const latestAgentKey = [...transcript].reverse().find((e) => e.kind === 'agent')?.key
  // Only an approval locks the composer — it needs an explicit Confirm/
  // Decline, not free text. A question is answered BY typing, so
  // awaiting_input leaves the composer open (see the placeholder swap below).
  const locked = run?.status === 'awaiting_approval'
  const petNames = pets.map((p) => p.name)
  const chips = savedSkills(run?.tasks)

  return (
    <div className="chat-page">
      <header className="chat-header">
        <div>
          <div className="chat-title">
            Chat with your agent
            <span
              className={`live-dot ${wsConnected ? 'live' : ''}`}
              title={run ? `${run.status}${wsConnected ? ' · live' : ' · connecting'}` : 'ready'}
            />
          </div>
          <div className="chat-subtitle">
            {petNames.length > 0
              ? `Knows ${petNames.join(petNames.length === 2 ? ' & ' : ', ')} · acts on PetSmart's rails`
              : "Acts on PetSmart's rails"}
          </div>
        </div>
        <div className="chat-header-actions">
          <button className="header-btn" onClick={() => setShowRuns((v) => !v)} title="Earlier conversations">
            <History size={16} />
            Earlier
          </button>
          <button className="header-btn primary" onClick={startNewChat} title="Start a new conversation">
            <Plus size={16} />
            New chat
          </button>
        </div>
      </header>

      {/* Absorbs the old History page — a conversation list belongs next to
          the conversation, not behind its own tab. */}
      {showRuns && (
        <div className="runs-strip">
          {recentRuns.length === 0 ? (
            <div className="runs-empty">No earlier conversations yet.</div>
          ) : (
            recentRuns.map((r) => (
              <button
                key={r.run_id}
                className={`run-row ${r.run_id === runId ? 'current' : ''}`}
                onClick={() => openRun(r.run_id)}
              >
                <span className={`run-dot ${r.status}`} />
                <span className="run-goal">{r.goal}</span>
                <span className="run-time">{relativeTime(r.created_at)}</span>
              </button>
            ))
          )}
        </div>
      )}

      <div className="chat-transcript">
        {!run ? (
          <div className="chat-greeting">
            <span className="greeting-mark">
              <Sparkles size={26} />
            </span>
            <h2>What can I take care of?</h2>
            <p>
              {petNames.length > 0
                ? `I already know ${petNames.join(', ')} — their food, their bookings, and what you've taught me.`
                : 'Ask for anything across food, grooming, boarding, and vet records.'}
            </p>
            <div className="greeting-examples">
              {[
                'Get us ready for the trip next week',
                "Reorder everyone's food",
                'Book a grooming appointment this Saturday'
              ].map((example) => (
                <button key={example} className="example-chip" onClick={() => setDraft(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <>
            {transcript.map((entry) => {
              if (entry.kind === 'user') {
                return (
                  <div key={entry.key} className="bubble user">
                    {entry.data.content}
                  </div>
                )
              }
              if (entry.kind === 'agent') {
                const isLatest = entry.key === latestAgentKey
                return (
                  <div key={entry.key} className="bubble agent">
                    <div className="final-text">{entry.data.content}</div>
                    {/* Only on the newest reply: the chips describe skills saved
                        by THIS run's tasks, which would be wrong to repeat
                        against every earlier turn. */}
                    {isLatest &&
                      chips.map((rule, i) => (
                        <div key={i} className="skill-chip">
                          <Sparkles size={14} />
                          Saved as a skill · {rule}
                        </div>
                      ))}
                  </div>
                )
              }
              if (entry.kind === 'approval') {
                return (
                  <ApprovalCard
                    key={entry.key}
                    approval={entry.data}
                    task={(run.tasks || []).find((t) => t.task_id === entry.data.task_id)}
                    onConfirm={handleApprove}
                    onDecline={handleReject}
                    busy={resolving === entry.data.approval_id}
                    resolved={entry.resolved}
                  />
                )
              }
              return (
                <QuestionCard
                  key={entry.key}
                  question={entry.data}
                  onAnswer={handleAnswer}
                  busy={sending}
                  resolved={entry.resolved}
                />
              )
            })}

            {pendingMessages.map((text, i) => (
              <div key={`pending-${i}`} className="bubble user pending">
                {text}
              </div>
            ))}

            {/* Pinned after the transcript, not placed in it: this is a live
                status panel for the turn in flight, not a conversation event. */}
            {run.tasks && run.tasks.length > 0 && (
              <PlanCard tasks={run.tasks} riskMap={riskMap} status={run.status} />
            )}

            {/* What the learning layer (src/learn) recorded this run. Shown
                regardless of status, unlike the activity line below: the point
                is that a remembered rule is never invisible again, and the
                turn it was learned on is over by the time it appears. */}
            {run.context?._learned?.length > 0 && (
              <div className="learned-line">
                <Sparkles size={13} />
                <span>Learned: {run.context._learned.join(' · ')}</span>
              </div>
            )}

            {/* set_activity already writes parent-facing strings ("Working out
                what you're asking for…"), so this needs no translation — just
                somewhere quiet to live. */}
            {run.status === 'running' && run.context?._activity && (
              <div className="activity-line">
                <span className="activity-dots" />
                {run.context._activity}
              </div>
            )}

            <div ref={messagesEndRef} />
          </>
        )}
      </div>

      {error && <div className="chat-error">{error}</div>}

      <form className="composer" onSubmit={handleSubmit}>
        <div className={`composer-pill ${locked ? 'locked' : ''}`}>
          <Sparkles size={18} className="composer-spark" />
          <input
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={
              locked
                ? 'Confirm or decline the request above to carry on…'
                : pendingQuestions.length > 0
                  ? 'Type your answer…'
                  : 'Message your agent…'
            }
            disabled={locked || sending}
          />
          <button type="submit" className="composer-send" disabled={!draft.trim() || locked || sending}>
            <ArrowUp size={18} />
          </button>
        </div>
      </form>
    </div>
  )
}
