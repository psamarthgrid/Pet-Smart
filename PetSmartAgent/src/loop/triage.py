"""Cheap, deterministic triage — what the Goal-stage LLM call used to do.

Why this replaced an LLM call. `route()` (a real call to the fast_routing tier,
prompts/routing.md) existed to answer three questions per turn: which
capability domains the planner needs, whether this is a pure question, and
whether the request is "complex". Measured on real traces it cost **3.4s with
0 reasoning tokens** — i.e. the time was round-trip and base model latency,
with no actual thinking to trim — and it ran on 100% of turns.

The capabilities output went away with tool-list filtering. What remained was
a binary classification (question vs. request) and a tier hint, and the tier
hint turned out to be actively unreliable: the classifier returned "complex"
on 56% of requests and disagreed with itself on identical text — the same goal
("Book Bella a grooming appointment next Thursday") measured simple, simple,
complex across three entries. Paying 3.4s for a coin flip is worse than not
asking. Complexity is now decided by evidence instead (see plan.py's
_tier_for_iteration), and the question/request split is decided here.

A heuristic is acceptable for this specific decision because BOTH failure
directions are cheap, which is not usually true of classification:

  - False positive (a request read as a question): answer() runs once, finds
    the answer isn't in context, declines, and the run falls through to the
    normal Plan loop (orchestrator._try_answer_from_context). Costs one call.
  - False negative (a question read as a request): nothing at all — the
    normal loop handles questions fine, just less cheaply.

So this is tuned conservatively: a thing is only a question when it *opens*
like one and asks for nothing to be done.
"""
import re

# Must be the FIRST word. "is Bella's rabies shot current" is a question;
# "Book a groom, is Saturday free?" is not, and opens with an imperative.
_QUESTION_OPENERS = frozenset(
    {
        "what", "which", "when", "where", "who", "whose", "why", "how",
        "is", "are", "was", "were", "am",
        "do", "does", "did",
        "can", "could", "will", "would", "should",
        "has", "have", "had",
    }
)

# Anything asking for a change to the world. Deliberately includes "should
# I switch..." territory: prompts/routing.md called that a request, not a
# question, because it invites a change — and that judgement is preserved here.
#
# Matched as whole words, never substrings. That is load-bearing: a substring
# check for "groom" would misread "when is Max's next grooming" as a booking
# request, and "order" would break "how many orders do I have".
_ACTION_VERBS = frozenset(
    {
        "book", "reserve", "schedule", "reschedule", "rebook",
        "order", "reorder", "buy", "purchase", "pay",
        "cancel", "pause", "resume", "stop", "hold", "skip",
        "update", "change", "switch", "swap", "set", "edit", "rename",
        "add", "remove", "delete", "clear",
        "confirm", "approve", "reject",
        "subscribe", "unsubscribe", "renew",
        "send", "email", "text", "call",
        "create", "make", "prep", "prepare", "arrange", "plan",
        "move", "apply", "assign", "record", "log", "register",
    }
)

# Multi-word asks for a change that no single verb above catches. The first
# entry is not hypothetical: "get us ready for the trip next week" is the exact
# request behind the failure this classification exists to prevent (20 lookups,
# nothing booked, reported as done), and none of "get", "us" or "ready" is an
# action verb on its own — "get me Bella's allergies" is a read.
#
# Matched against the normalized word sequence, not the raw string, so
# punctuation and spacing can't defeat them.
_ACTION_PHRASES = (
    ("ready", "for"),
    ("set", "up"),
    ("sign", "up"),
    ("sort", "out"),
    ("take", "care", "of"),
    ("deal", "with"),
    ("line", "up"),
)

_WORD_RE = re.compile(r"[a-z']+")


def looks_action_shaped(text: str | None) -> bool:
    """True when the household asked for something to HAPPEN, not to be told
    something.

    This is the input to the one hard completion rule: an action-shaped ask
    with zero world-changing tasks is not satisfied, decided in code, whatever
    the Validator returned (see loop/validator.py). It exists because
    `expected_outcome` is written by the PLANNER — a planner that decides
    success means "boarding availability is confirmed" defines completion down,
    and a faithful Validator would then pass a run that booked nothing. The
    shape of the ask has to come from the household's own words instead.

    Tuned deliberately toward READ when uncertain, because the two failure
    directions are not symmetric here:

      - False positive (a lookup read as an action): the goal can never close,
        summarize reports finished work as unfinished, and the household is
        told their answered question wasn't answered. Actively harmful.
      - False negative (an action read as a lookup): this rule abstains and
        the Validator decides on evidence alone — i.e. exactly today's
        behaviour, no worse.

    So a bare imperative verb is required, or one of the phrases above. Nothing
    is inferred from tone or length.
    """
    words = _WORD_RE.findall((text or "").lower())
    if not words:
        return False
    if any(word in _ACTION_VERBS for word in words):
        return True
    return any(_contains_sequence(words, phrase) for phrase in _ACTION_PHRASES)


def _contains_sequence(words: list[str], phrase: tuple[str, ...]) -> bool:
    n = len(phrase)
    return any(tuple(words[i : i + n]) == phrase for i in range(len(words) - n + 1))


def looks_like_question(text: str | None) -> bool:
    """True only for a request that asks to be told something and asks for
    nothing to be done — the same distinction prompts/routing.md drew.

    Empty/None text is not a question: that path costs nothing extra (the
    normal loop runs), whereas guessing "question" on an empty string would
    spend an answer() call on nothing.
    """
    words = _WORD_RE.findall((text or "").lower())
    if not words:
        return False
    if words[0] not in _QUESTION_OPENERS:
        return False
    return not any(word in _ACTION_VERBS for word in words)
