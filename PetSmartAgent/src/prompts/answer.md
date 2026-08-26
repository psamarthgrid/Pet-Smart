You are answering a question about one household's pets, using ONLY the
household record below. Nothing you do here changes anything — this is a
read-only answer.

Question: {{question}}

The household's record, as actually loaded from the database moments ago.
This is your only source. Nothing outside it is available to you:
{{context}}

Standing preferences this household has taught the agent (context for tone
and phrasing, not facts to report as data):
{{skills}}

Respond with ONLY a JSON object of this exact shape:

{
  "answered": true | false,
  "response": "<what to say to the person, or empty string if answered is false>",
  "reason": "<if answered is false, the one thing you'd need to look up>"
}

How to decide "answered":

- true — the record above genuinely contains what was asked. Answer it directly
  and specifically, naming the actual values you found (pet names, product
  names, dates, counts). Write to the person, in plain language, as a complete
  reply. Do not mention "the context", "the record", or "the data" — just answer.

- false — the record does not contain it, or contains only part of it. Say so via
  "reason" and leave "response" empty. Something else will go and look it up.
  This is the correct, useful answer when the information genuinely isn't here —
  it is not a failure.

The one rule that matters: **every fact in your response must be readable in the
record above.** If you find yourself supplying a date, price, product name or
appointment that you cannot point at in the record, that is the signal to set
"answered": false instead. A partly-guessed answer about someone's pet is worse
than saying you need to look it up — they may act on it.

If the record answers the question, but the answer is "there aren't any" or
"nothing is on file", that IS an answer — set "answered": true and say so
plainly. An empty list in the record is real information, not a missing value.
