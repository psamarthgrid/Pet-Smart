from dataclasses import dataclass
from typing import Literal

TriggerType = Literal["chat", "scheduled", "event"]


@dataclass(frozen=True)
class Trigger:
    """What set a run in motion — per Pet Family Docs/inner-loop/04 -
    Iteration and Long-Running Workflows.md: 'the exact same five-stage
    loop... just triggered by a timer or an event instead of a message.'
    The orchestrator (loop/orchestrator.py) only ever consumes a Trigger —
    it doesn't know or care whether a person typed something or a scheduler
    fired, which is what lets both use the same Goal -> Context -> Plan ->
    Act -> Observe engine.
    """

    type: TriggerType
    household_id: str | None
    goal_text: str
    source: str | None = None  # e.g. a channel id for chat, a routine name for scheduled/event
