# The Outer Loop — The Six Governance Pieces

**In one line:** if the inner loop is "figure it out and do it," the outer loop is "is this actually allowed." It wraps around every single action the inner loop takes — no exceptions — and it's the part Petsmart owns and controls, not the vendor.

There are six named pieces:

| Piece | In plain words |
|---|---|
| **Agent & Skill Registry** | The master list of every tool, skill, and workflow that exists — and who's allowed to use each one |
| **Identity & fine-grained authz** | Makes sure every action runs *as the specific person asking* — never with broader access than that one person actually has |
| **Policy engine** | The rulebook. Checks every action against limits before it's allowed to happen (e.g. "charges over $50 need approval") |
| **Human approval** | The "pause and ask a real person" gate, for anything the policy engine flags as risky enough |
| **Evaluation & guardrails** | Ongoing quality checking — is the agent behaving well over time, not just per single action |
| **Observability, replay & rollback** | The record-keeping — what happened, when, so it can be reviewed later or undone |

---

## Why this is the actual point of the whole system

Most "AI agent" products only give you the inner loop — a smart thing that suggests and answers. The outer loop is what turns that into something a business can actually **own**, because Petsmart itself can:

- Register a new tool
- Publish a new skill
- Define a new workflow
- Add a sub-agent
- Tighten a policy rule

...all without waiting for a vendor to ship an update. That self-serve control is the real difference between *renting* an AI feature and *owning* a platform.

The rest of the docs in this folder go through each piece in more depth, and end with a worked example showing all six in action on one real request.
