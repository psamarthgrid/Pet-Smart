from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class Completion:
    """A reply plus whatever the provider reported about its cost. Token
    counts are all optional because not every provider returns them and a
    missing count must never be confused with zero."""

    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_tokens: int | None = None
    # How many of prompt_tokens were served from the provider's prompt
    # cache, and how many were newly written to it — see models/tracing.py
    # and loop/plan.py's growing-conversation design for why this matters:
    # it's what makes the cache benefit measurable rather than assumed.
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None


class ModelClient(ABC):
    """Every provider adapter (Ollama, OpenAI, Anthropic, ...) implements
    this one method. Swapping a tier's provider in config/models.yaml only
    works because every adapter honors the same contract — the loop code
    never talks to a provider SDK directly."""

    @abstractmethod
    async def complete(self, messages: list[Message], *, json_mode: bool = False) -> str:
        """Returns the assistant's reply text. If json_mode is True, the
        adapter should do whatever the provider supports to force valid JSON
        output (e.g. Ollama's format="json")."""
        raise NotImplementedError

    async def complete_detailed(self, messages: list[Message], *, json_mode: bool = False) -> Completion:
        """Same call, but also reporting token usage when the provider gives
        it. Adapters override this and let complete() delegate to it; the
        default below means an adapter that hasn't bothered still works and
        simply reports no usage. Only models/tracing.py cares — every loop
        stage keeps calling complete() and stays unaware this exists."""
        return Completion(text=await self.complete(messages, json_mode=json_mode))
