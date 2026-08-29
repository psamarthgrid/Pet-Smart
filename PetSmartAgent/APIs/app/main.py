from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from app import db, gateway, ws_manager
from app.errors import register_exception_handlers
from app.routers import agent_runs, auth, event_log, food_orders, gateway_admin, households, loyalty, memory, petshotel, pets, salon, skills, ws


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    # Live updates have to cross process boundaries: the agent posts its
    # notify to whichever listener it can reach, while the browser's socket
    # lives in this process. See ws_manager's module docstring.
    await ws_manager.start_listener()
    # Boot-time guarantee, not a per-request check — see
    # gateway.assert_gate_coverage's own docstring. Runs once per process,
    # so it applies the same to both the human-facing and agent-facing
    # listeners below (whichever one imports this module first).
    await gateway.assert_gate_coverage()
    yield
    await ws_manager.stop_listener()
    await db.disconnect()


# Every router except auth.router — auth.py issues NEW tokens (login/signup);
# it is not involved in verifying a token a caller already has, which every
# route below still does via Depends(get_current_user) regardless of which
# app instance serves it. Kept as one tuple so the two apps below can never
# drift out of sync except by the one deliberate exclusion.
_ROUTERS_EXCEPT_AUTH = (
    households.router,
    pets.router,
    memory.router,
    food_orders.router,
    salon.router,
    petshotel.router,
    loyalty.router,
    event_log.router,
    agent_runs.router,
    gateway_admin.router,
    skills.router,
    ws.router,
)


def _base_app() -> FastAPI:
    """CORS, error handlers and /health — identical for every listener, so
    they are built in one place rather than copied per app."""
    built = FastAPI(title="Pet Family APIs", lifespan=lifespan)

    # CORS must be added before exception handlers and routes
    built.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "ws://localhost:3000",
            "ws://127.0.0.1:3000",
            "*",
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        max_age=3600,
    )

    register_exception_handlers(built)

    @built.get("/health")
    async def health():
        return {"status": "ok"}

    return built


def _build_app_auth_only() -> FastAPI:
    """Only auth.router. Deliberately not _build_app(include_auth=True) with
    the rest stripped — this app must be incapable of serving household data,
    not merely configured not to."""
    built = _base_app()
    built.include_router(auth.router)
    return built


def _build_app(*, include_auth: bool) -> FastAPI:
    built = _base_app()

    routers = (auth.router, *_ROUTERS_EXCEPT_AUTH) if include_auth else _ROUTERS_EXCEPT_AUTH
    for router in routers:
        built.include_router(router)

    return built


# The human-facing listener — every route, including auth.router. This is
# what the frontend (web/) and cli.py log in against, and what run.py serves
# on API_PORT (default 4000). Unchanged behavior/name, so `app.main:app` in
# run.py and anything else that imports it keeps working.
app = _build_app(include_auth=True)

# The agent-facing listener — same routes minus auth.router, so
# POST /auth/login and /auth/signup don't exist here at all: not filtered,
# not blocked, absent. This is what src/config/settings.py's
# mcp_api_base_url() points MCP's outbound calls at (see
# src/mcp_client/client.py) — the actual boundary that matters, since MCP is
# the one component that turns model output into an HTTP request without a
# human reviewing it first. Every other route a legitimate tool call needs
# (pets, salon, petshotel, gateway reads, agent bookkeeping) is still here,
# with the exact same Depends(get_current_user)/require_household_match
# checks as the main listener — this app narrows WHAT'S REACHABLE, not
# WHO'S ALLOWED once something is reached. Served by run_agent.py on
# AGENT_API_PORT (default 4001). See Pet Family Docs/outer-loop/gateway/00
# and the Policy vs Skill design: this is what makes 'the agent may not
# touch policy' hold even if a credential ever reached the agent's context
# (pasted in chat, stored as a pet attribute, carried in a run summary) —
# there's no route here for it to log in with, regardless of what it knows.
agent_app = _build_app(include_auth=False)

# The auth-ONLY listener: POST /auth/login and /auth/signup, and nothing else.
#
# This exists because excluding auth.router from the app the agent talks to
# turned out not to be enough on its own. A push-based dispatch (APIs POSTs a
# turn to the agent) requires the two to share a Docker network, and Docker
# networks are bidirectional — so an agent configured to call :4001 could
# still address the :4000 listener by name and reach POST /auth/login there.
# Verified from inside the agent container: 404 on the agent-facing listener,
# 200 on the human-facing one.
#
# Splitting auth into its own process is what makes the boundary topological
# instead of merely configured: run this on a network the agent is not on,
# and there is no host it can address that answers /auth/login at all. See
# the `auth` service and the network layout in docker-compose.yml.
auth_app = _build_app_auth_only()
