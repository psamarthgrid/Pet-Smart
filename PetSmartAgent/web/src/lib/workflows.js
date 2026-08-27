// "Workflows" derived from real run history rather than a stubbed list.
//
// There is no agent.workflows table — what actually exists is agent.runs, and
// a thing this household asks for repeatedly IS its recurring workflow. So the
// page groups runs by what was asked for and reports what genuinely happened.
//
// GET /agent/runs returns agent.runs rows only — no joined approval count — so
// the badge is built from columns that are really there (trigger_type, status,
// created_at) and never from a number the endpoint doesn't return.

/** Goals differing only by case, punctuation or spacing are the same
 * workflow. Deliberately conservative: this groups obvious repeats, not
 * paraphrases — two differently-worded requests for the same thing stay
 * separate rather than being merged on a guess. */
function normalizeGoal(goal) {
  return (goal || '')
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, '')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ')
}

export function deriveWorkflows(runs) {
  const groups = new Map()

  for (const run of runs || []) {
    const key = normalizeGoal(run.goal)
    if (!key) continue
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(run)
  }

  const workflows = []
  for (const [key, groupRuns] of groups) {
    // listRuns already returns newest-first (ORDER BY created_at DESC), so the
    // first entry is the latest — no re-sort needed.
    const latest = groupRuns[0]
    workflows.push({
      key,
      name: latest.goal,
      runs: groupRuns.length,
      latest,
      scheduled: groupRuns.some((r) => r.trigger_type === 'scheduled'),
      waiting: groupRuns.some((r) => r.status === 'awaiting_approval'),
      lastStatus: latest.status,
      lastRunAt: latest.created_at
    })
  }

  return (
    workflows
      // A goal asked once is not a workflow — it's just a conversation, and
      // it's already in the chat's "Earlier" list. Without this the page fills
      // up with every one-off ever sent (including smoke tests), which makes
      // the word "workflow" mean nothing. Scheduled runs are the exception:
      // something on a schedule is recurring by definition even on its first
      // firing.
      .filter((w) => w.runs > 1 || w.scheduled)
      // Most-repeated first, then most-recent — the thing you do every month
      // should outrank a one-off from an hour ago.
      .sort((a, b) => b.runs - a.runs || new Date(b.lastRunAt) - new Date(a.lastRunAt))
  )
}

/** The card badge, matching the mock's two pill styles (#ch13b's right rail:
 * green "Automated", cream "1 approval"). */
export function workflowBadge(workflow) {
  if (workflow.scheduled) return { text: 'Automated', tone: 'green' }
  if (workflow.waiting) return { text: 'Needs your OK', tone: 'cream' }
  return { text: `Ran ${workflow.runs}×`, tone: 'plain' }
}
