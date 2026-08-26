import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.gateway import PendingApproval, PolicyViolation
from app.skills_policy import SkillValidationError


class ApiError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status_code, content={"error": exc.message})

    @app.exception_handler(PendingApproval)
    async def handle_pending_approval(request: Request, exc: PendingApproval):
        # 202 Accepted, not 4xx/5xx — the request was valid, the action just
        # hasn't happened yet. See Pet Family Docs/outer-loop/gateway/
        # 00 - The Policy Engine and Human Approval.md.
        return JSONResponse(
            status_code=202,
            content={"status": "pending_approval", "pending_action_id": exc.pending_action_id, "reason": exc.reason},
        )

    @app.exception_handler(PolicyViolation)
    async def handle_policy_violation(request: Request, exc: PolicyViolation):
        # A hard refusal, not a pause — see gateway.check_vaccination_requirement's
        # own docstring for why this is 403, not 202 pending_approval.
        return JSONResponse(status_code=403, content={"error": exc.message})

    @app.exception_handler(SkillValidationError)
    async def handle_skill_validation(request: Request, exc: SkillValidationError):
        return JSONResponse(status_code=422, content={"error": exc.message})

    @app.exception_handler(asyncpg.PostgresError)
    async def handle_db_error(request: Request, exc: asyncpg.PostgresError):
        # Malformed IDs, FK/check-constraint violations, etc. — almost always
        # a client input problem given how these routes are used.
        return JSONResponse(status_code=400, content={"error": str(exc)})
