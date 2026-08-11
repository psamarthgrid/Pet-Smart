# Agentic Commerce for the Pet Family — Feature & Content Summary

**Source:** `Pet Family Magazine.html` (a self-contained, bundled interactive artifact — not a literal "magazine," but a scrollable pitch deck/web app)
**Prepared by:** Grid Dynamics, for Petsmart Technology
**Dated in content:** July 24, 2026
**Framing:** "The interactive companion to the presentation" — a technical proposal pitching Petsmart on building a first-party AI agent ("harness") that unifies a pet family's Autoship, grooming, boarding, vet records, and loyalty into one governed, conversational system.

---

## 1. Core Idea

A Petsmart pet-parent household (e.g., two dogs — Bella & Max — and a cat, Cleo) is currently served by **four disconnected flows**: Autoship, Salon/grooming, PetsHotel boarding, and Treats loyalty — plus vet records that live outside Petsmart entirely (at a partner like Banfield).

The pitch: replace this fragmentation with **one agent** that already knows every pet, remembers preferences (e.g., "Bella is grain-free"), and can *act* — not just recommend — across all of it, on Petsmart's own systems, under Petsmart's own policies.

The strategic label for this system is a **"harness"**, not a chatbot or a simple AI agent.

---

## 2. The Maturity Model: Workflow → Agent → Harness

Three escalating tiers of "putting an LLM to work":

| Tier | Description | Character |
|---|---|---|
| **01 · Workflow** | LLM embedded in a fixed, engineer-defined pipeline | Deterministic, brittle off-script |
| **02 · Agent** | LLM + tools in a loop; model chooses next action itself | Flexible, but unbounded/ungoverned alone |
| **03 · Harness** *(this proposal)* | An agent wrapped in a **second, outer loop** that adds policy, identity, audit, evaluation, and rollback | Governed, extensible, ownable |

### The Two Loops
- **Inner loop (execution):** Goal → Context → Plan → Act → Observe → repeat until the goal is met. This is where the actual task gets done (e.g., reordering food, booking boarding).
- **Outer loop (governance, Petsmart-owned):** Registers new tools (MCP), publishes skills, defines workflows, adds sub-agents, and tightens policy. Every inner-loop action passes through it. This is the part a retailer can self-serve and own — as opposed to renting a vendor's black-box "AI agent" feature.

---

## 3. Illustrative Scenario ("Get us ready for the trip")

A worked example used throughout the deck:

1. Pet parent: *"Get us ready for the trip next week — Bella and Max."*
2. Agent resolves both pets' profiles, decomposes into 3 tasks: top off Bella's Autoship, hold Doggie Day Camp for Max, pull Bella's vaccine record for the sitter.
3. Agent calls three MCP tools: Autoship/Subscriptions (expedite), Services Booking (hold), Vet Partner (read-only GET).
4. Policy engine flags only the **one action crossing a $50 threshold** — an $86 Autoship charge — and batches it into a single approval instead of three separate interruptions.
5. Parent approves; charge fires; a follow-up ask ("can she get a bath?") spawns a new task via the same booking tool.
6. Every call is logged individually so any single action (not the whole conversation) can be rolled back later.
7. A new durable **skill** is saved: "Bella = grain-free."

This scenario is used to illustrate the architecture, the policy/approval mechanism, and the skill system concretely.

---

## 4. Positioning vs. Chatbots ("Not a better chatbot — a different tier")

- Compares against **Amazon's Rufus** (~300M customers, ~$12B influenced sales) as the best-in-class example of an *advisory* shopping assistant — it can recommend and route back to checkout, but cannot book a grooming slot, hold a suite, expedite Autoship, or read a vaccine record, because it lacks governed access to Petsmart's systems.
- The differentiator claimed is **agency and governance**, not raw intelligence.
- A first-party harness can act on real operational systems (grooming, boarding, vet care) — something an online-only assistant has no store footprint to match.

---

## 5. Framework: System of Record → System of Action

Maps the pet-commerce value chain in six links:

**System of Record (Petsmart runs today):** STORE (Treats profiles) → UNDERSTAND (Databricks) → RECOMMEND (a *live* marketing agent)
**System of Action (the proposed harness):** ACT (reorder/book/hold) → VERIFY (confirm & approve) → LEARN (feed back into the profile)

Claim: Petsmart already has 70M+ Treats profiles, order/salon/vet history, and a live recommendation agent (+22% salon bookings) — but a *human* still has to act on the recommendation, and that's where value leaks. The harness closes that gap by completing the action, not just suggesting it.

---

## 6. Credibility Section ("Built by us, not guessed at")

Two proof points Grid Dynamics cites for why this isn't a generic pitch:
1. **Hands-on delivery** inside Petsmart's actual composable commerce stack — Next.js/Vercel, Algolia, Contentful, Ordergroove, and an in-progress commercetools migration.
2. **The pet-party-planner** — a prior collaboration with Petsmart *and Tesco* that shipped a pet-parent-facing product, not just backend work.

---

## 7. Market Timing ("Why Now")

- **Walmart** dropped ChatGPT's Instant Checkout (March 2026) after ~3x worse conversion than its own funnel, pivoting instead to its own agent "Sparky" embedded in ChatGPT/Gemini — on Walmart's own rails. Target, Sephora, and DoorDash converged on the same pattern.
- Thesis: the durable model is **"discover in AI, transact on retailer rails"** via a first-party governed agent — not checkout-inside-someone-else's-chat.
- Supporting stats: 54% better conversion on AI-referred retail traffic (Adobe, May 2026); 59% faster YoY growth for retailers running a branded AI agent (Salesforce); $262B (20%) of global holiday 2025 orders were AI-influenced (Salesforce).
- **Balanced/self-critical framing:** cites eMarketer (2026 AI-platform retail e-commerce ≈ $20.9B, ~1.5% of total — still early) and Forrester (May 2026: "most 'agentic' experiences are still conversational... true autonomy is rare"; only ~half of retail content is machine-readable enough for an agent). Explicitly presented as "being honest about where this stands."
- Argument for moving now anyway: 14x traffic growth since Oct 2024, 54% better conversion, and the harness's own risk controls (policy/approval/rollback) let Petsmart move without over-betting.

---

## 8. Competitive Threat: Chewy

- Quotes Chewy CEO Sumit Singh (investor presentation, May 5, 2026): **"AI Won't Disrupt Chewy. It Will Route Demand to It."** — Chewy's thesis rests on ~25% online pet share, 80%+ Autoship penetration, price protection, and 2-day delivery from 15 fulfillment centers.
- **5WPR Pet Industry AI Visibility Index, Q1 2026** (60+ queries across ChatGPT, Claude, Perplexity, Google AI Overviews): Chewy leads with 14% citation share; **Petsmart ranks 8th**; Petco is similarly absent.
- **April 8, 2026:** Chewy acquired **Modern Animal** (29 veterinary clinics, 24/7 virtual care, ~100K member families) — explicitly to build a health-data moat for agentic recommendations, framed as the same logic underlying the Pet Family concept.

---

## 9. "Already Real" Proof Point

- Petsmart already runs a **production agentic workflow in marketing**, on Google Cloud: Hightouch's AI Decisioning agents on Databricks-over-GCP personalize offers across a ~75M-member Treats base.
- **October 2025 case study results:** +22% lift in salon bookings, +13% lift in Autoship transactions.
- Core pitch framing: this proposal **extends an existing, trusted pattern** from marketing into commerce (adding agent runtime decision-making + outer-loop governance), rather than introducing a new vendor stack. Explicitly "Vertex- and Gemini-native," not bolted on.

---

## 10. Architecture — "One Harness, Two Front Doors, Two Loops"

- **Consumer Experience:** App · Web · Chat/Voice Advisor · Treats
- **Internal Experience:** Associate Assist · Merchandising · Active Omni
- Both share **one governed execution layer** over Petsmart's existing commerce platform.

**Inner loop (execution):**
- Context graph & assembly
- Router & planner
- Tool gateway (MCP)
- Sandbox / CodeAct runtime
- Durable workflow execution
- Evidence & citations

**Outer loop (governance & extensibility, Petsmart-owned):**
- Agent & skill registry
- Identity & fine-grained authz
- Policy engine
- Human approval
- Evaluation & guardrails
- Observability, replay & rollback

**Systems of Record / enterprise tools integrated:** commercetools, Algolia, Contentful, Ordergroove, Manhattan Active Omni, Databricks/Hightouch, Treats.

Key call-outs:
- *Tool gateway (MCP)* — lets the inner loop actually add-to-cart or hold a slot, not just suggest it.
- *Policy engine* — e.g., won't rebook a $400 boarding stay without sign-off.
- *Identity & authz* — only ever acts within the specific pet parent's own account/payment methods.
- *Agent & skill registry* — where Petsmart adds tools/skills without waiting on a vendor release.

---

## 11. GCP Implementation Detail

- **Model layer (Vertex AI Model Garden):** Gemini Flash (routing), Gemini Pro (planning), Claude Sonnet/Opus (hard agentic tasks) — one serving layer, models swappable without re-architecting.
- **Inference-time flow (6 numbered steps):**
  1. Request enters via app/web/chat — one authenticated front door.
  2. Apigee authenticates and routes into the Agent Engine.
  3. Planner pulls pet-family context from BigQuery + Vertex Vector Search.
  4. Consults Model Garden — Flash routes, Pro/Claude plans.
  5. Planner acts through the MCP Tool Gateway, observes, re-plans (the inner loop).
  6. Tools act on systems of record; over-threshold charges wait for approval; confirmed result returns to user.

### Full Service Map
| Capability | GCP / Service |
|---|---|
| Context graph & assembly | BigQuery, Vertex AI Vector Search, Bigtable |
| Router & planner | Vertex AI Agent Engine (ADK), Gemini Flash + Pro |
| Tool gateway (MCP) | Cloud Run, Apigee |
| Sandbox / CodeAct runtime | Cloud Run (gVisor) |
| Durable workflow execution | Cloud Workflows, Pub/Sub, Cloud Tasks |
| Evidence & citations | Vertex AI Grounding, BigQuery |
| Agent & skill registry | Firestore, Artifact Registry |
| Identity & fine-grained authz | Cloud IAM, Identity Platform |
| Policy engine | Model Armor, Cloud Run policy service |
| Human approval | Cloud Tasks (workflow pause → app push) |
| Evaluation & guardrails | Vertex AI Gen AI Evaluation, Model Armor |
| Observability, replay & rollback | Cloud Logging, Cloud Trace, BigQuery event log |

Notes: BigQuery doubles as both the Treats warehouse and the harness's own event log ("one store for truth and for replay"); Databricks + Hightouch (the existing live marketing agent) is *extended*, not replaced.

---

## 12. Scale & Multi-Tenancy

Positioned as falling out of existing GCP primitives rather than custom middleware.

- **External tenants:** millions of pet parents (app/web/chat) — each session sees only its own household, orders, payment methods.
- **Internal tenants:** associates, merchandisers, ops — same runtime, broader tool scopes, tighter policy, bound to role not customer account.

**Multi-tenancy:**
- Per-identity execution via Cloud IAM + fine-grained authz — no broad standing credentials, only scoped per-request tokens.
- Data isolation via BigQuery row-level security + per-tenant partitioning.
- Namespaced skill/tool registry in Firestore, scoped per tenant/org.

**Concurrency:**
- Stateless, autoscaled per-session runtime (Cloud Run / Agent Engine).
- Suspend & resume: durable workflows park sessions awaiting approval/slow tools, resuming on Pub/Sub events without holding compute.
- Safe parallelism via idempotency keys + optimistic concurrency to prevent double-charges/bookings; event log as source of truth.

**Scale targets (illustrative):**
- 10k+ concurrent agent sessions per region
- <1s p95 routing latency (Gemini Flash)
- $0 idle cost (Cloud Run scales to zero)
- One runtime serving both tenant classes, isolated per identity

---

## 13. The Skill System (Programmable Outer Loop)

Skills are **durable, user-taught rules** registered into the Agent & Skill Registry, applied automatically going forward without being re-asked.

Example skills shown:
- *Pet parent:* "Bella gets grain-free, always — never suggest a substitute with grain."
- *Pet parent:* "Every boarding stay: same PetsHotel suite, and text me a photo on day two."
- *Merchandiser:* "Never include Autoship SKUs in flash promotions."
- *Ops associate:* "For this exception type, always route to the regional fulfillment center first."

Governance constraint: a user-defined skill can only **tighten** a rule (e.g., "always ask before any vet purchase"), never loosen the baseline policy — all skills run inside the same Policy Engine/Guardrails.

Strategic framing: skills create a **compounding moat** — value invested by a pet parent (months of taught preferences) doesn't transfer if they switch to Chewy; they'd start from zero. Same logic applies internally as captured institutional knowledge vs. tribal knowledge that "walks out the door."

---

## 14. End-User Experience (UI mockups described)

**Web app** (`app.petsmart.com/family`) — tabs: **Chat · Skills · Workflows · Pets · Settings**
- Chat: conversational interface, shows pets (Bella, Max, Cleo), plan breakdown, single batched approval ("$86 Autoship top-off"), confirmation, and skill auto-save.
- Skills panel: view/toggle active skills (e.g., "Bella = grain-free," "Ask before charges over $50").
- Workflows panel: named multi-step routines — *Trip Prep* (1 approval), *Monthly Restock* (automated), *Grooming Day* (automated: book salon → calendar → remind).

**Mobile app** — same core interaction pattern (chat-first, one approval, skill saved), plus bottom nav for Chat/Skills/Workflows, reinforcing "taught once, applied everywhere."

---

## 15. The Moat

Two categories of durable advantage claimed:

1. **Existing/static assets Chewy can't replicate:**
   - 70M+ Treats loyalty members, 93–94% of sales attached to a loyalty account.
   - 200+ PetsHotel locations + grooming in effectively every store + training classes + PetSmart Veterinary Services franchise.
   - Services now >40% of national pet spending, growing faster than product sales (Morgan Stanley, June 2026).
2. **Compounding advantage from the outer loop:** the skill system turns a static head start into a widening gap, reinforced every month of use.

---

## 16. Recommended Path & Next Steps

Two proposed entry points, sharing the same underlying harness/MCP layer — a sequencing decision, not a fork:

- **Recommended: "The Pet Family Agent"** — customer-facing, highest conversion leverage, activates the Treats/services moat and skills moat from day one.
- **Lower-risk alternative: "Internal Ops First"** — an Active Omni order-exception harness, extending the existing marketing agent into service scheduling; builds organizational muscle on the same inner loop.

**Proposed next step:** a scoping session with Petsmart's architecture team to align on: which wedge to start with, inner-loop goals, the outer-loop policy model, and the initial MCP tool inventory. Explicitly **no pricing or SOW** at this stage — framed as "a technology conversation."

---

## Quick-Reference: All Named Components/Tools

- **MCP tool servers referenced:** Autoship & Subscriptions, Services Booking, Vet Partner Connector (read-only), Loyalty & Pet Profile
- **Models:** Gemini 2.5 Flash, Gemini 2.5 Pro, Claude Sonnet/Opus (via Vertex AI)
- **Petsmart existing stack referenced:** Next.js/Vercel, Algolia, Contentful, Ordergroove, commercetools (migration in progress), Manhattan Active Omni, Databricks + Hightouch, Treats loyalty platform
