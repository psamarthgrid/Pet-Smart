# Skills — How They Actually Get Applied

The question that matters most: does a skill just sit there hoping the model remembers it, or is it actually enforced? The honest answer is a split — and which side a skill falls on depends on the consequence of getting it wrong.

---

## Two tiers, not one mechanism

**Tier 1 — Contextual (best-effort).** Loaded once per session, alongside the pet's other facts (allergies, preferences), during the Context step of the inner loop. The model has it available while planning and acting, the same way it has Bella's breed or Max's boarding history. If it's occasionally missed, the consequence is mild — a forgotten photo, not a real problem.

*Fits:* Boarding preferences, grooming notes, communication style — anything where an occasional miss is just an annoyance.

**Tier 2 — Deterministic (actively invoked).** Compiled into an actual rule that a real piece of code checks, at the exact moment it matters — not left to the model noticing something in its context. This doesn't rely on the model "remembering" anything.

*Fits:* Spending thresholds, allergy-safety, anything with a real financial or safety consequence.

---

## Spending, specifically — invoked, not just remembered

This is the case you asked about directly. "Ask before any charge over $50" isn't a note the model happens to have — it's a condition the **Policy Engine checks on every transaction-shaped tool call**, every time, regardless of what the model was thinking. The flow looks like:

1. Inner loop decides to call a tool that charges money (e.g. `expedite_autoship_order`)
2. Before that action is allowed to actually fire, the Policy Engine checks: does this cross a threshold, given the household's own skills?
3. If yes → pauses, sends the approval question, waits for a real "yes"
4. Only then does the charge happen

So Spending skills aren't "in the model's memory hoping it asks" — they're wired into the same checkpoint every transaction already has to pass through.

## Food/allergy safety — ideally the same treatment

By the same logic, "never suggest a substitute with grain" shouldn't rely on the model recalling Bella's allergy at the right moment either. The reliable version: the substitution tool itself takes the allergy list as an input and refuses to return a grain product — enforced in the tool's own code. The skill entry mostly exists so the person can *see* the rule and turn it off — the actual safety enforcement lives one level lower, in the tool, not in the skill.

---

## The takeaway

**Not every skill is applied the same way.** Some are just helpful context the model carries around. The ones that matter — money, safety — get compiled into an actual check that fires at a specific moment, independent of whether the model "noticed" anything.
