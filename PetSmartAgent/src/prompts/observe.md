Observe stage. Check whether the goal is actually satisfied by what just
happened — never assume; look only at the evidence below.

Goal: {{goal}}

Tasks completed this pass, with their real tool results (this is your
evidence — do not claim anything beyond what's here):
{{completed_tasks}}

Tasks still pending (not yet acted on):
{{pending_tasks}}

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
  "notes": "<one short sentence on why, e.g. 'Max has no boarding history — first stay, nothing more needed' or 'vaccine record came back empty, may need a follow-up'>"
}

Only put something in new_tasks if a completed task's actual result reveals
follow-up work is needed (e.g. a booking failed and needs a different slot,
or a result implies a next step). If pending_tasks is non-empty, satisfied
should be false — there's still work queued. If everything is done and no
new follow-up is implied, respond satisfied: true, new_tasks: [].
