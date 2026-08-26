# PetSmart Frontend

A clean, modern React interface for the Pet Family Agent system. Built with Vite, persists authentication tokens in localStorage, and uses WebSocket for real-time task updates.

## ✓ Completed Features

### 1. **Login & Persistent Authentication**
- Email/password login form with persistent session (localStorage)
- Sign-up flow for new users
- Demo credentials: `demo@example.com` / `DemoPass123!`
- Logout button clears token and session state

### 2. **Chat Interface**
- Start new conversations with natural language goals
- Real-time task display as the agent runs
- Status indicators for each task (done, running, failed, awaiting_approval)
- WebSocket integration for instant updates
- Follow-up messages to continue conversations
- Final response display from the agent

### 3. **Plan Sidebar**
- Collapsible list of tasks from current plan
- Checkboxes auto-check when tasks complete
- Color-coded by status (green=done, red=failed, yellow=awaiting, blue=running)
- Strikethrough text for completed tasks
- Real-time sync via WebSocket

### 4. **Approval Workflow**
- Displays approval requests when financial gates trigger
- Approve/Reject buttons for policy-gated actions
- Updates run state after approval decision
- Integrated with the gateway system (see `../GATEWAY.md`)

### 5. **History Page**
- Lists all past conversations
- Shows status, task progress, creation time
- Click to resume any past run in the Chat tab
- Refresh button to reload list

### 6. **Responsive Design**
- Clean, minimal UI with consistent styling
- Color scheme: blues/purples for branding, semantic colors for status
- Graceful mobile fallback (plan sidebar hides on small screens)
- Smooth animations and transitions

## Technical Details

**Stack:**
- React 18 + JSX
- Vite (dev server with hot reload)
- Plain CSS (no frameworks, fully self-contained)
- WebSocket for real-time updates

**Server Communication:**
- REST API calls via fetch (with bearer token in Authorization header)
- WebSocket at `ws://localhost:4000/ws/runs/{run_id}?token=...`
- All requests authenticated; logout clears token

**State Management:**
- React hooks (useState, useEffect)
- localStorage for auth token, household_id, and email
- WebSocket subscriptions per run (auto-cleanup on disconnect)

**Code Structure:**
```
web/
├── src/
│   ├── App.jsx                    # Main app, routing, header/logout
│   ├── App.css
│   ├── pages/
│   │   ├── LoginPage.jsx          # Login/signup form
│   │   ├── LoginPage.css
│   │   ├── ChatPage.jsx           # Chat + plan sidebar
│   │   ├── ChatPage.css
│   │   ├── HistoryPage.jsx        # Conversation list
│   │   └── HistoryPage.css
│   ├── lib/
│   │   └── api.js                 # API client + WebSocket connection
│   └── main.jsx                   # React entry point
├── index.html                     # HTML skeleton
├── vite.config.js                 # Vite config with API proxy
├── package.json
└── README.md
```

## Running the Frontend

```bash
cd PetSmartAgent/web
npm install          # (already done)
npm run dev          # Start dev server on http://localhost:3000
```

The frontend automatically proxies `/api/*` calls to `http://localhost:4000`, so all API requests work seamlessly.

## What's Connected

- **APIs** (`http://localhost:4000`): All REST calls go here
- **Inner Loop** (`../src/`): The agent runs when you create a new run
- **MCP Server** (`../MCP/`): Tools are called during agent execution
- **Postgres DB** (`localhost:5442`): All data persists here

## Known Limitations / Not Built

- No user preferences or settings page (future work)
- No skill creation UI (skills are a future feature)
- Approval notifications are in-page only (no email/push)
- No multi-user support yet (single household per login)
- No custom model selection UI (config in `../src/config/models.yaml`)

## Example Flow

1. **User logs in** with email/password → token stored in localStorage
2. **Types a goal** ("Book Bella a grooming appointment this Friday")
3. **Frontend creates a run** via `POST /agent/runs`, gets back `run_id`
4. **WebSocket connects** at `ws://.../ws/runs/{run_id}?token=...`
5. **Agent runs** (in `../src/`), calls tools, updates Postgres
6. **APIs broadcast updates** via WebSocket when state changes
7. **Plan sidebar updates** in real-time as tasks complete
8. **If a gate triggers** (e.g., booking costs $50 > $50 threshold), approval card appears
9. **User taps "Approve"**, gateway executes the action, plan updates
10. **Agent continues**, final response displays, run marked complete

## Next Steps

The frontend is fully functional and can be deployed as-is. Potential enhancements:
- Add a settings page for model/gateway threshold preferences
- Build a mobile app version (React Native)
- Integrate with a push notification service for approvals
- Add voice input/output for conversational UX
- Build a dashboard with usage stats and household insights
