# Pet Family Agent — Tool & Memory Design Framework

**Note on sourcing:** same caveat as the other docs in this folder — the source deck names the services (MCP tools, BigQuery, Bigtable, Vector Search, the Agent & Skill Registry) but doesn't specify how new categories of pet data should be divided between dedicated tools and generic storage. Everything below is the framework worked out in conversation, meant as a starting decision-tool for the scoping session — not a confirmed spec.

---

## 1. The core principle

**One tool per distinct behavior, not one tool per category name.**

It's tempting to assume every new kind of pet data ("allergy," "vaccine," "likes," "mobility need"...) needs its own tool. It doesn't. Two categories only need *separate* tools if they actually behave differently — different write permissions, different validation, different downstream consequences. If two categories behave identically, they should share one tool.

---

## 2. The decision test

Ask these three questions about any category of pet data:

1. **Can a pet parent (or associate) legitimately write this through conversation** — or is the truth owned elsewhere (a vet partner, a payment processor)?
2. **Does getting it wrong have a real consequence** — a bad product recommendation, a blocked/unsafe booking, a financial charge — or is it purely descriptive context?
3. **Does writing it need validation**, or does anything trigger downstream (re-checking a subscription, gating a booking tool)?

**If the answers match an existing tool exactly → reuse it.**
**If any answer differs → it earns its own dedicated tool.**
**If the answers are all "no" (freely writable, no real consequence, no validation, no side effect) → it belongs in the generic attribute bucket, no new tool at all.**

---

## 3. The three-way memory split, restated for this purpose

| Tier | Where it lives | What qualifies |
|---|---|---|
| **Dedicated structured field + dedicated tool(s)** | Its own typed field (BigQuery/Bigtable) | Allergy, vaccine/health, boarding preference, active subscriptions, skills — anything that fails the "all no" test above |
| **Generic attribute bucket** | One shared `attributes` array, one shared `get/set_pet_attributes(category, value)` tool | Likes, dislikes, behavior notes — low-stakes, no validation, no policy effect, category name is just a string, not a schema element |
| **Vector Search** | Embeddings + metadata, alongside either of the above | Free text that needs to be found *by meaning* later — chat observations, vet narrative notes, product descriptions. Orthogonal to the split above: a generic-bucket "like" or a dedicated allergy note's free-text portion can both also get embedded for semantic recall |

---

## 4. Applied to categories discussed so far

| Category | Dedicated tool? | Why |
|---|---|---|
| Allergy | ✅ Yes — `get_pet_allergies` / `add_pet_allergy` | Owner *can* write it, but needs taxonomy validation and triggers an Autoship conflict check |
| Vaccine / health record | ✅ Yes — `get_pet_vaccine_records`, **no setter** | Read-only; truth lives with the vet partner, not the pet parent |
| Boarding preference / suite hold | ✅ Yes, tied to Services Booking MCP | Real booking action — money and physical capacity involved |
| Active subscriptions (Autoship) | ✅ Yes, tied to Ordergroove MCP | Real charges |
| Skills (the "always grain-free" rule mechanism) | ✅ Yes, but as a governance mechanism, not a data category — `teach_skill` / `list_skills` / `revoke_skill` | Versioned, audited, tighten-only enforcement — structurally unlike a data field |
| Likes / dislikes / behavior notes | ❌ No — generic `get/set_pet_attributes` | No validation, no write restriction, no policy effect |
| Dietary preference (brand/flavor, non-allergy) | 🤔 Gray area | Looks like a "like," but if it directly drives Autoship reorder contents, a typo could silently break a reorder — lean dedicated if it feeds an action, generic if it's just descriptive |
| Mobility need (example of a brand-new category) | Starts generic, may get promoted | See §5 |

---

## 5. What happens when a genuinely new category shows up

This is the part most likely to come up in practice, so it's worth having the flow written down.

**Step 1 — Runtime, automatic, no engineering involved.**
The first time anyone says something that doesn't map to an existing dedicated tool (e.g., "Bella needs a wheelchair for her back legs"), it lands in the generic attribute bucket automatically:
```json
{ "category": "mobility_need", "value": "wheelchair-assisted", "source": "chat", "added_on": "2026-08-10" }
```
Nothing breaks, nothing needs deploying. This is true for *any* unanticipated category, by design.

**Step 2 — A signal surfaces.**
Someone — a PM reviewing generic-bucket entries, an analytics job, or an incident where a wrong recommendation happened — notices this category (a) recurs often, or (b) actually has consequences if mishandled. This is the generic bucket doing double duty as a discovery mechanism, not just a fallback.

**Step 3 — A human decision to formalize it.**
Run it through the decision test in §2. If it fails the "all no" test, it gets promoted.

**Step 4 — Build the dedicated tool.**
New typed field, new `get_/add_` tool pair, appropriate validation, appropriate side effects (e.g., flag the boarding tool so it can't assign a non-accessible suite).

**Step 5 — Register + optionally backfill.**
New tool registered in the Agent & Skill Registry so the agent can start calling it; old generic-bucket entries under that category name can be migrated into the new structured field so history isn't lost.

**What never happens:** the agent itself never creates a new tool, a new field, or decides on its own that a category deserves structure. It only ever calls what's already registered — promotion is always a deliberate, human-led step.

---

## 6. Quick checklist for the scoping session

When a new category of pet/household data comes up during scoping, ask in order:

1. Does this already resemble an existing dedicated category's behavior? → reuse that tool's pattern.
2. Is the pet parent/associate a valid source of truth for it, or does it belong to an external system? → decides whether a write path exists at all.
3. Would a wrong or malformed entry cause a bad recommendation, a bad booking, or a financial issue? → decides whether it needs validation and a dedicated tool now, rather than later.
4. If none of the above apply → default to the generic attribute bucket. Don't pre-build a dedicated tool for a category that hasn't shown real signal yet.
