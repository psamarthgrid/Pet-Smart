# PetSmart Quick Start Guide

All systems are running. Here's how to use the Pet Family Agent frontend.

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

If any service stops, here's how to restart:

**Postgres + MemorySetup:**
```bash
cd PetSmartAgent/MemorySetup
make up    # or: docker compose up -d
```

**APIs:**
```bash
cd PetSmartAgent/APIs
.venv/bin/python run.py
```

**MCP Server** (optional — runs automatically when the inner loop calls it):
```bash
cd PetSmartAgent/MCP
AGENT_ACCESS_TOKEN=<token_from_login> .venv/bin/python main.py
```

**Ollama** (local LLM):
```bash
ollama serve qwen3:8b qwen3:14b
# or wherever your Ollama installation runs
```

**Frontend:**
```bash
cd PetSmartAgent/web
npm run dev
```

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

**"Agent is slow"**
- The agent uses local Qwen LLM via Ollama, which runs on CPU
- Planning can take 30-60s, especially with `think: true` enabled
- This is expected behavior; see `src/INNER_LOOP.md` "What broke" section

**"No plan shows up"**
- Qwen's planning quality is variable (see `src/INNER_LOOP.md` "The real finding")
- Sometimes it returns empty plans; try a simpler goal
- This is a known limitation being addressed

## What's Happening Behind the Scenes

1. **Frontend** (`web/`) — React app running on your browser
2. **APIs** (`APIs/`) — FastAPI service handling auth, data, and gateway logic
3. **Inner Loop** (`src/`) — The agent's brain; runs tasks and calls tools
4. **MCP Server** (`MCP/`) — 43 tools that interact with your data
5. **Postgres** (`MemorySetup/`) — Persistent database
6. **Ollama** (local terminal) — Qwen language model

When you submit a goal:
1. Frontend sends it to the APIs via REST
2. APIs create a `run` and spawn the inner loop
3. Inner loop calls Qwen for planning
4. Qwen creates a task list
5. Inner loop calls MCP tools for each task
6. Results update Postgres
7. APIs broadcast updates via WebSocket
8. Frontend shows updates in real-time

## Documentation

- **Frontend:** [FRONTEND.md](./FRONTEND.md) — UI/UX overview
- **APIs & Gateway:** [GATEWAY.md](./GATEWAY.md) — Auth, financial gating, approvals
- **Inner Loop:** [src/INNER_LOOP.md](./src/INNER_LOOP.md) — Agent architecture
- **Memory Setup:** [MemorySetup/README.md](./MemorySetup/README.md) — Database schemas
- **MCP Tools:** [MCP/README.md](./MCP/README.md) — Available tools & risk classes

## Next Steps

Try different goals and see how the agent handles them. Test the approval flow by booking something expensive. Check the History tab to resume old runs. Then explore the docs to understand the full system architecture.

Enjoy your Pet Family Agent! 🐕🐈
