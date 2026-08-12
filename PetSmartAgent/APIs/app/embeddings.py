import os

import httpx

DIM = 1536


def _pseudo_embedding(text: str, dim: int = DIM) -> list[float]:
    """Deterministic, non-semantic placeholder — same idea as the random
    vectors in MemorySetup/sql/9xx seed files. Two different strings get two
    different vectors, but 'grain-free' and 'no wheat' won't land anywhere
    near each other. This exists so every search endpoint is runnable
    end-to-end without an API key; swap in the OpenAI branch below for real
    semantic search."""
    seed = 0
    for ch in text:
        seed = (seed * 31 + ord(ch)) & 0xFFFFFFFF
    vec = []
    for _ in range(dim):
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        vec.append((seed / 4294967295) * 2 - 1)
    return vec


async def _openai_embedding(text: str) -> list[float]:
    async with httpx.AsyncClient() as client:
        res = await client.post(
            "https://api.openai.com/v1/embeddings",
            headers={
                "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"),
                "input": text,
            },
        )
        res.raise_for_status()
        return res.json()["data"][0]["embedding"]


async def embed_text(text: str) -> list[float]:
    if os.getenv("OPENAI_API_KEY"):
        return await _openai_embedding(text)
    return _pseudo_embedding(text)


def to_pg_vector(vec: list[float]) -> str:
    """pgvector accepts a bracketed literal ('[0.1,0.2,...]') cast with
    ::vector — asyncpg has no native vector type."""
    return "[" + ",".join(str(v) for v in vec) + "]"
