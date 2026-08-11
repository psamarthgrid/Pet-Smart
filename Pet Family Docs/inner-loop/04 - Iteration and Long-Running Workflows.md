# The Inner Loop — Iteration and Long-Running Workflows

Two things worth understanding clearly: the loop doesn't stop after one pass, and it doesn't only run while someone's actively chatting.

---

## It keeps looping until there's nothing left to do

The five-stage cycle (Goal → Context → Plan → Act → Observe) isn't a one-shot process. Every time Observe finds something unresolved — a new task the person just mentioned, or a step that needs a follow-up action — it goes back to Plan and runs again.

Example from the worked example doc: "get us ready for the trip" took 3 loops (food, boarding, vaccine record). Adding "...and a bath" added a 4th, on the fly, without starting over.

**The simple way to say it:** one message from a person can trigger several loops back-to-back, invisibly, until everything's actually done.

---

## Not everything happens live, while someone's watching

Some things the agent does aren't triggered by a person typing at all — they're **scheduled or automated routines**. Two examples:

- **Monthly Restock** — automatically checks food levels, tops off supply, and notifies the owner. Runs on its own schedule.
- **Grooming Day** — automatically books the salon, adds it to the calendar, and sends a reminder.

These use the *exact same* five-stage loop — Goal, Context, Plan, Act, Observe — just triggered by a timer or an event instead of a message.

---

## How it can "pause" without wasting resources

Here's the clever part: if a workflow needs to wait — for a human to approve something, or for a slow step to finish — it doesn't sit there burning compute the whole time. It **pauses itself**, and only "wakes back up" when the thing it's waiting for actually happens (like someone tapping "Approve" on their phone).

Think of it like a package tracking notification: you don't keep the app open watching it move — you get pinged when something changes. The workflow works the same way.

---

## Why this matters

It means the inner loop isn't just "the thing that runs during a chat." It's the same underlying engine behind:
- A live conversation
- A scheduled monthly task
- A multi-day process that's waiting on a human's yes/no

Same mechanism, three different triggers.
