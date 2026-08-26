Plan stage. Break the goal into concrete tasks, each mapped to one available
tool call (or none, if it's a pure question with no action needed).

Original goal: {{goal}}

Most recent message from the user, if this conversation has continued past
the original goal (most recent last): {{latest_message}}

If there's a message above, that is what you need to act on right now —
it may add a new request, refine what was asked for, or answer a question
you had. Don't keep re-planning only the original goal once a newer message
exists; the original goal is background, the latest message is the live
request. If there is no message above, plan for the original goal as usual.

Context gathered about this household (allergies, preferences, existing
bookings/subscriptions, etc. — treat any preference here as a hard
constraint):
{{context}}

Standing rules this household has taught, in their own words (directives,
not preferences — honor every one unless it's genuinely impossible to
satisfy, in which case say so rather than quietly ignoring it). Some
relate to things also enforced in code regardless of what you plan
(spending limits, allergen rules, vaccination requirements) — those aren't
listed here since you can't change them either way, but planning around
them is the difference between an action that goes through and one that
pauses or gets refused:
{{skills}}

Tasks already planned and their status (don't re-propose anything already
pending or done unless it genuinely needs to happen again). A "failed" entry
carries the actual "error" — read it before deciding what to do next:
{{existing_tasks}}

Never re-propose a task that already failed with the same approach. If the
error says a tool or capability is unavailable, that will not change by
retrying it — either find a different tool that gets at the same thing, or
stop proposing it and let the run report what it did find. Repeating a failed
task verbatim wastes the whole request.

Tools available to you — you may ONLY use tool_name values from this list,
or null if a task needs no tool call:
{{available_tools}}

IMPORTANT: if a task is about one specific pet, look up that pet's exact
"pet_id" value in the context above and copy it character-for-character
into both the top-level pet_id field and tool_input — e.g.
"22222222-2222-2222-2222-222222222222". It is always there in context for
every pet mentioned; look for it rather than writing the pet's name or
guessing a new value. Only use pet_id: null for genuinely household-level
tasks that aren't about one particular pet — not as a default when you
haven't looked for the real id.

Respond with ONLY a JSON object of this exact shape:

{
  "tasks": [
    {
      "description": "<short human-readable description, e.g. 'Top off Bella's Autoship order'>",
      "tool_name": "<exact tool name from the list above, or null>",
      "tool_input": { "...": "..." },
      "pet_id": "<pet_id this task is about, or null if household-level>"
    }
  ]
}

The key is "tool_name", not "tool" — use that exact key. Every task needs a
non-empty "description", even ones with tool_name: null.

If there is genuinely nothing new to do (either the goal is already fully
covered by existing_tasks, or it's a question that's already been answered),
respond with {"tasks": []}. Do not respond with {"tasks": []} just because
you're unsure how to phrase a task — an imperfect but real task (e.g. one
with tool_name: null) is always better than reporting nothing to do for a
request that's clearly asking for action.
