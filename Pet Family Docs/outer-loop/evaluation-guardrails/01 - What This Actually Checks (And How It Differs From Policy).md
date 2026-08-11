# Evaluation & Guardrails — What This Actually Checks

This is the one governance piece that isn't a per-action gate. Everything else in `outer-loop/gateway` answers *"is this specific action allowed right now?"* — a yes/no, on one call, in the moment. Evaluation & Guardrails answers a different question: *"is the agent behaving well, in general — right now, and over time?"*

---

## Why the Policy Engine can't cover this

The Policy Engine checks the **consequence of an action** — does this charge cross $50, does this booking cross $400. It has nothing to say about a message that never triggers a tool call at all. A response that's confidently wrong, subtly rude, or quietly ungrounded in any real data would sail straight through the Policy Engine untouched — there's no dollar amount to check, no threshold to cross. That gap is exactly what this piece exists to close.

## Two genuinely different jobs hiding under one name

| | Guardrails | Evaluation |
|---|---|---|
| Timing | Real-time, per message | Ongoing, offline/periodic |
| Checks | Is *this specific message* safe — jailbreak attempts, unsafe content, prompt injection, PII leakage | Is the agent's behavior *trending* well — groundedness rate, plan quality, tone consistency, over many sessions |
| Blocks anything live? | Yes — can refuse or sanitize a message on the spot | No — surfaces a trend for a human to review, doesn't interrupt anyone's conversation |
| Backed by | Model Armor | Vertex AI Gen AI Evaluation |

The next doc goes through each of these properly — they genuinely don't work the same way, so they're worth understanding separately.
