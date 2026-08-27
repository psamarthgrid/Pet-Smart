import { HelpCircle } from 'lucide-react'

// The agent's other pause, alongside ApprovalCard — information-shaped
// rather than permission-shaped (run.status === 'awaiting_input', not
// 'awaiting_approval'; see src/loop/orchestrator.py's request_input). No
// Confirm/Decline here: answering IS sending a normal chat message.
//
// `options` (when the planner had real choices to offer) render as buttons so
// the household can pick instead of retyping a slot time. They are strictly a
// shortcut: clicking one sends its label down the very same path the composer
// uses, and typing a free-text answer keeps working whether options are
// present or not.

// `resolved` — the question has been answered and is now just history. It
// stays in the transcript (it was the agent's turn) but loses its controls:
// no buttons to press and no prompt to reply, because the reply already
// happened. The answer itself is deliberately not echoed here — continue_run
// records it as a `user` message, so it already appears as the next bubble,
// and repeating it would show the same text twice.
export default function QuestionCard({ question, onAnswer, busy, resolved }) {
  const options = question.options || []

  return (
    <div className={`question-card${resolved ? ' resolved' : ''}`}>
      <span className="question-icon">
        <HelpCircle size={16} />
      </span>
      <div>
        <div className="question-text">{question.question_text}</div>
        {!resolved && options.length > 0 && (
          <div className="question-options">
            {options.map((option) => (
              <button
                key={option}
                className="question-option"
                onClick={() => onAnswer?.(option)}
                disabled={busy}
              >
                {option}
              </button>
            ))}
          </div>
        )}
        {!resolved && (
          <div className="question-hint">
            {options.length > 0 ? 'Pick one, or type your own answer below.' : 'Reply below to answer.'}
          </div>
        )}
      </div>
    </div>
  )
}
