import { useState } from 'react'
import { Check, ChevronDown, ChevronRight, AlertTriangle, Circle } from 'lucide-react'
import { partitionTasks, shortLabel, allSettled } from '../lib/taskView'

// The mock's plan bubble (#ch13b): one agent bubble, a preamble line, then a
// single wrapped row of short checked labels. Not one card per task, and no
// tool names or JSON anywhere in the default view.

function StepIcon({ status }) {
  if (status === 'done') return <Check size={15} className="step-icon done" />
  if (status === 'failed') return <AlertTriangle size={15} className="step-icon failed" />
  if (status === 'in_progress') return <span className="step-spinner" />
  if (status === 'awaiting_approval') return <Circle size={15} className="step-icon waiting" />
  // pending and skipped both read as "not done"; the row's own class
  // distinguishes them (skipped is struck through).
  return <Circle size={15} className="step-icon pending" />
}

export default function PlanCard({ tasks, riskMap, running }) {
  const [showLookups, setShowLookups] = useState(false)
  const { actions, lookups } = partitionTasks(tasks, riskMap)

  // Everything was a lookup — there is no plan to show, just the reads. Say so
  // plainly instead of rendering an empty checklist.
  const settled = allSettled(actions)
  const preamble = actions.length === 0
    ? 'Looking things up…'
    : settled
      ? "Here's what I did:"
      : running
        ? "Here's the plan — I'll run it and check in once:"
        : "Here's the plan:"

  return (
    <div className="bubble agent">
      <div className="plan-preamble">{preamble}</div>

      {actions.length > 0 && (
        <div className="plan-steps">
          {actions.map((task) => (
            <span
              key={task.task_id}
              className={`plan-step ${task.status}`}
              title={task.description}
            >
              <StepIcon status={task.status} />
              {shortLabel(task.description)}
            </span>
          ))}
        </div>
      )}

      {/* The read-only lookups, collapsed to one line. Present but quiet —
          nothing is dropped, it just isn't the thing you read first. */}
      {lookups.length > 0 && (
        <div className="plan-lookups">
          <button className="lookups-toggle" onClick={() => setShowLookups((v) => !v)}>
            {showLookups ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            {showLookups ? 'Hide' : `Looked up ${lookups.length} ${lookups.length === 1 ? 'thing' : 'things'}`}
          </button>
          {showLookups && (
            <ul className="lookups-list">
              {lookups.map((task) => (
                <li key={task.task_id}>
                  <span className="lookup-desc">{task.description}</span>
                  {task.result != null && (
                    <details className="lookup-result">
                      <summary>what came back</summary>
                      <pre>{JSON.stringify(task.result, null, 2)}</pre>
                    </details>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
