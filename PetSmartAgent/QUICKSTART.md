# PetSmart Quick Start Guide

## Start everything

From the repo root:

```bash
cp .env.example .env      # then set JWT_SECRET, AGENT_DISPATCH_KEY,
                          # SANDBOX_DB_RO_PASSWORD and a model API key
docker compose up --build
```

Five services come up: `db`, `migrate` (runs `alembic upgrade head` once and
exits), `api` (:4000), `api-agent` (:4001, internal), `agent` (internal, no
published port) and `web` (:3000). Wait for `docker compose ps` to show
everything healthy — the first `up` on a clean volume takes a couple of
minutes while Postgres loads `MemorySetup/sql/`.

The agent is **one long-running container serving every household**, not one
`docker run` per chat message as it used to be. See `src/service.py`.

## Access the Frontend

Open your browser to: **http://localhost:3000**

You should see the PetSmart login page.

## Login

Use the demo credentials (pre-filled):
- **Email:** `demo@example.com`
- **Password:** `DemoPass123!`

Click "Login" and you'll be taken to the chat interface.

## Try the Chat

The chat has a demo household with two pets: **Bella** (Golden Retriever) and **Max** (Pug).

Try goals like:

1. **"Get Bella and Max ready for our trip next week"**
   - Agent will gather pet info, preferences, and create a plan
   
2. **"Book Bella a grooming appointment for Friday"**
   - Agent will search grooming services and try to book
   - If the cost exceeds the household threshold ($50), an approval will be requested
   - Tap "Approve" or "Reject" to proceed

3. **"Check Max's vaccination records and allergies"**
   - Agent will retrieve pet health information

4. **"Search for a dog food with salmon that Max likes"**
   - Semantic search over the food catalog

## Features to Try

### Plan Sidebar (right side)
- Shows the agent's task plan
- Tasks are checked off in real-time as they complete
- Color-coded by status: 🟢 done, 🔴 failed, 🟡 approval, 🔵 running

### Real-Time Updates
- All updates come live via WebSocket
- Plan sidebar and messages update instantly
- No need to refresh

### Approvals
- Some actions (like expensive bookings) require approval
- Click "Approve" to proceed, "Reject" to cancel
- Agent will resume and adapt based on your decision

### History
- Click the "History" tab to see all past conversations
- Click any past run to resume it in the Chat tab
- All WebSocket updates work the same way

## Logout

Click "Logout" in the top-right corner to clear your session. You'll be taken back to the login page.

## Running the Backend Services

Everything is under one compose file at the repo root:

```bash
docker compose ps                  # what's up
docker compose logs -f agent       # follow the agent
docker compose restart agent       # restart one service
docker compose up -d --build agent # rebuild + restart after a code change
docker compose down                # stop everything (keeps data)
docker compose down -v             # stop and DROP the database volume
```

`migrate` is a one-shot: it runs `alembic upgrade head` and exits `0`. A fresh
volume gets `MemorySetup/sql/001-012` from Postgres's own init hook, which is
only the Alembic baseline — everything after it (skills, `agent.goals`,
`llm_calls`, messages, questions) exists solely as a revision, so `api` waits
on `migrate` completing before it starts.

**Ollama** still runs on the host, not in compose — the agent reaches it over
`host.docker.internal`. Only needed if a tier in `src/config/models.yaml` is
set to the `ollama` provider:
```bash
ollama serve
```

### Running without Docker

The old hand-started flow still works for development, and is the faster loop
when you're editing `src/`:

```bash
cd PetSmartAgent/MemorySetup && make up
cd PetSmartAgent/APIs  && .venv/bin/python run.py        # :4000
cd PetSmartAgent/APIs  && .venv/bin/python run_agent.py  # :4001
cd PetSmartAgent/src   && .venv/bin/python service.py    # :4002
cd PetSmartAgent/web   && npm run dev                    # :3000
```

APIs needs `AGENT_SERVICE_URL=http://localhost:4002` (and a matching
`AGENT_DISPATCH_KEY` on both sides, or neither) to reach the agent.

## Troubleshooting

**"Cannot connect to API"**
- Make sure the APIs service is running on http://localhost:4000
- Check: `curl http://localhost:4000/health` (should return `{"status":"ok"}`)

**"Login failed"**
- Verify the email and password are correct (demo: `demo@example.com` / `DemoPass123!`)
- Check that Postgres is running: `docker ps | grep pet_family`

**"WebSocket connection failed"**
- The APIs need to be running (see above)
- Check browser console for errors (F12 → Network → WS)

**"Agent service unreachable" / 502 on send**
- `docker compose ps` — is `agent` healthy?
- `docker compose logs agent` — it fails fast on a missing model API key
- A 401 in the API logs means `AGENT_DISPATCH_KEY` differs between `api` and
  `agent`; both read it from the root `.env`

**"Agent is slow"**
- Planning is LLM-bound: round trips are 73-92% of a turn
- The old per-message container added ~390ms of boot on top of that, which
  the long-running service removes; the MCP subprocess (~220ms) is still
  spawned per run

**"No plan shows up"**
- Qwen's planning quality is variable (see `src/INNER_LOOP.md` "The real finding")
- Sometimes it returns empty plans; try a simpler goal
- This is a known limitation being addressed

## What's Happening Behind the Scenes

1. **Frontend** (`web/`) — React app, built to static assets and served by nginx
2. **APIs** (`APIs/`) — two listeners off one image: `api` (:4000, with
   `/auth/*`) and `api-agent` (:4001, without it — what MCP's tool calls use)
3. **Agent** (`src/`) — the inner loop, as a long-running HTTP service
   (`src/service.py`); one container serves every household
4. **MCP Server** (`MCP/`) — 46 tools, spawned as a stdio subprocess **per
   run** inside the agent (its auth token is process-global, so it cannot be
   pooled across households)
5. **Postgres** (`MemorySetup/`) — persistent database

When you submit a goal:
1. Frontend sends it to `api` via REST
2. `api` creates the `run` row, then POSTs the turn to `agent`
3. `agent` returns 202 immediately and runs the turn as a background task
4. The loop plans, then calls MCP tools for each task
5. Results update Postgres
6. `api` broadcasts updates via WebSocket
7. Frontend shows updates in real-time

## Documentation

- **Frontend:** [FRONTEND.md](./FRONTEND.md) — UI/UX overview
- **APIs & Gateway:** [GATEWAY.md](./GATEWAY.md) — Auth, financial gating, approvals
- **Inner Loop:** [src/INNER_LOOP.md](./src/INNER_LOOP.md) — Agent architecture
- **Memory Setup:** [MemorySetup/README.md](./MemorySetup/README.md) — Database schemas
- **MCP Tools:** [MCP/README.md](./MCP/README.md) — Available tools & risk classes

## Next Steps

Try different goals and see how the agent handles them. Test the approval flow by booking something expensive. Check the History tab to resume old runs. Then explore the docs to understand the full system architecture.

Enjoy your Pet Family Agent! 🐕🐈
