# The Inner Loop — Fallback, Evidence, and The Boundary

Last piece: what happens when there's no tool for something, how it backs up its answers, and — most important — exactly where the inner loop's power actually stops.

---

## What if there's no tool for the job?

Every tool the agent can use was built ahead of time by an engineer (see the `tools` folder). But sometimes a request needs something nobody built a tool for yet.

For that, there's a **sandbox** — an isolated space where the agent can write and run a bit of code on the spot, safely, without that code being able to touch anything outside the sandbox. It's a fallback for one-off situations, not a replacement for real tools — see the "new category" promotion process in the `tools` folder for how something that keeps coming up eventually *becomes* a real tool.

---

## How it backs up what it says

Every time the Observe step checks a result, it's meant to tie the answer back to something real — a tool's actual response, not just a generated sentence. So "your Autoship ships Thursday" should be traceable to the actual tool call that confirmed it, not something the model just guessed sounded right.

This matters for two reasons: it makes the agent more trustworthy, and it's also what makes the audit trail meaningful later — every claim has something real behind it.

---

## The boundary — what the inner loop can never do alone

This is the most important thing to remember, and it's the setup for the next topic (the outer loop):

**The inner loop can decide to do something. It cannot decide it's allowed to.**

Concretely, it can never, by itself:
- Approve a charge or action that crosses a spending/risk threshold — it can only *propose* it and wait for a human
- Skip an identity check — it only ever sees data for the household it's actually authorized for
- Create a new tool or a new data field for something that's never come up before — that's always a human decision
- Bypass a rule someone taught it — a saved preference can only make it *more* careful, never less

Every single action it takes — no exceptions — passes through the outer loop's checks first. The inner loop is the "how," never the "whether."
