import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

CONFIG_DIR = Path(__file__).parent
PROMPTS_DIR = Path(__file__).parent.parent / "prompts"


@dataclass(frozen=True)
class TierConfig:
    name: str
    provider: str
    model: str
    # bool for Ollama's on/off thinking; a string effort level ("low"/"high")
    # for providers that grade it — OpenAI's reasoning_effort, for one.
    think: bool | str
    # None means "don't send it at all", which is not the same as sending a
    # default. Verified against gpt-5.6-luna: any explicit temperature is a
    # hard 400 ("Only the default (1) value is supported"), so a tier on that
    # model must be able to omit the parameter rather than pick a value for
    # it. Adapters treat None as "leave it out of the request".
    temperature: float | None
    # OpenAI's reasoning models reject `max_tokens` outright and require
    # `max_completion_tokens` (also verified live). Kept optional so a tier
    # only caps output when it has a reason to.
    max_completion_tokens: int | None = None


class ModelConfig:
    """Loads config/models.yaml once and gives typed access to tiers and the
    task -> tier mapping. Edit models.yaml to change models; this class is
    just the typed reader for it."""

    def __init__(self, path: Path | None = None):
        with open(path or CONFIG_DIR / "models.yaml") as f:
            self._raw = yaml.safe_load(f)

    def tier_for_task(self, task: str) -> TierConfig:
        tier_name = self._raw["tasks"].get(task)
        if not tier_name:
            raise KeyError(f"No tier assigned to task '{task}' in config/models.yaml")
        return self.tier(tier_name)

    def tier(self, tier_name: str) -> TierConfig:
        raw = self._raw["tiers"].get(tier_name)
        if not raw:
            raise KeyError(f"Unknown tier '{tier_name}' in config/models.yaml")
        return TierConfig(
            name=tier_name,
            provider=raw["provider"],
            model=raw["model"],
            think=raw.get("think", False),
            # No default: an absent `temperature:` means the tier deliberately
            # isn't setting one. Defaulting to a number here would silently
            # reintroduce the parameter that gpt-5.6-luna rejects.
            temperature=raw.get("temperature"),
            max_completion_tokens=raw.get("max_completion_tokens"),
        )

    def provider_setting(self, provider: str, key: str) -> str | None:
        raw = self._raw["providers"].get(provider, {})
        env_key = raw.get(f"{key}_env")
        return os.getenv(env_key) if env_key else None


def api_base_url() -> str:
    return os.getenv("API_BASE_URL", "http://localhost:4000")


def mcp_api_base_url() -> str:
    """Where the MCP subprocess's tool calls actually go — the agent-facing
    listener (APIs/app/main.py's agent_app, served by APIs/run_agent.py),
    which mounts every route except auth.router. mcp_client/client.py sets
    this explicitly as the MCP subprocess's API_BASE_URL rather than letting
    it inherit whatever this process's own API_BASE_URL happens to be (that
    one stays pointed at the human-facing listener, since auth_client.py's
    login/signup — used by cli.py — needs the route this one doesn't have).
    MCP is the one component in this system that turns model output into an
    HTTP request with no human reviewing it first, so it's the actual
    boundary worth restricting — not this process's own bookkeeping calls
    (state/store.py), which are code-controlled, not LLM-controlled, and
    never target a path the model gets to choose."""
    return os.getenv("MCP_API_BASE_URL", "http://localhost:4001")


def ollama_base_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


def sandbox_db_readonly_dsn() -> str | None:
    """DSN for the sandbox fallback's query_db action (src/sandbox/executor.py)
    — a dedicated read-only Postgres role (see MemorySetup/alembic/versions/
    ac3dbabb0e93_sandbox_readonly_role.py), never the main PGUSER/PGPASSWORD.
    Returns None if either half of the read-only credential isn't set, which
    executor.py treats as "query_db unavailable" rather than a crash."""
    user = os.getenv("SANDBOX_DB_RO_USER")
    password = os.getenv("SANDBOX_DB_RO_PASSWORD")
    if not user or not password:
        return None
    host = os.getenv("PGHOST", "localhost")
    port = os.getenv("PGPORT", "5442")
    database = os.getenv("PGDATABASE", "pet_family_memory")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


def mcp_server_command() -> tuple[str, str]:
    return os.getenv("MCP_PYTHON", "../MCP/.venv/bin/python"), os.getenv("MCP_SERVER_SCRIPT", "../MCP/main.py")


model_config = ModelConfig()
