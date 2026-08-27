import { useState, useEffect } from 'react'
import { api } from '../lib/api'
import './AuditPage.css'

// The point of this page is the INTERLEAVING: an LLM call, then the tool
// calls it produced, then the observe call that judged them — in the order
// they actually happened. Two separate lists side by side wouldn't answer
// "why did it do that?", which is the question this page exists for.
function buildTimeline(trace) {
  const entries = [
    ...(trace.llm_calls || []).map((c) => ({ kind: 'llm', at: c.created_at, data: c })),
    ...(trace.tasks || []).map((t) => ({ kind: 'task', at: t.created_at, data: t })),
    ...(trace.approvals || []).map((a) => ({ kind: 'approval', at: a.requested_at, data: a })),
    ...(trace.questions || []).map((q) => ({ kind: 'question', at: q.requested_at, data: q }))
  ]
  return entries.sort((a, b) => new Date(a.at) - new Date(b.at))
}

const ms = (n) => (n == null ? '—' : n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`)

const fmtTime = (s) => {
  try {
    return new Date(s).toLocaleTimeString('en-US', { hour12: false })
  } catch {
    return s
  }
}

function TimingHeader({ timing }) {
  if (!timing) return null
  // This is the latency dashboard. It's what turns "the agent is slow" into
  // a number, and the llm/other split is the first question worth asking.
  const pct = timing.total_ms ? Math.round((timing.llm_ms / timing.total_ms) * 100) : null
  return (
    <div className="timing-grid">
      <div className="timing-cell">
        <span className="timing-label">Total</span>
        <span className="timing-value">{ms(timing.total_ms)}</span>
      </div>
      <div className="timing-cell">
        <span className="timing-label">In models</span>
        <span className="timing-value">
          {ms(timing.llm_ms)}
          {pct != null && <span className="timing-pct"> {pct}%</span>}
        </span>
      </div>
      <div className="timing-cell">
        <span className="timing-label">Everything else</span>
        <span className="timing-value">{ms(timing.other_ms)}</span>
      </div>
      <div className="timing-cell">
        <span className="timing-label">LLM calls</span>
        <span className="timing-value">{timing.llm_calls}</span>
      </div>
      <div className="timing-cell">
        <span className="timing-label">Iterations</span>
        <span className="timing-value">{timing.iterations}</span>
      </div>
      <div className="timing-cell">
        <span className="timing-label">Slowest call</span>
        <span className="timing-value">{ms(timing.slowest_call_ms)}</span>
      </div>
      {/* Only shown once there's something to report — a run with no prompt
          tokens yet (still loading) shouldn't claim a 0% cache rate. Proof
          that loop/plan.py's growing-conversation design is actually
          landing on this run, not just a claim that it should be. */}
      {timing.prompt_tokens > 0 && (
        <div className="timing-cell">
          <span className="timing-label">Prompt cache</span>
          <span className="timing-value">
            {timing.cache_hit_pct}%
            <span className="timing-pct"> {timing.cached_tokens}/{timing.prompt_tokens}</span>
          </span>
        </div>
      )}
      {/* Only shown when non-zero — a clean run shouldn't carry two empty
          red boxes, but a broken one should be impossible to miss. */}
      {timing.failed_parses > 0 && (
        <div className="timing-cell bad">
          <span className="timing-label">Bad JSON</span>
          <span className="timing-value">{timing.failed_parses}</span>
        </div>
      )}
      {timing.errors > 0 && (
        <div className="timing-cell bad">
          <span className="timing-label">Errors</span>
          <span className="timing-value">{timing.errors}</span>
        </div>
      )}
    </div>
  )
}

function LlmCard({ call }) {
  const messages = Array.isArray(call.prompt) ? call.prompt : []
  return (
    <div className={`entry llm-entry ${call.error ? 'has-error' : ''}`}>
      <div className="entry-head">
        <span className={`stage-badge stage-${call.stage}`}>{call.stage}</span>
        <span className="entry-title">{call.task_name}</span>
        <span className="entry-meta">{call.model}</span>
        <span className="duration-badge">{ms(call.duration_ms)}</span>
        <span className="entry-time">{fmtTime(call.created_at)}</span>
      </div>

      <div className="entry-tags">
        {call.iteration != null && <span className="tag">pass {call.iteration}</span>}
        {call.prompt_tokens != null && (
          <span className="tag">
            {call.prompt_tokens} in / {call.completion_tokens} out
            {call.reasoning_tokens ? ` (${call.reasoning_tokens} reasoning)` : ''}
            {call.cached_tokens > 0 ? ` · ${call.cached_tokens} cached` : ''}
          </span>
        )}
        {/* A JSON parse failure is the most common real bug in this loop.
            It gets its own loud tag rather than being buried in the body. */}
        {call.parsed_ok === false && <span className="tag tag-bad">invalid JSON</span>}
      </div>

      {call.error && <div className="entry-error">{call.error}</div>}

      {call.summary && !call.response && <div className="entry-pruned">{call.summary}</div>}

      {messages.length > 0 && (
        <details className="entry-details">
          <summary>Prompt ({messages.length} message{messages.length === 1 ? '' : 's'})</summary>
          {messages.map((m, i) => (
            <div key={i} className="prompt-message">
              <div className="prompt-role">{m.role}</div>
              <pre>{m.content}</pre>
            </div>
          ))}
        </details>
      )}

      {call.response && (
        <details className="entry-details">
          <summary>Response</summary>
          <pre>{call.response}</pre>
        </details>
      )}
    </div>
  )
}

function TaskCard({ task, skillNames }) {
  const applied = Array.isArray(task.applied_skill_ids) ? task.applied_skill_ids : []
  return (
    <div className="entry task-entry">
      <div className="entry-head">
        <span className={`status-badge ${task.status}`}>{task.status}</span>
        <span className="entry-title">{task.tool_name || 'subtask'}</span>
        <span className="entry-time">{fmtTime(task.created_at)}</span>
      </div>

      <p className="entry-desc">{task.description}</p>

      {applied.length > 0 && (
        <div className="entry-tags">
          {/* The plan-time skill attachment: this is the audit answer to
              "why did it choose that?" */}
          {applied.map((id) => (
            <span key={id} className="tag tag-skill">
              {skillNames[id] || id}
            </span>
          ))}
        </div>
      )}

      {task.tool_input && Object.keys(task.tool_input).length > 0 && (
        <details className="entry-details">
          <summary>Input</summary>
          <pre>{JSON.stringify(task.tool_input, null, 2)}</pre>
        </details>
      )}

      {task.result && (
        <details className="entry-details">
          <summary>Result</summary>
          <pre>{JSON.stringify(task.result, null, 2)}</pre>
        </details>
      )}
    </div>
  )
}

function ApprovalCard({ approval }) {
  return (
    <div className="entry approval-entry">
      <div className="entry-head">
        <span className={`status-badge ${approval.status}`}>{approval.status}</span>
        <span className="entry-title">approval</span>
        <span className="entry-time">{fmtTime(approval.requested_at)}</span>
      </div>
      <p className="entry-desc">{approval.reason}</p>
    </div>
  )
}

// The other pause, alongside ApprovalCard — same card shape, since the
// audit page's point is seeing every pause in one interleaved timeline
// regardless of which kind it is. See agent.questions.
function QuestionCard({ question }) {
  return (
    <div className="entry approval-entry">
      <div className="entry-head">
        <span className={`status-badge ${question.status}`}>{question.status}</span>
        <span className="entry-title">question</span>
        <span className="entry-time">{fmtTime(question.requested_at)}</span>
      </div>
      <p className="entry-desc">{question.question_text}</p>
      {question.answer_text && <p className="entry-desc">→ {question.answer_text}</p>}
    </div>
  )
}

export default function AuditPage() {
  const [runs, setRuns] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [trace, setTrace] = useState(null)
  const [skillNames, setSkillNames] = useState({})
  const [loadingRuns, setLoadingRuns] = useState(true)
  const [loadingTrace, setLoadingTrace] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    loadRuns()
  }, [])

  const loadRuns = async () => {
    try {
      setError('')
      setLoadingRuns(true)
      const [runsData, skillsData] = await Promise.all([
        api.listRuns(50),
        // Best-effort: resolves applied_skill_ids to readable text. A failure
        // here must not stop the page rendering, so it falls back to raw ids.
        api.listSkills().catch(() => [])
      ])
      setRuns(Array.isArray(runsData) ? runsData : [])
      const names = {}
      for (const s of Array.isArray(skillsData) ? skillsData : []) {
        names[s.skill_id] = s.rule_text
      }
      setSkillNames(names)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingRuns(false)
    }
  }

  const selectRun = async (runId) => {
    setSelectedId(runId)
    setTrace(null)
    try {
      setError('')
      setLoadingTrace(true)
      setTrace(await api.getRunTrace(runId))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingTrace(false)
    }
  }

  if (loadingRuns) {
    return (
      <div className="audit-page">
        <div className="loading">Loading runs...</div>
      </div>
    )
  }

  const timeline = trace ? buildTimeline(trace) : []

  return (
    <div className="audit-page">
      <aside className="audit-sidebar">
        <div className="audit-sidebar-head">
          <h3>Runs</h3>
          <button className="refresh-btn" onClick={loadRuns}>
            ↻
          </button>
        </div>
        {runs.length === 0 ? (
          <div className="sidebar-empty">No runs yet.</div>
        ) : (
          runs.map((run) => (
            <div
              key={run.run_id}
              className={`run-item ${selectedId === run.run_id ? 'selected' : ''}`}
              onClick={() => selectRun(run.run_id)}
            >
              <div className="run-item-goal">{run.goal}</div>
              <div className="run-item-meta">
                <span className={`run-status status-${run.status}`}>{run.status}</span>
                <span>{fmtTime(run.created_at)}</span>
              </div>
            </div>
          ))
        )}
      </aside>

      <div className="audit-main">
        <div className="audit-header">
          <h2>Audit</h2>
          <p className="audit-subtitle">
            Every model call and every action, in the order they happened — what the agent was
            asked, what it answered, and how long each step took.
          </p>
        </div>

        {error && <div className="error-banner">{error}</div>}

        {!selectedId && !error && (
          <div className="empty-state">Pick a run on the left to follow what it did.</div>
        )}

        {loadingTrace && <div className="loading">Loading trace...</div>}

        {trace && !loadingTrace && (
          <>
            <div className="trace-goal">{trace.goal}</div>
            <TimingHeader timing={trace.timing} />

            {timeline.length === 0 ? (
              <div className="empty-state">
                This run has no recorded steps. If it predates the audit trail, that's expected —
                nothing was captured before it existed.
              </div>
            ) : (
              <div className="timeline">
                {timeline.map((entry, i) => {
                  if (entry.kind === 'llm') return <LlmCard key={`l${i}`} call={entry.data} />
                  if (entry.kind === 'task')
                    return <TaskCard key={`t${i}`} task={entry.data} skillNames={skillNames} />
                  if (entry.kind === 'question') return <QuestionCard key={`q${i}`} question={entry.data} />
                  return <ApprovalCard key={`a${i}`} approval={entry.data} />
                })}
              </div>
            )}

            {trace.final_response && (
              <div className="final-response">
                <h4>Final response</h4>
                <p>{trace.final_response}</p>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
