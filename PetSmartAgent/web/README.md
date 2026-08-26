# PetSmart - Pet Family Agent Frontend

A clean, simple React frontend for the Pet Family Agent system.

## Features

- **Login Page**: Email/password authentication with persistent session
- **Chat Interface**: Real-time conversation with the pet agent via WebSocket
- **Plan Sidebar**: Visual plan with task status tracking (checkboxes mark completion)
- **History Page**: View and resume past conversations
- **Logout**: Secure session termination on all pages

## Prerequisites

- Node.js 16+ (use `node -v` to check)
- The APIs service running on `http://localhost:4000` (see `../APIs/README.md`)

## Setup

```bash
cd PetSmartAgent/web
npm install
npm run dev
```

The app will start on `http://localhost:3000`.

## Development

- `npm run dev` — Start dev server with hot reload
- `npm run build` — Production build (output in `dist/`)
- `npm run preview` — Preview production build locally

## Architecture

- `src/App.jsx` — Main app component with routing
- `src/pages/` — Page components (Login, Chat, History)
- `src/lib/api.js` — API and WebSocket utilities
- `vite.config.js` — Vite configuration with API proxy

## Demo Credentials

Email: `demo@example.com`
Password: `DemoPass123!`

## How It Works

1. **Login** — authenticate with email/password, credentials persist until logout
2. **Chat** — type a goal (e.g., "Book Bella for grooming"), agent runs and shows tasks
3. **Plan Sidebar** — tracks task completion as they finish; checkboxes auto-update via WebSocket
4. **Approvals** — if an action needs approval (financial gate), approve/reject buttons appear
5. **History** — click a past run to resume it; all WebSocket updates work the same way

## API Integration

The frontend connects to the backend in two ways:

- **REST calls** via the proxy (`/api/*` → `http://localhost:4000/*`)
- **WebSocket** at `ws://localhost:4000/ws/runs/{run_id}?token={token}` for real-time updates

All API calls include the bearer token from login, automatically persisted and cleared on logout.
