import os

from config.settings import model_config

_SANDBOX_MODEL = "gpt-4o-mini"  # cheap default for the fallback agent's own reasoning


class SandboxUnavailable(RuntimeError):
    pass


class SandboxExecutor:
    """Fallback for Pet Family Docs/inner-loop/05 - Fallback, Evidence, and
    The Boundary.md: "a sandbox — an isolated space where the agent can
    write and run a bit of code on the spot... a fallback for one-off
    situations, not a replacement for real tools."

    This wraps OpenAI Agents SDK's real `SandboxAgent` + Docker sandbox
    client (per your instruction to use an existing library's SandboxAgent
    rather than build one) — Act (src/loop/act.py) calls this only when
    Plan proposes a task with tool_name=None, meaning no registered MCP
    tool fits.

    Requires SANDBOX_OPENAI_API_KEY (config/models.yaml `sandbox` section) —
    the fallback agent's own internal reasoning runs on an OpenAI model,
    independent of whatever tier the rest of the loop is configured to use.
    Without that key set, `is_available` is False and `run()` raises
    SandboxUnavailable instead of the run failing outright — a request that
    hits this path just gets one task marked failed with a clear reason,
    not a crashed run.

    NOTE: this integration is wired up against the real, installed
    `openai-agents` API (verified imports/signatures), but has not been
    exercised end-to-end in this environment — there's no OpenAI API key
    here to test the full round trip. Treat the exact Manifest/capabilities
    wiring as a solid first pass to verify once a real key is available,
    not as battle-tested.
    """

    @property
    def is_available(self) -> bool:
        if not model_config.sandbox_enabled:
            return False
        try:
            import docker  # noqa: F401

            import agents.sandbox  # noqa: F401
        except ImportError:
            return False
        return True

    async def run(self, task_description: str) -> dict:
        if not self.is_available:
            raise SandboxUnavailable(
                "Sandbox is unavailable — set SANDBOX_OPENAI_API_KEY (see src/.env.example) to enable the "
                "code-execution fallback for one-off tasks with no matching tool."
            )

        import docker as docker_sdk
        from agents import Agent, RunConfig, Runner
        from agents.sandbox import Manifest, SandboxAgent, SandboxRunConfig
        from agents.sandbox.capabilities.capabilities import Capabilities
        from agents.sandbox.sandboxes.docker import DockerSandboxClient

        os.environ.setdefault("OPENAI_API_KEY", os.environ["SANDBOX_OPENAI_API_KEY"])

        manifest = Manifest()
        sandbox_client = DockerSandboxClient(docker_sdk.from_env())

        fallback_agent: Agent = SandboxAgent(
            name="pet_family_fallback",
            model=_SANDBOX_MODEL,
            default_manifest=manifest,
            capabilities=Capabilities.default(),
            instructions=(
                "You are a one-off fallback for a pet-care agent. A task came up that has no dedicated tool "
                "for it. Do the smallest amount of work needed to complete the task below inside this sandbox, "
                "then report exactly what you did and found — nothing more."
            ),
        )

        result = await Runner.run(
            starting_agent=fallback_agent,
            input=task_description,
            run_config=RunConfig(sandbox=SandboxRunConfig(client=sandbox_client, manifest=manifest)),
        )
        return {"output": result.final_output}
