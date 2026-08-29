"""Memory Consolidator — the applier half.

The thinnest of the three, and the one with the weakest guard: unlike
skills.skills (unique index) and pet_*_prefs (one row per pet),
memory_embeddings has no uniqueness constraint at all, so nothing at the
storage layer stops the same observation being written once per turn forever.
Dedup is therefore this module's whole job.

Two checks, because neither is sufficient alone:
  - exact, on normalized text — cheap, and correct even when the API is
    running on the deterministic placeholder embedding (see
    APIs/app/embeddings.py), where a similarity score means nothing.
  - semantic, on the similarity the search route already returns — catches
    the same observation in different words, which is the common case.

This is also the component best suited to a deferred whole-conversation
sweep rather than a per-turn call: merging six turns of "Bella scratched
again" into one observation needs the whole conversation, and nothing breaks
by it being late. It ships per-turn for now; if memory_embeddings gets noisy,
this is the piece to move.
"""

import sys

from learn.skills import normalize_rule

_SOURCE_TYPE = "chat_observation"
# Above this, treat an existing memory as the same observation. Deliberately
# high: a false "already known" silently loses an observation, while a false
# miss only costs one near-duplicate row.
_SIMILARITY_THRESHOLD = 0.92
_SEARCH_TOP_K = 3


async def _already_known(text: str, pet_id: str | None, *, mcp, household_id: str) -> bool:
    try:
        hits = await mcp.call_tool(
            "search_pet_memory",
            {"household_id": household_id, "query": text, "pet_id": pet_id, "top_k": _SEARCH_TOP_K},
        )
    except Exception as err:  # noqa: BLE001
        # Search failing is not a reason to skip the write — but it does mean
        # we're writing blind, so say so.
        print(f"[learn] memory dedup search failed, writing anyway: {err}", file=sys.stderr)
        return False

    candidate = normalize_rule(text)
    for hit in hits if isinstance(hits, list) else []:
        if not isinstance(hit, dict):
            continue
        if normalize_rule(hit.get("text", "")) == candidate:
            return True
        similarity = hit.get("similarity")
        if isinstance(similarity, (int, float)) and similarity >= _SIMILARITY_THRESHOLD:
            return True
    return False


async def apply_memories(memories: list[dict], *, mcp, identity, household_id: str, pet_names: dict) -> list[str]:
    learned = []
    for memory in memories:
        pet_id, text = memory["pet_id"], memory["text"]
        if pet_id is not None:
            try:
                identity.check(pet_id=pet_id)
            except PermissionError as err:
                print(f"[learn] refusing memory write: {err}", file=sys.stderr)
                continue

        if await _already_known(text, pet_id, mcp=mcp, household_id=household_id):
            continue

        try:
            await mcp.call_tool(
                "add_pet_memory",
                {"household_id": household_id, "pet_id": pet_id, "source_type": _SOURCE_TYPE, "text": text},
            )
        except Exception as err:  # noqa: BLE001 — a failed learning write must not fail the run
            print(f"[learn] add_pet_memory failed for {text!r}: {err}", file=sys.stderr)
            continue

        who = pet_names.get(pet_id)
        learned.append(f"noted about {who}: {text}" if who else f"noted: {text}")
    return learned
