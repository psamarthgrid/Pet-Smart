# The Gateway & Policy Engine — What Was Built

Implements `Pet Family Docs/outer-loop/gateway/`: real login (email +
password), the Tool Gateway's two-step check (identity always, policy
conditionally), risk classes per tool, and the approval pause/resume
mechanism that actually holds a chargeable action until a human says yes.

This sits on top of everything built in earlier turns — `MemorySetup/` (DB),
`APIs/` (FastAPI service), `MCP/` (tool gateway client), `src/` (inner
loop) — and closes the real gap all of that had until now: **none of it
required identity or asked permission for anything.** Every tool call could
be made against any household, and nothing ever paused for a threshold.

## Trying it out

```bash
# Prerequisites: MemorySetup running, APIs running (both from earlier turns).
cd APIs && .venv/bin/python run.py &

cd ../src
python cli.py signup you@example.com yourpassword          # or use the seeded demo account:
                                                              # demo@example.com / DemoPass123!
python cli.py run "pause Bella's food subscription" --email demo@example.com --password 'DemoPass123!'

# Trigger the approval gate directly (redeem_treats_points, hold_boarding_slot,
# and book_grooming_appointment are the three write_financial tools):
curl -s -X POST http://localhost:4000/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"demo@example.com","password":"DemoPass123!"}'
# → grab access_token, then:
curl -s -X POST http://localhost:4000/loyalty/<household_id>/redeem \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"points":600,"reward_description":"test"}'
# → 202 pending_approval; balance unchanged until:
curl -s -X POST http://localhost:4000/gateway/pending-actions/<id>/resolve \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' -d '{"status":"approved"}'

# Or drive the same thing through the inner loop's own approve/resume:
python cli.py approve <run_id> <approval_id> --email demo@example.com --password 'DemoPass123!'
python cli.py resume <run_id> --email demo@example.com --password 'DemoPass123!'
```

Model config is back on local Qwen (`config/models.yaml`) — a briefly-tried
OpenAI swap hit a real account issue (no billing credits, not a bug here);
see "Verified end-to-end" below for what actually ran.

---

## Login: how it fits the "use this user's details for identity verification" instruction

`auth.users` (new schema, `MemorySetup/sql/011_auth_schema.sql`) is the one
new identity primitive: email + bcrypt password hash + which household this
person belongs to. `POST /auth/signup` / `POST /auth/login`
(`APIs/app/routers/auth.py`) are the only two ways to get a token; every
other protected route (all of them, see below) requires one.

The token (a JWT, `APIs/app/auth.py`) carries `user_id` + `household_id` +
`email` + `role`. That `household_id` is what "use this user's details for
all other identity verification" means concretely: every single route that
takes a `household_id` or `pet_id` — as a path segment, a query param, or a
body field — now checks it against the token's `household_id`, not against
whatever the caller claims. There's no other identity check anywhere in the
system; this is the one.

---

## The Tool Gateway's two checks — where they actually live

Pet Family Docs/outer-loop/gateway/01 draws the flow as:

```
Inner loop wants to call a tool
        │
        ▼
1. Identity & Authorization check   ← ALWAYS runs, no exceptions
        │
        ▼
2. Policy / Approval check          ← only runs if the tool needs it
        │
        ▼
Allowed → executes for real
Blocked → paused, waits for a human's approval
```

**Both checks live in `APIs/`, not in `MCP/` or `src/`.** MCP is the
agent-facing tool surface; APIs is the one place every write — from MCP, or
any other caller that might exist later — actually happens. Putting the
checks anywhere else would mean they're only as strong as whichever caller
remembers to run them. Concretely:

- **Identity** (`APIs/app/auth.py`): `require_household` / `require_pet`
  FastAPI dependencies, added to every existing route this turn. `require_pet`
  does one DB lookup (pet → its household) and compares to the token — same
  cost as any other check, no risk_class exempts it, per doc 03.
- **Policy** (`APIs/app/gateway.py`): `gate_financial_action`, called
  *before* the mutation in the three `write_financial` routes
  (`book_grooming_appointment`, `hold_boarding_slot`, `redeem_treats_points`
  — see "Risk classes" below). If the amount crosses
  `gateway.household_policy`'s threshold, it raises `PendingApproval`
  instead of letting the mutation happen, and the route's own logic never
  runs.

---

## Risk classes — where they're declared, where they're enforced

Doc 02 says a tool's risk class "sits right in the tool's own definition."
It does, at the MCP layer — every one of the 43 tools in `MCP/app/tools/`
now carries `meta={"risk_class": "..."}` on its `@mcp.tool(...)`
registration, visible via `list_tools()`. **But that's documentation, not
enforcement** — the actual source of truth the gateway checks against is
`gateway.tool_risk_classes` in Postgres (`MemorySetup/sql/012_gateway_schema.sql`,
seeded in `906_seed_gateway.sql`). The two are meant to always agree; only
one of them can actually stop a call.

| Risk class | Count | Policy check? |
|---|---|---|
| `read_only` | 25 | Never |
| `write_low_risk` | 10 | Validated, never threshold-checked |
| `write_operational` | 5 | No — see "where this diverges from the docs" below |
| `write_financial` | 3 | Always, against the household's threshold |

**A tool with no row in `gateway.tool_risk_classes` is treated as
`write_financial`** (`gateway.get_risk_class`) — fail closed, not open. This
function is defined but not yet wired into a generic dispatcher (see "Not
built" below) since only three routes currently need it.

### Where this diverges from the deck's own example

The docs' running example is `expedite_autoship_order` crossing an $86
threshold. In the schema actually built (`food_orders`/`public.pet_subscriptions`),
**`expedite_autoship_order` has no monetary amount at all** — it only moves
a ship date up; nothing in this system computes what that Autoship order
would cost. So it's classified `write_operational`, not `write_financial`,
and never gets threshold-checked here. The three tools that genuinely have
a computable amount *before* the mutation happen — `book_grooming_appointment`
(service price), `hold_boarding_slot` (daily_rate × nights), and
`redeem_treats_points` (a points threshold, not a $ one) — are what's
actually gated. This is a real gap between the deck's narrative and this
system's schema, not an oversight; noting it here rather than forcing a
fake amount onto a tool that doesn't have one.

---

## The approval pause — verified to actually hold the mutation

The critical requirement in doc 00 is specific: **"No charge fires, no
booking confirms, until a real yes comes back."** Not "ask afterward" —
the mutation itself must not have happened yet. This is why each gated
route (`APIs/app/routers/salon.py`, `petshotel.py`, `loyalty.py`) computes
the prospective amount and calls `gateway.gate_financial_action` *before*
touching any row, and why the actual mutation logic in each of those three
routes is factored into a standalone `_execute_*` function registered with
`gateway.register_executor` — that's the one function that runs the real
change, called either immediately (under threshold) or later, by
`gateway.resolve_pending_action`, once a human approves.

Verified directly, not assumed:

```
redeem 600 points (threshold 500) → 202 pending_approval, balance unchanged
GET  /gateway/pending-actions      → the held action, with reason
POST .../resolve {approved}        → balance now reflects the deduction
POST .../resolve {approved} again  → 409 "Action already approved" (not a double charge)
```

and, separately, rejection:

```
redeem 600 points again → 202 pending_approval
POST .../resolve {rejected} → balance still unchanged
```

and the "hold everything, gate only what crosses" behavior from the $86
example, reproduced with this system's own numbers:

```
bronze package, 1 night ($45) → executes immediately, no approval needed
gold package, 1 night ($75)   → 202 pending_approval — "$75 charge (hold_boarding_slot) crosses the $50 threshold"
```

---

## How the inner loop (`src/`) changed to work with a real gateway

Before this turn, `src/policy/gate.py` was an explicit placeholder — a
local, reactive check that ran *after* a tool call already succeeded, with
a comment saying "the real policy engine is the outer loop's job." That's
what this turn built, so the placeholder is now deleted (along with
`src/config/policy.yaml`), not left dead:

- **`src/loop/act.py`** no longer runs its own threshold check. It calls the
  tool, and if the *result itself* comes back as
  `{"status": "pending_approval", "pending_action_id": ..., "reason": ...}`
  (the gateway's 202 response, passed straight through — see below), it
  calls `run.request_approval(...)` to mirror that onto this run's own
  `agent.approvals` bookkeeping. `policy/identity.py`'s `IdentityScope`
  stays, but now as defense-in-depth against this run's own mistakes, not
  the real boundary.
- **Every tool call now needs a real bearer token.** `src/auth_client.py`
  (new) calls `POST /auth/login` directly — not through MCP, since login
  isn't an agent-facing tool, it's how a session's identity gets
  established before any tool call happens. `InnerLoop.run`/`continue_run`/
  `resume` all take an `access_token` and thread it into `MCPClient`
  (`src/mcp_client/client.py`, spawns `../MCP` with `AGENT_ACCESS_TOKEN` in
  its env) and a fresh `StateStore(access_token)` (`src/state/store.py`,
  which — like MCP's own client — didn't attach any auth header at all
  before this turn, since none of the routes it called required one yet).
- **`cli.py`** dropped `--loyalty-id`/`--household-id` for real
  `--email`/`--password` on every command, added `signup`, and its
  `approve`/`reject` commands now resolve *two* things: the real
  `gateway.pending_actions` row (what actually executes or permanently
  skips the action) and this run's own `agent.approvals` row (what tells
  `resume()` it's no longer waiting) — see `_resolve_and_approve` for why
  both are needed.

### Two 202s, one meaning, verified consistent

`_is_pending_approval` in `act.py` just checks for the shape
`{"status": "pending_approval", ...}` — the exact same shape
`APIs/app/errors.py`'s `PendingApproval` handler produces for *any* gated
route. This is what let the MCP layer require zero special-casing: httpx's
`res.is_error` is false for 202, so the pending body flows through
`MCP/app/client.py` → the tool's return value → Act's check, unchanged,
the same way a normal result would.

---

## Bugs found and fixed while verifying this, not just assumed correct

1. **A missing `Depends()` wrapper and a stray `--` (not `#`) comment
   line** in the first draft of `app/auth.py` — both would have been a
   hard `SyntaxError`/silently-broken dependency at import time. Caught by
   actually reading the file back and compiling it before moving on, not
   by the initial write.
2. **`add_memory`'s body-based `household_id` accidentally wired to
   `Depends(require_household)`** — that dependency expects `household_id`
   as a path/query param; using it on a body-only field would have forced
   a spurious `?household_id=` query string just to satisfy the
   dependency's own signature. Fixed to `get_current_user` +  an explicit
   `require_household_match` call instead. Audited every other route for
   the same mistake before moving on (any route where the id is in the body
   uses the explicit match helpers, not the path/query dependencies).
3. **`GET /event-log` and `GET /agent/runs` accepted an arbitrary
   `household_id` query param (or none, returning every household's rows)
   with no check at all** — exactly the "quiet leak" doc 03 warns a
   risk-class exemption isn't supposed to create. Neither of these routes
   had a `risk_class` to exempt them; they simply had no identity check
   written at all yet. Fixed by dropping the caller-supplied parameter
   entirely and always scoping to the token's own household.
4. **The most serious one: saving an executor's result back onto a
   `gateway.pending_actions` row crashed** with
   `Object of type UUID is not JSON serializable` — `APIs/app/db.py`'s
   jsonb encoder was plain `json.dumps` with no handling for the
   UUID/Decimal/datetime objects asyncpg decodes other columns into. Caught
   by actually running the approve flow, not by review: the redemption had
   *already executed* (balance correctly deducted) by the time the save
   failed, leaving the pending_actions row stuck on `status: pending` —
   which, since `resolve_pending_action` only checks `status = 'pending'`
   before dispatching, would have let a retry double-execute the same
   redemption. Fixed with a proper `default=` handler on the encoder, then
   re-verified: approve → resolves cleanly with a stored result → a second
   approve attempt on the same id now gets a clean `409`, not a repeat
   execution.
5. **The evidence went stale across a pause.** Ran the full
   pause → approve → resume pipeline through the real `cli.py` commands
   (not just the API directly) with the actual `src/loop/act.py` and
   `summarize()` in the loop, and the final response came back describing
   an already-approved, already-executed redemption as *still* "pending
   your OK" — because the task's stored `result` was never updated past
   the pre-approval `{"status": "pending_approval", ...}` snapshot; only
   its `status` field flipped to `done`. `summarize()` had no way to know
   better — it was faithfully grounding itself in the only evidence it had,
   which was stale, not wrong-headedly hallucinating. Fixed in
   `cli.py`'s `_resolve_and_approve`: the gateway's resolve response
   already carries the executor's real return value, so that now gets
   written back onto the task via `store.update_task(..., result=...)`
   before the approval is considered fully handled. Re-verified end to end
   with a real Qwen-generated final response afterward: *"We've redeemed
   the 'evidence freshness test' reward... Your points balance is now
   4400..."* — correct, and grounded in the refreshed evidence, not the
   stale snapshot.

---

## Verified end-to-end, live, through the real CLI (not just curl)

`cli.py run` (real Qwen model, real login, real MCP, real gateway) →
completes cleanly either way qwen3 happens to plan (see `src/INNER_LOOP.md`
for the known planning-reliability gap, unchanged by this turn) → manually
drove a `redeem_treats_points` task through `act()` → gateway held it at
202 → `cli.py approve` resolved both the real pending action *and* this
run's bookkeeping → `cli.py resume` picked the paused run back up, marked
the task `done` with fresh evidence, and produced a final response that
accurately describes the real outcome (balance, redemption status) with
nothing invented. Separately confirmed a second household's token cannot
read the first household's pets through the full stack (CLI → MCP →
API), not just directly against the API.

---

## Update — Policy + Skills pass

Everything in the "Not built in this pass" list below as of the previous
revision of this doc has since been addressed differently than the docs
originally framed it — see `/Users/psamarth/.claude/plans/
i-want-to-evaluate-partitioned-platypus.md` for the design and grilling
session, and `MemorySetup/alembic/versions/` for the schema:

- **A real approval UI exists and was verified live** — `web/src/pages/
  ChatPage.jsx`'s Approve/Reject buttons call
  `POST /agent/approvals/{id}/resolve`, which resolves the real
  `gateway.pending_actions` hold and resumes the run. `cli.py approve`/
  `reject` are still there as a lower-level manual alternative, not the
  only path.
- **Tighten-only is now structural, not enforced.** The docs' framing —
  skills that can only add caution — turned out to conflate two different
  things. This pass splits them: **policy** (spending thresholds, allergen
  exclusion, vaccination requirements, behavioral-flag gates, booking
  horizon, tool prohibitions — `gateway.policy_rules`,
  `gateway.household_policy`) is user-owned via a dedicated UI with **no
  agent write path at all** — no MCP tool, no route an agent-actor token
  can call (`APIs/app/auth.py::require_human_actor`, verified live to 403
  an agent token on `PUT /gateway/policy`). **Skills** (`skills.skills`)
  are advisory-only, loaded into the planner's prompt, never checked by
  real code — the agent can teach/refine them, never revoke, and a
  human-taught skill defaults `immutable=true` so an agent's later
  "refinement" can't silently reword what the household actually said.
- **A generic risk-class dispatcher exists** — `gateway.gate_action`, called
  by all three `write_financial` routes; verified at boot via
  `gateway.assert_gate_coverage()`, which fails the API's own startup, by
  tool name, if a `write_operational`/`write_financial` tool has neither a
  registered executor nor an acknowledged reason. `write_operational` also
  has its first real gate now — `forbid_tool` policy rules, checked
  generically inside `gate_action` for every operational/financial call.
- **One domain policy checker (vaccination requirement) is fully wired and
  verified end-to-end** against `petshotel.py`'s real booking route —
  refused with zero side effects when unmet, succeeds once a current
  vaccine record exists. `allergen exclusion`, `species match`, and
  `behavioral-flag gate` follow the identical pattern but are not yet
  called from their respective routes (`food_orders.py`, `salon.py`) — see
  the plan for why (no real order-placement route to gate for species
  match, in particular).
- **Multiple people per household with different roles** — still not
  branched on; unrelated to this pass's `actor` claim (`human`/`agent`),
  which is a different axis (who is acting, not which role).
