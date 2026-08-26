from config.settings import TierConfig, model_config
from models.anthropic_client import AnthropicClient
from models.base import ModelClient
from models.ollama_client import OllamaClient
from models.openai_client import OpenAIClient
from models.tracing import TracedClient

_ADAPTERS = {
    "ollama": OllamaClient,
    "openai": OpenAIClient,
    "anthropic": AnthropicClient,
}


class ModelRouter:
    """The 'mini call center' dispatcher: given a task name (from
    config/models.yaml's `tasks` map), returns a ready-to-use ModelClient for
    whatever tier/provider that task is currently assigned to. This is the
    only place that turns config into an actual client — the loop stages
    (plan.py, observe.py, ...) just ask for a task by name.

    Because it's the only such place, it's also where LLM tracing is applied
    (models/tracing.py): every client handed out is wrapped, so no loop stage
    needed changing to become auditable."""

    def __init__(self):
        # Keyed by TIER, not by task — several tasks share one tier (plan_tasks
        # and observe_result are both `planning`), and the underlying provider
        # client is identical for all of them. The per-task TracedClient
        # wrapper is created fresh below rather than cached, since it carries
        # the task name; caching it by tier would label an observe call as a
        # plan call the first time the tier was reused.
        self._cache: dict[str, ModelClient] = {}

    def for_task(self, task: str) -> ModelClient:
        tier = model_config.tier_for_task(task)
        return TracedClient(self._client_for_tier(tier), tier=tier, task_name=task)

    def _client_for_tier(self, tier: TierConfig) -> ModelClient:
        if tier.name not in self._cache:
            adapter_cls = _ADAPTERS.get(tier.provider)
            if not adapter_cls:
                raise KeyError(f"No adapter registered for provider '{tier.provider}' (tier '{tier.name}')")
            self._cache[tier.name] = adapter_cls(
                model=tier.model,
                think=tier.think,
                temperature=tier.temperature,
                max_completion_tokens=tier.max_completion_tokens,
            )
        return self._cache[tier.name]
