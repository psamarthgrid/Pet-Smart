import { api } from './api'

// Deciding which of a run's tasks a pet parent should actually see.
//
// The inner loop creates a task for every step it takes, lookups included — a
// single "get us ready for the trip" run routinely produces a dozen
// get_pet_* reads around three real actions. Rendering all of them equally is
// what made the old chat read like a debug log.
//
// The split is NOT a hand-maintained list of tool names here. The gateway
// already classifies every tool by consequence in gateway.tool_risk_classes
// (seeded in MemorySetup/sql/906_seed_gateway.sql, exposed by
// GET /gateway/tool-risk-classes), and "did this change anything in the world"
// is exactly the question that table already answers. Reusing it means a tool
// added to the seed file shows up correctly here with no frontend change.

const READ_ONLY = 'read_only'

// Fetched once per page load and memoized at module scope. The table changes
// only when the seed file does — i.e. on deploy, never mid-session — so
// re-fetching it per run or per render would be pure waste. The promise itself
// is cached rather than the result, so concurrent callers during the first
// load share one request instead of racing.
let riskClassPromise = null

export function loadRiskClasses() {
  if (!riskClassPromise) {
    riskClassPromise = api
      .listToolRiskClasses()
      .then((rows) => new Map((Array.isArray(rows) ? rows : []).map((r) => [r.tool_name, r.risk_class])))
      .catch((err) => {
        // A failed load must not blank the transcript. Reset so a later
        // render can retry, and hand back an empty map — with no
        // classifications every task counts as an action (see
        // partitionTasks), which shows too much rather than too little.
        riskClassPromise = null
        console.warn('Could not load tool risk classes; showing every step:', err.message)
        return new Map()
      })
  }
  return riskClassPromise
}

/** Splits a run's tasks into the ones worth showing and the plumbing.
 *
 * A task is a lookup only when its tool is positively known to be read_only.
 * Everything else is an action — including a task with tool_name: null (a
 * reasoning step the planner couldn't map to a tool, which is still something
 * the agent decided to do) and any tool missing from the table.
 *
 * Defaulting the unknown case to *action* is deliberate and mirrors
 * APIs/app/gateway.py's own get_risk_class, which defaults an unregistered
 * tool to write_financial. Unknown means "treat as consequential" on both
 * sides of the wire: the worst outcome here is showing a step that didn't
 * need showing, never quietly hiding one that changed something.
 */
export function partitionTasks(tasks, riskMap) {
  const actions = []
  const lookups = []
  for (const task of tasks || []) {
    const isLookup = task.tool_name && riskMap?.get(task.tool_name) === READ_ONLY
    ;(isLookup ? lookups : actions).push(task)
  }
  return { actions, lookups }
}

const MAX_LABEL = 42

// Where a description stops being a label and starts being a sentence. The
// planner is now asked for a 2-5 word imperative (src/prompts/planning_base.md),
// but that's an instruction to a model, not a guarantee — this is the
// deterministic fallback for when it writes prose anyway.
const CLAUSE_BREAKS = [' — ', ' – ', ', ', ' so that ', ' so ', ' in order to ', ' because ', ' using ', ' via ']

/** The short checklist label for one task. Never the only copy of the text —
 * every caller also puts the full description in a title attribute, so
 * trimming here loses nothing a hover can't recover. */
export function shortLabel(description) {
  let text = (description || '').trim()
  if (!text) return 'Step'

  for (const sep of CLAUSE_BREAKS) {
    const at = text.indexOf(sep)
    if (at > 0) text = text.slice(0, at)
  }
  text = text.replace(/[.,;:\s]+$/, '')

  if (text.length > MAX_LABEL) {
    // Cut on a word boundary rather than mid-word, then ellipsize.
    const cut = text.slice(0, MAX_LABEL)
    const lastSpace = cut.lastIndexOf(' ')
    text = `${(lastSpace > 20 ? cut.slice(0, lastSpace) : cut).replace(/[.,;:\s]+$/, '')}…`
  }
  return text
}

/** Whether every action has finished one way or another — drives the plan
 * card's preamble ("Here's the plan" vs "Here's what I did"). */
export function allSettled(actions) {
  return actions.length > 0 && actions.every((t) => ['done', 'failed', 'skipped'].includes(t.status))
}
