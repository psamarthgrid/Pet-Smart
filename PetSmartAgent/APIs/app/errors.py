import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status_code, content={"error": exc.message})

    @app.exception_handler(asyncpg.PostgresError)
    async def handle_db_error(request: Request, exc: asyncpg.PostgresError):
        # Malformed IDs, FK/check-constraint violations, etc. — almost always
        # a client input problem given how these routes are used.
        return JSONResponse(status_code=400, content={"error": str(exc)})
