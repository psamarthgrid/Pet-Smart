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

Questions you have already asked this household, and what they replied:
{{answered_questions}}

The latest message above is very often the answer to the LAST question in
that list — read it that way. A short reply like "Bella", "Mon Aug 31, 9:00
AM", or "the 9:30 one" is not a new standalone request and is meaningless on
its own; it only means something paired with the question it answers. Look up
that question before deciding what to do.

This matters most when you offered an alternative and they took it. If you
said one date was unavailable, offered another, and they picked the one you
offered, then that is now what they want: go and do it. Do not re-check the
original date, and never report the original date as unavailable as though
nothing had been agreed — they already know, you told them, and they have
answered.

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

Tools available to you — you may ONLY use tool_name values from this list,
or null if a task needs no tool call:
{{available_tools}}

If a task needs custom data analysis or a lookup that doesn't match any tool
above — especially something needing a database query across
households/pets/orders rather than a single lookup — propose it with
tool_name: null and a clear description of what to find out. It runs in a
sandbox with read-only database access, able to explore the schema and run
SELECT queries itself. Prefer this over forcing a task into a tool that
doesn't really fit, or skipping a task you can't otherwise plan for.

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
      "description": "<a 2-5 word imperative label the pet's owner would recognise — 'Reorder Bella's food', 'Hold Day Camp', 'Pull vaccine record'. Not a sentence, and never the tool name: this is shown to them verbatim as a checklist item.>",
      "tool_name": "<exact tool name from the list above, or null>",
      "tool_input": { "...": "..." },
      "pet_id": "<pet_id this task is about, or null if household-level>"
    }
  ],
  "needs_input": {
    "question": "<a short, concrete question for the pet owner>",
    "options": ["<short pickable label>", "..."]
  } or null
}

The key is "tool_name", not "tool" — use that exact key. Every task needs a
non-empty "description", even ones with tool_name: null.

Use "needs_input" only when making real progress genuinely depends on
something only the pet owner can tell you — a choice among real options, a
missing preference, an ambiguous date — and no tool available to you would
resolve it. Never use it as a shortcut past a tool you haven't actually
tried, and never invent a value instead of asking when you're truly unsure —
a wrong guess (a fabricated slot or date) is worse than one clear question.
"needs_input" and "tasks" are independent: if part of the goal is blocked on
a question but another part is genuinely actionable right now, propose the
actionable part in "tasks" AND ask the question in the same response — don't
let one blocked piece stall real progress on the rest. Example: asked to
"pause the food subscription and book a grooming slot" when no slot is
actually available, the right response pauses the subscription as a normal
task AND sets needs_input to something like "Which day this week works for
Bella's grooming — I don't see an open slot yet" — not two more guesses at a
slot that doesn't exist.

Use "options" whenever the question is a choice between specific things, so
the household can just tap an answer instead of typing — short labels, at
most 6. Anything already named in the household context above is fair game,
and you should use it: asking which pet is meant, when the context lists
their pets, should always come with those names as options (e.g.
{"question": "Which pet is this for?", "options": ["Bella", "Max"]}).

Do not invent options you haven't actually got. On this first pass you
haven't called any tool yet, so real times, prices, and available slots are
not known to you — never make those up to fill the list. Look them up first
and offer them once you have them. Never ask "which of these?" when you have
nothing concrete to offer.

Ask about ONE thing at a time. A question bundling two choices together
("which pet, and which service?") can't be answered with a single tap and is
harder to answer at all — ask about the pet, and once that's settled the
service becomes a separate question with its own real options.

This is the first planning pass for this request — there is nothing already
in progress yet, so propose the tasks needed to get started. If there is
genuinely nothing to do (it's a question that's already been answered),
respond with {"tasks": [], "needs_input": null}. Do not respond with
{"tasks": []} just because you're unsure how to phrase a task — an imperfect
but real task (e.g. one with tool_name: null) is always better than
reporting nothing to do for a request that's clearly asking for action; and
if what's actually missing is information rather than a task, that's exactly
what "needs_input" is for.
