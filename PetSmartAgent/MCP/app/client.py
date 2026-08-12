import os

import httpx


def _base_url() -> str:
    return os.getenv("API_BASE_URL", "http://localhost:4000")


def _clean(params: dict | None) -> dict | None:
    if not params:
        return None
    return {k: v for k, v in params.items() if v is not None}


async def _request(method: str, path: str, *, params: dict | None = None, json: dict | None = None):
    async with httpx.AsyncClient(base_url=_base_url(), timeout=30.0) as client:
        res = await client.request(method, path, params=_clean(params), json=json)
        data = res.json() if res.content else None
        if res.is_error:
            message = data.get("error") if isinstance(data, dict) else res.text
            raise RuntimeError(f"{method} {path} failed ({res.status_code}): {message}")
        return data


class api:
    @staticmethod
    async def get(path: str, params: dict | None = None):
        return await _request("GET", path, params=params)

    @staticmethod
    async def post(path: str, json: dict | None = None):
        return await _request("POST", path, json=json or {})

    @staticmethod
    async def patch(path: str, json: dict | None = None):
        return await _request("PATCH", path, json=json or {})
