from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from app import db, gateway
from app.errors import register_exception_handlers
from app.routers import agent_runs, auth, event_log, food_orders, gateway_admin, households, loyalty, memory, petshotel, pets, salon, skills, ws


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    # Boot-time guarantee, not a per-request check — see
    # gateway.assert_gate_coverage's own docstring. Runs once per process,
    # so it applies the same to both the human-facing and agent-facing
    # listeners below (whichever one imports this module first).
    await gateway.assert_gate_coverage()
    yield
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


def _build_app(*, include_auth: bool) -> FastAPI:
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
