from triggers.base import Trigger


def from_chat_message(text: str, household_id: str | None = None, channel: str | None = None) -> Trigger:
    """One message from a person — the common case. `household_id` is
    optional because a request can arrive before it's resolved (e.g. 'get
    us ready for the trip' before we know which household); the Goal stage
    resolves it via `resolve_household` if it's missing (see loop/goal.py)."""
    return Trigger(type="chat", household_id=household_id, goal_text=text, source=channel)
