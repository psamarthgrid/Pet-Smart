# Skills — How They Get Grouped

Two independent dimensions. They answer two different questions, and both are needed.

- **Scope** answers: *whose behavior does this rule change?* — a security/visibility boundary.
- **Domain** answers: *what part of behavior does it touch?* — just for organizing what a person sees.

---

## By scope

| Scope | Meaning | Example |
|---|---|---|
| **Pet** | Applies only to one specific pet | Bella's grain-free rule doesn't touch Max |
| **Household** | Applies across the whole account, regardless of which pet | "Ask before any charge over $50" |
| **Internal role** | Applies only within staff tooling — merchandiser, ops associate | Never visible to any customer session, and vice versa |

## By domain

| Domain | Example skill |
|---|---|
| Food | Bella = grain-free |
| Food | Cleo = sensitive-stomach food only |
| Boarding | Same suite, photo on day two |
| Grooming | Max = nervous around loud dryers, quiet room |
| Spending | Ask before any charge over $50 |
| Communication | Text, don't call |
| Promotions | Never include Autoship SKUs in flash promos |
| Fulfillment | Route grooming exceptions to regional fulfillment center |

---

## The specific thing worth confirming: Food groups *by domain*, not into one shared entry

Bella's rule and Cleo's rule are **two separate skill records** — different `scope_id` (one points to Bella, one to Cleo) — that both happen to carry the same `domain: "Food"` tag. They're grouped together for *display* (so the Skills tab can show "Food preferences" as one section), but they're stored and enforced independently. Bella's rule never accidentally applies to Cleo.

```json
{ "skill_id": "sk_001", "scope": "pet", "scope_id": "pet_bella", "domain": "food", "rule_text": "Bella = grain-free" }
{ "skill_id": "sk_002", "scope": "pet", "scope_id": "pet_cleo",  "domain": "food", "rule_text": "Cleo = sensitive-stomach food only" }
```

## The specific thing worth confirming: Spending is a different *kind* of grouping

Domains like Food and Boarding hold preferences that sit passively in context and get applied when relevant. **Spending is different in kind** — it's not just a tag, it's a category of rule that gets **actively checked at the exact moment a transaction is about to happen**, not just remembered. See the next doc for exactly how that distinction works.
