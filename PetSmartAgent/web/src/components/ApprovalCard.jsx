import { useState } from 'react'

// The mock's approval strip (#ch13b): "One approval — $86 Autoship top-off"
// with Confirm and Review side by side, on the #FFF3DC / #F0D9B0 cream card.
//
// Review is deliberately local — it expands the task this approval is already
// attached to (the run payload the WebSocket sent carries it), so seeing what
// you're approving costs no request and can't fail. Decline lives inside that
// panel: the mock has no visible reject button, and a parent shouldn't have to
// aim next to Confirm, but the capability can't just disappear either.

// `resolved` — already confirmed or declined, so this is history: it stays in
// the transcript (it was a real turn in the conversation) but shows the
// outcome instead of live Confirm/Review controls, which would otherwise
// invite pressing Confirm on something already settled.
export default function ApprovalCard({ approval, task, onConfirm, onDecline, busy, resolved }) {
  const [reviewing, setReviewing] = useState(false)

  return (
    <div className={`approval-card${resolved ? ' resolved' : ''}`}>
      <div className="approval-row">
        <div className="approval-reason">{approval.reason}</div>
        {resolved ? (
          <div className="approval-outcome">{approval.status}</div>
        ) : (
          <div className="approval-actions">
            <button className="btn-confirm" onClick={() => onConfirm(approval.approval_id)} disabled={busy}>
              {busy ? 'Confirming…' : 'Confirm'}
            </button>
            <button className="btn-review" onClick={() => setReviewing((v) => !v)}>
              {reviewing ? 'Close' : 'Review'}
            </button>
          </div>
        )}
      </div>

      {reviewing && (
        <div className="approval-review">
          {task ? (
            <>
              <div className="review-line">
                <span className="review-label">Step</span>
                <span>{task.description}</span>
              </div>
              {task.tool_name && (
                <div className="review-line">
                  <span className="review-label">Action</span>
                  <code>{task.tool_name}</code>
                </div>
              )}
              {task.tool_input && Object.keys(task.tool_input).length > 0 && (
                <div className="review-line">
                  <span className="review-label">Details</span>
                  <pre>{JSON.stringify(task.tool_input, null, 2)}</pre>
                </div>
              )}
            </>
          ) : (
            <div className="review-line">
              <span>No further detail is attached to this approval.</span>
            </div>
          )}
          <button className="btn-decline" onClick={() => onDecline(approval.approval_id)} disabled={busy}>
            Don't do this
          </button>
        </div>
      )}
    </div>
  )
}
