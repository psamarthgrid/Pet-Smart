import os

from http_pool import get_client
from models.base import Completion, Message, ModelClient


class OpenAIClient(ModelClient):
    """Talks to the OpenAI Chat Completions API directly over HTTP — no SDK
    dependency, just to keep this adapter as lightweight as the Ollama one.

    Every parameter choice below was verified live against gpt-5.6-luna
    rather than assumed, because the reasoning-model families reject request
    shapes that work fine on older chat models:

      - `temperature` is a hard 400 ("Unsupported value: 'temperature' does
        not support 0.2 with this model. Only the default (1) value is
        supported"). So it is sent ONLY when a tier explicitly configures
        one — see TierConfig.temperature, which is None when absent.
      - `max_tokens` is a hard 400 ("Unsupported parameter ... Use
        'max_completion_tokens' instead"). Only the latter is ever sent.
      - `response_format: {"type": "json_object"}` works and returns clean
        JSON with no prose wrapper.
      - `reasoning_effort` accepts "low"/"high", which is what `think` maps
        to here (Ollama's `think` is a bool; this grades it).
    """

    def __init__(
        self,
        model: str,
        think: bool | str = False,
        temperature: float | None = None,
        max_completion_tokens: int | None = None,
    ):
        self.model = model
        self.temperature = temperature
        self.max_completion_tokens = max_completion_tokens
        # A string ("low"/"medium"/"high") passes straight through as
        # reasoning_effort. A bare True means "think harder" without saying
        # how much, which maps to "high"; False/None means don't ask for a
        # specific effort and let the model use its own default.
        self.reasoning_effort = think if isinstance(think, str) else ("high" if think else None)

    async def complete(self, messages: list[Message], *, json_mode: bool = False) -> str:
        return (await self.complete_detailed(messages, json_mode=json_mode)).text

    async def complete_detailed(self, messages: list[Message], *, json_mode: bool = False) -> Completion:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set — required by a tier configured for provider: openai")

        payload: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        # Each of these is omitted rather than defaulted — see the class
        # docstring for why sending them unconditionally is a 400.
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.max_completion_tokens is not None:
            payload["max_completion_tokens"] = self.max_completion_tokens
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        # Pooled, not per-call: a fresh client here meant a fresh TCP+TLS
        # handshake to api.openai.com on every single LLM call, and a run
        # makes dozens (44 on one measured run). See http_pool.
        client = get_client("openai", timeout=180.0)
        res = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        if res.status_code != 200:
            # Surface the API's own `param` field — it names the exact
            # offending parameter, which is the difference between a
            # five-second fix and an afternoon.
            detail = ""
            try:
                err = res.json().get("error", {})
                detail = f" (param={err.get('param')}) {err.get('message')}"
            except Exception:  # noqa: BLE001 — a non-JSON error body is still worth reporting
                detail = f" {res.text[:500]}"
            raise RuntimeError(f"OpenAI {self.model} returned {res.status_code}:{detail}")

        data = res.json()
        choice = data["choices"][0]
        content = choice["message"]["content"]

        # A reasoning model spends `completion_tokens` on hidden reasoning
        # before it writes anything. If the cap is hit during that phase
        # the call still 200s, but `content` comes back empty — which
        # would otherwise surface downstream as a confusing JSON parse
        # error rather than "you capped it too low".
        usage = data.get("usage", {}) or {}
        prompt_details = usage.get("prompt_tokens_details") or {}
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")

        if choice.get("finish_reason") == "length" and not (content or "").strip():
            raise RuntimeError(
                f"OpenAI {self.model} hit max_completion_tokens "
                f"({self.max_completion_tokens}) before emitting any content "
                f"(reasoning_tokens={reasoning}). Raise or remove the cap."
            )
        return Completion(
            text=content,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            reasoning_tokens=reasoning,
            # Verified live rather than assumed: this endpoint's cache is
            # a whole-request match (a later request whose message array
            # extends a prior one verbatim), not the partial/block-level
            # prefix caching real OpenAI documents — see loop/plan.py.
            # cache_write_tokens is reported alongside cached_tokens on
            # every call; when a call is a cache hit, cache_write_tokens
            # comes back 0 and cached_tokens carries the reused count.
            cached_tokens=prompt_details.get("cached_tokens"),
            cache_write_tokens=prompt_details.get("cache_write_tokens"),
        )
