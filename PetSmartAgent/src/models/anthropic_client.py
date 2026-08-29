import os

from http_pool import get_client
from models.base import Message, ModelClient


class AnthropicClient(ModelClient):
    """Talks to the Anthropic Messages API directly over HTTP, same
    lightweight approach as OpenAIClient. Wired up but unused until a tier
    in config/models.yaml sets provider: anthropic. This is the natural
    choice for the docs' 'Claude Sonnet/Opus — senior specialist' tier if
    Ollama's local models aren't enough for a given case."""

    def __init__(
        self,
        model: str,
        think: bool | str = False,
        temperature: float | None = None,
        max_completion_tokens: int | None = None,
    ):
        self.model = model
        self.temperature = temperature
        self.think = think
        # Anthropic requires max_tokens, so unlike the other two adapters this
        # one needs a real fallback rather than omitting the parameter.
        self.max_tokens = max_completion_tokens or 4096

    async def complete(self, messages: list[Message], *, json_mode: bool = False) -> str:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set — required by a tier configured for provider: anthropic")

        system = "\n".join(m.content for m in messages if m.role == "system") or None
        turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        if json_mode:
            turns.append({"role": "user", "content": "Respond with valid JSON only, no other text."})

        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": turns,
        }
        # Omitted when a tier doesn't configure one — see TierConfig.temperature.
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if system:
            payload["system"] = system

        # Pooled, same as OpenAIClient — see http_pool. This adapter is
        # currently unused (no tier sets provider: anthropic), but keeping the
        # connection handling identical means switching a tier over doesn't
        # silently reintroduce a handshake per call.
        client = get_client("anthropic", timeout=120.0)
        res = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        res.raise_for_status()
        data = res.json()
        return "".join(block["text"] for block in data["content"] if block["type"] == "text")
