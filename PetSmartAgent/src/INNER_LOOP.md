# The Inner Loop — What Was Built

Implements the five-stage loop described in `Pet Family Docs/inner-loop/`:
**Goal → Context → Plan → Act → Observe → (repeat if needed)**, plus
pause/resume for approvals, mid-conversation continuation, and a fallback
sandbox for one-off tasks with no matching tool.

This sits alongside `MemorySetup/` (the DB), `APIs/` (the FastAPI service
over it), and `MCP/` (the tool gateway) — it's the piece that actually
decides what to do and calls those tools, per the architecture the earlier
turns in this project built.

**Headline result from real testing, not a guess:** the orchestration
mechanics — MCP calls, state persistence, the approval pause/resume flow,
identity scoping, sandbox fallback gating — all verified working correctly
end-to-end. The weak point turned out to be `qwen3`'s planning quality, not
the loop around it: it inconsistently produced empty plans or an
unrelated-pet task even for simple, unambiguous requests, across several
rounds of real prompt tuning. See "The real finding" near the bottom for
what was actually observed, and swap the `planning` tier to Claude/GPT via
`config/models.yaml` (both adapters already exist) before trusting this
loop's output on anything real.

---

## Two decisions made with you before writing any code

**Model backend.** The docs describe a GCP-specific "Gemini Flash / Gemini
Pro / Claude" tiering. We're not on GCP, and you'd already started asking
about pulling Qwen models locally, so: `config/models.yaml` defines named
*tiers* (fast/cheap, regular, hard-reasoning — matching the shape of the
docs' idea, not tied to any one vendor) and a `tasks` map assigning each
inner-loop task to a tier. Every tier currently points at local Qwen via
Ollama (`qwen3:8b` for fast routing, `qwen3:14b` for planning/observation —
14b because Qwen has no 15B size; it's the closest one up). Swapping a tier
to OpenAI or Anthropic is a one-line edit to `models.yaml` — the adapters
for both already exist in `models/`, just unused until a tier names them.

**Sandbox fallback.** A small local ReAct-style loop (`src/sandbox/executor.py`)
instead of the OpenAI Agents SDK's `SandboxAgent` (dropped — it added an
OpenAI-owned sandbox product/billing surface on top of a model call that was
already OpenAI). The model call still uses OpenAI (config/models.yaml's
`sandbox_fallback` task, via the same ModelClient/ModelRouter every other
stage uses — just `OPENAI_API_KEY`, no separate sandbox key), but execution
is local: a Docker container for shell commands, and a direct connection
using a dedicated read-only Postgres role for a `query_db` action (data
analysis). The container never sees database credentials — `query_db` is
handled host-side by `executor.py` itself, using the read-only role created
by `MemorySetup/alembic/versions/ac3dbabb0e93_sandbox_readonly_role.py` as
the real enforcement boundary. Needs `OPENAI_API_KEY`, a running local
Docker daemon, and (for `query_db`) `SANDBOX_DB_RO_USER`/
`SANDBOX_DB_RO_PASSWORD` — missing any of these makes the sandbox report
itself unavailable and the one task that needed it is marked `failed` with a
clear reason, rather than the whole run crashing. **Not yet exercised
end-to-end** — verify once Docker and the read-only DB role are both
actually available.

---

## Folder structure

```
src/
├── cli.py                 # manual entrypoint — run/continue/resume/approve/reject/show
├── prompt_loader.py        # loads prompts/*.md, fills {{placeholders}}
├── requirements.txt
├── .env.example
│
├── config/                 # ← tune behavior here, no code changes needed
│   ├── models.yaml          # model tier → provider/model mapping, task → tier assignment
│   └── settings.py            # typed reader, + env var accessors
│
├── prompts/                 # ← every prompt, plain markdown, nothing else lives here
│   ├── system_boundary.md    # shared "here's what you can never decide alone" framing
│   ├── planning.md             # Plan: goal + context → task list
│   ├── observe.md               # Observe: did it work, is anything left
│   └── summarize.md              # final response to the person, grounded in evidence
│
├── models/                  # LLM provider adapters — all implement ModelClient.complete()
│   ├── base.py                # the interface every adapter honors
│   ├── ollama_client.py        # local Qwen — the only one actually used right now
│   ├── openai_client.py         # wired up, unused until a tier says provider: openai
│   ├── anthropic_client.py       # wired up, unused until a tier says provider: anthropic
│   └── router.py                  # config → adapter dispatch ("the mini call center")
│
├── mcp_client/               # the inner loop's Tool Gateway client
│   └── client.py               # spawns ../MCP/main.py over stdio, list_tools()/call_tool()
│
├── state/                    # ← the State classes, and the ONLY thing that persists them
│   ├── models.py               # RunState / TaskState / ApprovalState
│   └── store.py                  # HTTP client to APIs' /agent/* endpoints
│
├── policy/                   # "The boundary" — what the inner loop can't decide alone
│   └── identity.py               # IdentityScope — defense-in-depth against this run's own mistakes; the real policy engine now lives outside src/, see ../GATEWAY.md
│
├── sandbox/                  # fallback for one-off tasks with no matching tool
│   └── executor.py              # wraps openai-agents' real SandboxAgent + Docker
│
├── triggers/                  # what can start a run — chat message, or a timer/event
│   ├── base.py                  # Trigger dataclass
│   ├── chat.py                    # from_chat_message(...)
│   └── scheduled.py                # from_scheduled_routine(...) — illustrative only
│
└── loop/                      # the five stages themselves
    ├── goal.py                   # Goal stage
    ├── context.py                  # Context stage
    ├── plan.py                      # Plan stage (routing + planning call)
    ├── act.py                        # Act stage (tool call / sandbox + boundary checks)
    ├── observe.py                     # Observe stage
    ├── summarize.py                    # final grounded response (not a formal "stage",
    │                                     but shares the same evidence rule)
    ├── llm_json.py                      # shared JSON parsing/validation for model output
    └── orchestrator.py                   # InnerLoop — ties all five stages together
```

## Trying it out

```bash
# Prerequisites, in order — each is a prior turn's work in this project:
cd MemorySetup && make up          # Postgres
cd ../APIs && .venv/bin/python run.py &   # FastAPI service on :4000
ollama pull qwen3:8b && ollama pull qwen3:14b   # if not already pulled

cd ../src
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env

# The worked example from the docs:
.venv/bin/python cli.py run "Get us ready for the trip next week — Bella and Max." --loyalty-id demo-hh-9182

# A simpler single-tool request:
.venv/bin/python cli.py run "Pause Bella's food subscription for now" --loyalty-id demo-hh-9182

# Check on a run, add a follow-up message, or drive the approval flow by hand:
.venv/bin/python cli.py show <run_id>
.venv/bin/python cli.py continue <run_id> "and can she get a bath before we go?"
.venv/bin/python cli.py approve <approval_id> --by dad
.venv/bin/python cli.py resume <run_id>
```

Expect each `run`/`continue`/`resume` call to take anywhere from ~30s to
several minutes — every Plan/Observe pass is a real local LLM call, and the
`deep_reasoning`/`planning` tiers (now `think: true`, see "The real
finding" below) are slow on CPU. This is a real cost of the current model
choice, not a bug in the loop.

**Extending for the outer loop:** this has now happened once, for real — the
real policy engine and gateway (identity check + risk-class-based approval
gating) live in `../APIs/app/gateway.py` and `../APIs/app/auth.py`, not in
`src/` at all, documented in `../GATEWAY.md`. `src/policy/` only holds
`identity.py` now; the placeholder `gate.py`/`config/policy.yaml` this
section used to describe were deleted once the real thing existed.
`sandbox/`'s availability gate is the one remaining placeholder extension
point for outer-loop work.

---

## Why a State *class*, and why it always writes through to the DB

`state/models.py`'s `RunState` mirrors `agent.runs`/`agent.tasks`/
`agent.approvals` (new tables in `MemorySetup/sql/010_agent_schema.sql`)
field-for-field — it's a typed view of those rows, not a separate model
that happens to look similar. Every method that changes it
(`add_task`, `update_task`, `request_approval`, `set_context`,
`set_status`, `set_final_response`) calls through `state/store.py` to the
new `/agent/*` endpoints in `APIs/app/routers/agent_runs.py` *before*
returning — there's no code path that updates the in-memory object without
also persisting it. That's what makes the pause/resume behavior in the
Iteration doc possible: pausing is just "the process stops calling methods
on this object"; resuming is `RunState.load(store, run_id)`, which
reconstructs the exact same state from Postgres.

### New DB schema: `agent` (in `MemorySetup/`)

| Table | Holds |
|---|---|
| `agent.runs` | One row per request/trigger: goal, trigger type/source, status, a JSON snapshot of what Context gathered, the final response |
| `agent.tasks` | One row per planned task: description, which tool it maps to, its input, its status, and — critically — its `result`, which **is** the evidence (see below) |
| `agent.approvals` | One row per action that crossed the policy threshold: reason, status, who resolved it |

**No FK from a task back to `public.event_log`.** `event_log` (built
earlier) is the MCP layer's own per-tool-call audit trail; `agent.tasks` is
the orchestrator's per-task bookkeeping. A task's `result` column already
holds the tool's actual JSON response — that response *is* the evidence
required by the Fallback/Evidence/Boundary doc ("tied back to something
real — a tool's actual response, not just a generated sentence"). Linking
the two tables by id would be redundant, not more correct.

### Why state persistence calls the FastAPI service directly, not MCP

MCP is the *agent-facing* tool surface — what the LLM decides to invoke
during Context and Act. The orchestrator's own bookkeeping (which run is
active, what's pending) isn't something an LLM decides to call; it's
infrastructure the harness manages around the LLM. So `state/store.py`
talks to `APIs/app/routers/agent_runs.py` over HTTP directly, while
Context/Act go through `mcp_client/` — same split the docs draw between
"the planner pulls context" and "it calls tools through the Tool Gateway."

---

## Mapping the docs onto the code

| Doc concept | Where it lives |
|---|---|
| Goal | `loop/goal.py` — thin by design; household identity is assumed already resolved (see below) |
| Context | `loop/context.py` — calls real MCP read tools per pet, snapshot stored on `RunState.context` |
| Plan | `loop/plan.py` — routing call (`fast_routing` tier) picks `planning` vs `plan_tasks_hard`, then the actual planning call |
| Act | `loop/act.py` — calls the MCP tool, or the sandbox if `tool_name` is null |
| Observe | `loop/observer.py` (code) turns real task results into evidence; `loop/validator.py` (one LLM call) rules on whether the ask is satisfied, and cannot claim completion it has no citable evidence for |
| "Not all one model" / mini call center | `config/models.yaml` `tiers` + `tasks`, dispatched by `models/router.py` |
| Iteration ("keeps looping until nothing left") | `loop/orchestrator.py`'s `_loop_body` — Plan/Act/Observe repeat until Plan proposes nothing and Observe is satisfied, capped by `MAX_PLAN_ITERATIONS` (a safety valve not in the docs — see below) |
| New task mid-conversation | `InnerLoop.continue_run(run_id, new_message)` — re-enters Plan with existing context, doesn't redo Context |
| Scheduled/automated routines | `triggers/scheduled.py` — same `Trigger` → same `InnerLoop.run()`, just a different factory. `ROUTINES` has two illustrative entries (`monthly_restock`, `grooming_day`); **no real scheduler is wired up** — that's a deliberate simplification, see below |
| Pausing without wasting resources | `InnerLoop.resume(run_id)` — the process simply returns when a task hits `awaiting_approval`; nothing polls. Something outside this process (the approval UI, not built yet) is expected to call `resume()` after resolving the approval |
| Sandbox fallback | `sandbox/executor.py` |
| Evidence | Every claim Observe/summarize can make is grounded in a task's `result`, which is a real tool response — see "No FK" note above |
| The boundary | See below |

### "The boundary" — implemented, not just documented

| Rule | Enforcement |
|---|---|
| Can't approve a threshold-crossing action itself | **Now real, and it lives outside `src/`.** `../APIs/app/gateway.py`'s `gate_financial_action` is called *before* the mutation runs (`book_grooming_appointment`, `hold_boarding_slot`, `redeem_treats_points`), checks the amount against `gateway.household_policy`'s threshold in Postgres, and raises `PendingApproval` — surfaced to the API caller as `202 pending_approval` — if crossed. `act.py` detects that shape (`_is_pending_approval`) and calls `RunState.request_approval` instead of marking the task done. `src/`'s old `policy/gate.py`/`config/policy.yaml` placeholder was deleted once this was built. Full design and verified test runs in `../GATEWAY.md` |
| Can't skip an identity check | Two layers now. The real one: every route in `../APIs` requires a bearer token and checks the token's household/pet owns any `household_id`/`pet_id` in the request (`../APIs/app/auth.py`) — see `../GATEWAY.md`. `policy/identity.py`'s `IdentityScope` is still here too, built from Context's actual pet list and checked before every tool call in `act.py`, but it's defense-in-depth against *this run's own mistakes* (e.g. a hallucinated pet_id — see "what broke" below), not the enforcement boundary |
| Can't create a new tool/field | Structurally true — the loop only ever calls tool names MCP's `list_tools()` returned; there's no code path to invent one |
| Can't bypass a taught rule | **Deferred.** `household_skills`/`pet_skills` tables don't exist yet (explicitly deferred in an earlier turn). `system_boundary.md` tells the model to treat anything in Context as a hard constraint, but there's no dedicated skills store to enforce this against yet — the worked example's "and a new preference saved for later" would land in `public.pet_attributes` (the generic bucket) via `set_pet_attribute` today, per the Tool & Memory Design Framework's own guidance for an as-yet-unpromoted category. This wasn't wired into Observe automatically in this pass — see "Not built" below |

---

## Deliberate simplifications (judgment calls, not asked about)

- **`MAX_PLAN_ITERATIONS = 8`** in `orchestrator.py` — a safety valve so a
  model that keeps finding "one more thing" can't turn one request into an
  unbounded number of LLM calls. Not in the docs; added because it's cheap
  insurance.
- **Context pulls a fixed, representative set of read tools per pet**
  (`loop/context.py`'s `PET_CONTEXT_TOOLS`) — allergies, boarding/grooming
  prefs, subscriptions, attributes — not all 20+ read tools for every
  request. Plan can still have Act call anything else directly.
- **No real scheduler.** `triggers/scheduled.py` proves the mechanism (a
  goal can come from a named routine, not a chat message) but doesn't wire
  up cron/APScheduler/anything — pick one later and have it construct a
  `Trigger` and call `InnerLoop.run()`.
- **Goal doesn't resolve an unknown household from free text.** Per the
  Six-Step Request Flow doc, identity is established by
  authentication/routing *before* the Agent Engine sees a request — so
  `loop/goal.py` raises clearly if a `Trigger` arrives without a
  `household_id`, rather than guessing one from the message. The CLI's
  `--loyalty-id` flag calls `resolve_household` itself before building the
  Trigger, standing in for whatever real auth layer will do this later.

## Not built in this pass

- Skills tables and automatic "teach a new preference" from Observe (see
  boundary table above).
- A real approval UI/channel — `cli.py approve`/`reject` are the stand-in
  for a human tapping "Approve" on their phone.
- Any outer-loop component beyond what `../GATEWAY.md` covers (auth/policy
  engine) and the sandbox's still-unbuilt availability gate.

---

## What broke on the first real runs, and how it was actually fixed

This ran against the real worked example ("Get us ready for the trip next
week — Bella and Max") through the real CLI, real MCP tools, real DB, real
local Qwen models — not just imported and assumed correct. Four real bugs
turned up, none of them hypothetical:

1. **A hallucinated pet_id silently overrode a correct one.** The model
   sometimes put a wrong-but-present value like `"Bella123"` inside
   `tool_input.pet_id` even when the task's own (already identity-checked)
   `pet_id` field was correct. The original `_normalize_tool_input` in
   `loop/act.py` only *filled in* missing ids, so a present-but-wrong value
   passed straight through to the API and failed there. Fixed by making the
   task/run's own values authoritative — they now always overwrite
   `tool_input`'s copy when the tool's schema expects them, not just fill a
   gap.
2. **A malformed task crashed the whole run.** The model wrote `"tool"`
   instead of `"tool_name"` and dropped `"description"` entirely; the
   orchestrator's `p["description"]` lookup raised a bare `KeyError`. Fixed
   two ways: `loop/llm_json.py`'s `validate_tasks` now salvages what it can
   (accepts `"tool"` as an alias, synthesizes a description from the tool
   name if one's missing) instead of an all-or-nothing accept, and
   `planning.md` now says explicitly "the key is tool_name, not tool."
3. **The model fabricated a detailed, false summary from zero evidence.**
   When Plan/Observe produced no tasks at all (a downstream effect of bug
   #2 before it was fixed), `summarize` still asked the model to write the
   final response — and despite `system_boundary.md` and `summarize.md`
   both explicitly saying "ground every claim, never invent an outcome,"
   qwen3:14b wrote a specific, confident, entirely invented summary
   (a fake "$86 Autoship top-off" figure and fake confirmations with "the
   vet, the sitter, and the camp"). **A prompt instruction is not a
   guarantee.** Fixed at the code level, not the prompt level:
   `loop/summarize.py` now returns a fixed honest message directly, without
   calling the model at all, whenever `run.tasks` is empty. This closes the
   worst case (zero evidence) with a real guarantee; it does *not* prove
   the model never overstates when at least one real result exists — that
   remains an open gap, noted rather than papered over.
4. **The `deep_reasoning` tier (`think: true`) is dramatically slower than
   `think: false`** on local CPU inference, and the original 120s HTTP
   timeout in `models/ollama_client.py` wasn't enough — a real call timed
   out. Bumped to 600s.

## The real finding: qwen3's planning quality, not the orchestration, is the weak point

After the four fixes above, every mechanical piece of the loop was verified
working correctly end-to-end: MCP tool calls succeed, state persists and
reloads correctly, the approval pause/resume mechanics work exactly as
designed (verified directly — creating a task, attaching a >$50 result,
calling `request_approval`, and confirming both the task and the run flip to
`awaiting_approval`), `IdentityScope` correctly rejects a mismatched
household or an unknown pet_id, and `SandboxExecutor` correctly reports
itself unavailable without a key rather than crashing anything.

What did **not** hold up under real testing was `qwen3`'s planning quality:

- With `think: false` (the original config), `plan_tasks` returned
  `{"tasks": []}` for "Pause Bella's food subscription for now" — a request
  with exactly one obvious tool (`pause_autoship_subscription`) and every
  needed id already sitting in context. Not a parsing failure — the raw
  model output was clean, valid, empty JSON. It just didn't find the task.
- Switching the `planning` tier to `think: true` didn't fix this — it
  changed the failure mode instead. For that same request, it proposed
  fetching **grooming services for Max**, a different pet, in a domain
  (grooming) with nothing to do with the actual goal (Bella's food
  subscription). The final response then wrote something like "I've
  confirmed that action is ready to be finalized" about the *actual* goal
  even though nothing about it was ever attempted — not a fabricated dollar
  figure this time, but still a misleading claim riding on an unrelated
  tool call.
- On the full trip-prep worked example, Plan sometimes proposed only one of
  the three obvious tasks, sometimes zero, never all three in one pass —
  inconsistent across otherwise-identical runs.

None of this is a prompt-wording problem I kept finding new phrasing for —
`planning.md` was tightened twice (exact key names, exact id copying, "an
imperfect task beats an empty list") between these tests, with no
improvement in the underlying behavior. This reads as a real capability
ceiling for `qwen3:8b`/`14b` at this task — extracting a grounded, correct
action from a long, dense prompt (43 tools, a multi-pet context blob) —
rather than something more instruction-tuning of the same prompt would
reliably fix.

**This is exactly the situation the swappable tier config was built for.**
Nothing else in the system needs to change to test whether a stronger model
does better: point the `planning` tier (and `plan_tasks_hard`,
`validate_completion`) at `provider: anthropic` or `provider: openai` in
`config/models.yaml` and supply the matching API key — both adapters
already exist and implement the same interface. That's the recommended
next step before trusting this loop's planning output for anything real.
