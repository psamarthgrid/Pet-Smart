from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import db
from app.auth import CurrentUser, get_current_user, require_household, require_household_match
from app.embeddings import embed_text, to_pg_vector

router = APIRouter()


# Semantic recall — "anything related to Bella scratching?" Always scoped by
# household_id (and optionally pet_id); tenant isolation on this table is not
# automatic the way row-level security would be on a plain filtered query,
# so it's enforced here rather than left to the caller. require_household
# resolves household_id from the query string here (no {household_id} path
# segment on this route) — same dependency either way.
@router.get("/memory/search")
async def search_memory(
    household_id: str, query: str, pet_id: str | None = None, top_k: int | None = None, user: CurrentUser = Depends(require_household)
):
    vec = to_pg_vector(await embed_text(query))
    return await db.fetch(
        """
        SELECT id, source_type, text, metadata, created_at,
               1 - (embedding <=> $1::vector) AS similarity
        FROM public.memory_embeddings
        WHERE household_id = $2 AND ($3::uuid IS NULL OR pet_id = $3)
        ORDER BY embedding <=> $1::vector
        LIMIT $4
        """,
        vec,
        household_id,
        pet_id,
        top_k or 5,
    )


class AddMemory(BaseModel):
    household_id: str
    pet_id: str | None = None
    source_type: str
    text: str
    metadata: dict | None = None


# Lets the agent write a new observation back into semantic memory (a chat
# observation, a summarized note) so a later question can recall it.
# household_id lives in the body here, not a path/query param, so this uses
# get_current_user + an explicit match check rather than Depends(require_household)
# — that dependency would otherwise demand a spurious ?household_id= query
# param just to satisfy its own signature.
@router.post("/memory", status_code=201)
async def add_memory(body: AddMemory, user: CurrentUser = Depends(get_current_user)):
    require_household_match(user, body.household_id)
    vec = to_pg_vector(await embed_text(body.text))
    return await db.fetchrow(
        """
        INSERT INTO public.memory_embeddings (household_id, pet_id, source_type, text, metadata, embedding)
        VALUES ($1, $2, $3, $4, $5, $6::vector)
        RETURNING id, household_id, pet_id, source_type, text, metadata, created_at
        """,
        body.household_id,
        body.pet_id,
        body.source_type,
        body.text,
        body.metadata or {},
        vec,
    )
