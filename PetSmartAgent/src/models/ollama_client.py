import httpx

from config.settings import ollama_base_url
from models.base import Message, ModelClient


class OllamaClient(ModelClient):
    def __init__(
        self,
        model: str,
        think: bool | str = False,
        temperature: float | None = None,
        max_completion_tokens: int | None = None,
    ):
        self.model = model
        self.think = think
        self.temperature = temperature
        self.max_completion_tokens = max_completion_tokens

    async def complete(self, messages: list[Message], *, json_mode: bool = False) -> str:
        options: dict = {}
        # Omitted when a tier doesn't configure one, so Ollama applies the
        # model's own default rather than this adapter inventing a value.
        if self.temperature is not None:
            options["temperature"] = self.temperature
        if self.max_completion_tokens is not None:
            options["num_predict"] = self.max_completion_tokens

        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "think": self.think,
            "options": options,
        }
        if json_mode:
            payload["format"] = "json"

        # think=true (the deep_reasoning tier) is dramatically slower on CPU —
        # verified against a real timeout at 120s during testing — so this
        # needs real headroom, not a typical HTTP-call timeout.
        async with httpx.AsyncClient(base_url=ollama_base_url(), timeout=600.0) as client:
            res = await client.post("/api/chat", json=payload)
            res.raise_for_status()
            data = res.json()
            return data["message"]["content"]
