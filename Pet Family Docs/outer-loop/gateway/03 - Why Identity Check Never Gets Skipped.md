# The Gateway — Why the Identity Check Never Gets Skipped

The one rule that has no exceptions, worth stating on its own so it never gets lost in the risk-class discussion.

---

## Two checks, two different weights

- **Policy / approval check** — conditional. A read has nothing to threshold-check, so it's entirely reasonable for a tool's `risk_class` to skip this step.
- **Identity & authorization check** — never conditional. This one runs on *every single call*, reads included, with no flag that turns it off.

## Why a read still needs this check

"It's just a read" is exactly the kind of assumption that causes real data leaks. A read with no permission check isn't harmless — it's a leak, just a quiet one instead of a costly one. If `get_pet_allergies` skipped identity checking, nothing would stop one household's session from pulling another household's pet data — no charge would fire, nothing would look wrong in a log, but the isolation the whole system depends on would already be broken.

## The rule, stated plainly

**A tool's `risk_class` can exempt it from the approval gate. Nothing exempts a tool from the identity check — not its risk class, not being read-only, not being "obviously safe."** Every call runs as a specific, scoped person, every time, without exception.
