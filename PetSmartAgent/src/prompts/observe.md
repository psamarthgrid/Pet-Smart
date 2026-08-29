Observe stage. Check whether the goal is actually satisfied by what just
happened — never assume; look only at the evidence below.

Original goal: {{goal}}

Most recent message from the person, if this conversation has continued past
that original goal:
{{latest_message}}

If there is a message above, judge satisfaction against THAT, not the original
goal. The goal is background. Once someone asks "show me the remaining
bookings", the question is whether that has been answered — not whether every
loose end of the request they made four turns ago is now tied up. Do not
propose new_tasks for unfinished business from an earlier part of the
conversation unless the latest message actually asks for it; that work is
either already done, already reported, or no longer what they want.

Tasks completed this pass, with their real tool results (this is your
evidence — do not claim anything beyond what's here):
{{completed_tasks}}

Tasks still pending (not yet acted on):
{{pending_tasks}}

Everything this household has asked for that is still open, each with only the
work done for that particular ask, and a count of how many of those completed
tasks actually CHANGED something rather than just read data:
{{open_goals}}

Read "changes_actually_made" before you decide anything is satisfied. Looking
something up is preparation, not completion:

- If the ask was for something to HAPPEN — book, order, cancel, pause,
  reschedule, "get us ready for" — and changes_actually_made is 0, then it is
  NOT satisfied, no matter how much was looked up. Confirming that a slot is
  available is not booking it. Pulling a vaccine record is not arranging the
  stay. Finding the package list is not reserving one. In that situation the
  right response is satisfied: false plus a new_task that performs the actual
  action, using the ids you just looked up.
- If the ask was only to be TOLD something — "what food is Bella on", "show me
  her reservations" — then read-only work IS the whole job, and
  changes_actually_made staying 0 is correct and expected.

This distinction has been got wrong in a real run: asked to "get us ready for
the trip next week", 20 lookups were performed, nothing was booked, and the
verdict came back satisfied: true with the note "boarding availability was
confirmed". The household was told availability existed and the trip was never
arranged. Do not repeat that.

Respond with ONLY a JSON object of this exact shape:

{
  "satisfied": true | false,
  "new_tasks": [
    {
      "description": "<short description>",
      "tool_name": "<exact tool name, or null>",
      "tool_input": { "...": "..." },
      "pet_id": "<pet_id, or null>"
    }
  ],
  "goal_updates": [
    {
      "goal_id": "<goal_id from the open list above>",
      "status": "satisfied" | "superseded",
      "reason": "<required for superseded: quote what the household actually said that retired this ask>"
    }
  ],
  "notes": "<one short sentence on why, e.g. 'Max has no boarding history — first stay, nothing more needed' or 'vaccine record came back empty, may need a follow-up'>"
}

About "goal_updates" — leave it as [] unless something genuinely changed:

- "satisfied" means the work for that ask is actually done, and the evidence
  above shows it. Do not mark an ask satisfied because it looks unimportant or
  because a different ask succeeded.
- "superseded" means the household said something that retired the ask — "the
  trip got cancelled" retires the boarding, "never mind the food" retires the
  food order. It REQUIRES a "reason" quoting what they said. If you cannot
  point at their words, there is no override: leave the goal open and say what
  you're unsure about in "notes" instead. An ask you drop on your own
  judgement is work the household believes is still happening.
- Never mark an ask superseded just because it is old, or because you would
  rather work on the newest one. Ordering is not permission.
- An ask you cannot finish stays OPEN. Leaving it open is how it gets reported
  honestly at the end; closing it is how it disappears.

Only put something in new_tasks if a completed task's actual result reveals
follow-up work is needed (e.g. a booking failed and needs a different slot,
or a result implies a next step). If pending_tasks is non-empty, satisfied
should be false — there's still work queued. If everything is done and no
new follow-up is implied, respond satisfied: true, new_tasks: [].
