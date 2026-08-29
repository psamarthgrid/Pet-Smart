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

_WORD_RE = re.compile(r"[a-z']+")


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
