from dataclasses import dataclass

from triggers.base import Trigger


@dataclass(frozen=True)
class Goal:
    """Goal stage — Pet Family Docs/inner-loop/01 - The Five Stages.md:
    'Someone asks for something... Just a sentence, nothing structured
    needed.' Deliberately thin: this stage's only job is turning whatever
    triggered the run into the one thing every later stage needs, the
    household to scope everything to. It does not resolve an unknown
    household from free text — per the Six-Step Request Flow doc, identity
    is established by authentication/routing *before* the Agent Engine (and
    therefore before this loop) ever sees the request, so household_id is
    expected to already be known by the time a Trigger reaches here.
    """

    text: str
    household_id: str


def intake(trigger: Trigger) -> Goal:
    if not trigger.household_id:
        raise ValueError(
            "Trigger has no household_id — resolving an unknown household from free text is an "
            "authentication/routing concern (see Six-Step Request Flow doc, step 2), not something "
            "this stage does. Resolve it first (e.g. via the resolve_household MCP tool) and construct "
            "the Trigger with it set."
        )
    return Goal(text=trigger.goal_text, household_id=trigger.household_id)
