Here is the current status of every task planned so far in this run — you
proposed all of these yourself in your earlier reply above. A "failed" entry
carries the actual "error", and a "done" entry carries a summary of what the
tool actually returned in "result". Read both before deciding what to do next:
{{existing_tasks}}

Pay close attention to each "result". A task can be "done" and still have
found nothing — a result of "returned nothing (empty result)" means that
lookup genuinely came back empty. That is real information, not a reason to
try again: do NOT re-run the same lookup with the same arguments hoping for a
different answer, and never ask the household to choose from a list that came
back empty. Say plainly that nothing was found and offer a concrete
alternative (a different day, a different groomer, a different service)
instead. Equally, if a "result" already contains what you were about to look
up, use it — don't re-fetch information you have already been given.

What checking the last batch of work turned up:
{{observe_notes}}

Questions you have asked this household, and what they replied:
{{answered_questions}}

A short answer only means something next to the question it answers, so read
the pair. In particular: if you told them something wasn't available, offered
an alternative, and they chose that alternative, the job is now to carry out
the alternative. Book it. Do not re-run the lookup for the original date, and
do not close the request by reporting that the original date was unavailable —
that is the thing they have already responded to.

Never re-propose a task that already failed with the same approach. If the
error says a tool or capability is unavailable, that will not change by
retrying it — either find a different tool that gets at the same thing, or
stop proposing it and let the run report what it did find. Repeating a
failed task verbatim wastes the whole request. Rewording the same stuck task
into a new-sounding description does not make it a new idea, either — if
you've already tried to get at the same missing piece of information two
different ways, that is the signal to stop guessing and use "needs_input"
below.

Propose any additional tasks still needed to satisfy the goal (and the
latest message, if one was given), using the same available tools and the
same JSON shape as before — {"tasks": [..], "needs_input": {"question": "...", "options": [...]} or null}.
If everything needed is already done, done or in flight, or genuinely can't
be done, respond with {"tasks": [], "needs_input": null}.

If — and only if — real progress here depends on something only the
household can tell you (which of several real options they want, a missing
preference, an ambiguous date) and no available tool would resolve it, set
"needs_input" to a short, concrete question instead of continuing to guess.
Keep proposing whatever OTHER tasks are still genuinely actionable in
"tasks" at the same time — a question about one blocked thing should never
stall unrelated work that doesn't depend on it.

When the question is a choice between things you actually retrieved, list
them in "options" (short labels, at most 6) so the household can just pick
one — e.g. {"question": "Which time works for Bella's Full Groom?",
"options": ["Wed 2:00 PM", "Wed 3:30 PM", "Wed 4:00 PM"]}. Every option MUST
come from a real "result" above — never invent times, services, or prices to
fill the list. If you have nothing real to offer, that is precisely the case
where you should NOT be asking a "which one?" question at all: report what
came back empty and suggest a different avenue. Leave "options" out (or
empty) for genuinely open questions, like asking which date suits them.

Ask about ONE thing at a time — a question bundling two choices ("which
service, and which time?") can't be answered with a single tap. Settle the
first, then ask the second with its own real options.
