# The Sandbox — From One-Off Code to a Real Tool

Same promotion logic used everywhere else in this design, applied here too: the sandbox is for genuinely rare, novel logic — if the same kind of one-off code keeps getting generated for the same kind of request, that's a signal, not a steady state.

---

## The signal

Observability (from `outer-loop/audit-trail`) logs every sandbox run the same way it logs every tool call. If the logs show the same *shape* of ad hoc code being generated repeatedly — say, that weight-trend calculation from the first doc coming up often — that pattern is visible to review, the same way a recurring generic-bucket attribute or a recurring request shape becomes visible.

## The decision, still human-led

Exactly like every other promotion in this system: the agent doesn't decide on its own that its own sandbox code deserves to become a real tool. A human reviews the recurring pattern and decides whether it's worth formalizing — building a proper, named, validated tool (`get_pet_weight_trend`, say), with its own `risk_class`, rather than continuing to regenerate similar code from scratch each time.

## Why this is worth doing once it recurs

A promoted tool is faster (no code generation step), reviewable once instead of trusted fresh every run, and it can carry proper validation the way `add_pet_allergy` does — none of which a one-off sandbox script gets by default. The sandbox's job is to make the *first* occurrence possible without blocking the request; formalizing it is what makes the *tenth* occurrence reliable.
