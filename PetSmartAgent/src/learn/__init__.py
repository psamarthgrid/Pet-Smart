"""Learning layer — the fourth layer under Interaction / Context / Agent.

Runs after the agent layer has already delivered its response, and decides
what from the turn is worth remembering past this conversation. Three
destinations, three appliers, one extraction call:

  preferences.py  values for slots the schema already has (pet_*_prefs)
  skills.py       rules in the household's own words (skills.skills)
  memory.py       observations worth recalling later (memory_embeddings)

`layer.learn()` is the only thing outside this package should import; see its
docstring for why this is a separate layer rather than more instructions in
the planning prompt.
"""

from learn.layer import learn

__all__ = ["learn"]
