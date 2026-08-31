"""Records every LLM call a run makes, without any loop stage knowing.

The whole design rests on one fact: ModelRouter.for_task() is the only place
in this codebase that turns config into a ModelClient. Wrap what it returns
and every call from plan.py, observe.py and summarize.py is traced with zero
changes to those files.

The run_id and the store live in a ContextVar rather than being threaded
through arguments, because plan() receives no RunState (it takes a context
dict and a router, deliberately — it's a pure function). Passing a run into
it just to enable tracing would churn every stage's signature to serve a
concern none of them have.

Nothing here may ever fail a run. A trace is diagnostic; the work is the
work. Every persistence path is best-effort, matching how StateStore's own
notify_run already treats broadcasts.
"""
from __future__ import annotations

import contextvars
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from config.settings import TierConfig
from models.base import Completion, Message, ModelClient

if TYPE_CHECKING:
    from state.store import StateStore


# Maps a config/models.yaml task name onto the loop stage a reader would
# recognize. Anything unlisted traces under its own task name rather than
# being dropped — an unexpected label beats an untraced call.
_STAGE_BY_TASK = {
    # No route_request task exists any more (see config/models.yaml), but the
    # mapping stays: agent.llm_calls still holds historic rows recorded under
    # stage "route", and keeping this makes the label's origin findable.
    "plan_tasks": "plan",
    "plan_tasks_hard": "plan",
    "answer_question": "answer",
    # observe_result is retired — that stage split into a code-only Observer
    # and the Validator below. Kept so historic agent.llm_calls rows still
    # resolve to a stage label.
    "observe_result": "observe",
    "validate_completion": "validate",
    "summarize_run": "summarize",
}


@dataclass
class TraceContext:
    """One run's tracing state. `iteration` is bumped by the orchestrator as
    it goes round the Plan/Act/Observe loop, so a trace row can say which
    pass it belonged to."""

    run_id: str
    store: "StateStore"
    iteration: int = 0
    # (iteration, base stage) -> how many times we've seen it. Used only to
    # tell a plan retry from the plan call that preceded it: plan.py fires a
    # second call in the same iteration when the model returns an empty task
    # list, and the audit page should show that as a retry rather than as two
    # indistinguishable plan calls.
    #
    # Keyed on the BASE STAGE, not task_name, specifically because the retry
    # no longer runs on the same tier as the call it follows — plan.py sends
    # it to "plan_tasks" even when the first attempt used "plan_tasks_hard"
    # (see the measurement in the comment there). Keying on task_name made
    # those two different keys, so the retry silently stopped being labelled
    # plan_retry on exactly the complex requests where it costs the most.
    _calls: Counter = field(default_factory=Counter)

    def stage_for(self, task_name: str) -> str:
        base = _STAGE_BY_TASK.get(task_name, task_name)
        key = (self.iteration, base)
        self._calls[key] += 1
        if self._calls[key] > 1 and base == "plan":
            return "plan_retry"
        return base


_current: contextvars.ContextVar[TraceContext | None] = contextvars.ContextVar("llm_trace", default=None)


def set_trace_context(run_id: str, store: "StateStore") -> TraceContext:
    ctx = TraceContext(run_id=run_id, store=store)
    _current.set(ctx)
    return ctx


def current_trace() -> TraceContext | None:
    return _current.get()


def set_iteration(n: int) -> None:
    ctx = _current.get()
    if ctx is not None:
        ctx.iteration = n


def _parsed_ok(text: str, json_mode: bool) -> bool | None:
    """None when the call wasn't asking for JSON — that's "not applicable",
    which is genuinely different from False, and the column is nullable so
    the distinction survives into the audit page."""
    if not json_mode:
        return None
    # Deliberately mirrors loop/llm_json.parse_json_response's leniency
    # (fenced JSON counts as valid) rather than being stricter than the real
    # parser, so parsed_ok=False means the run actually broke.
    from loop.llm_json import parse_json_response

    try:
        parse_json_response(text)
        return True
    except Exception:  # noqa: BLE001 — any parse failure is the answer we want
        return False


class TracedClient(ModelClient):
    """Wraps one tier's client. Same contract in, same contract out — the
    caller cannot tell the difference, which is the point."""

    def __init__(self, inner: ModelClient, tier: TierConfig, task_name: str):
        self._inner = inner
        self._tier = tier
        self._task_name = task_name

    async def complete(self, messages: list[Message], *, json_mode: bool = False) -> str:
        return (await self.complete_detailed(messages, json_mode=json_mode)).text

    async def complete_detailed(self, messages: list[Message], *, json_mode: bool = False) -> Completion:
        ctx = _current.get()
        started = time.monotonic()
        error: str | None = None
        result: Completion | None = None
        try:
            result = await self._inner.complete_detailed(messages, json_mode=json_mode)
            return result
        except Exception as err:
            # Record the failure, then re-raise untouched. A failed call is
            # the single most useful thing to have in an audit trail, so it
            # must not be the one case that goes unrecorded.
            error = f"{type(err).__name__}: {err}"
            raise
        finally:
            if ctx is not None:
                await self._record(
                    ctx=ctx,
                    messages=messages,
                    json_mode=json_mode,
                    result=result,
                    error=error,
                    duration_ms=int((time.monotonic() - started) * 1000),
                )

    async def _record(self, *, ctx, messages, json_mode, result, error, duration_ms) -> None:
        try:
            text = result.text if result else None
            await ctx.store.record_llm_call(
                ctx.run_id,
                iteration=ctx.iteration,
                stage=ctx.stage_for(self._task_name),
                task_name=self._task_name,
                tier=self._tier.name,
                provider=self._tier.provider,
                model=self._tier.model,
                prompt=[{"role": m.role, "content": m.content} for m in messages],
                response=text,
                parsed_ok=_parsed_ok(text, json_mode) if text is not None else None,
                prompt_tokens=result.prompt_tokens if result else None,
                completion_tokens=result.completion_tokens if result else None,
                reasoning_tokens=result.reasoning_tokens if result else None,
                cached_tokens=result.cached_tokens if result else None,
                cache_write_tokens=result.cache_write_tokens if result else None,
                duration_ms=duration_ms,
                error=error,
            )
        except Exception as err:  # noqa: BLE001
            # Never let a tracing failure surface. Unlike notify_run, this
            # says something on the way past — a systematically broken trace
            # that is also silent is indistinguishable from a working one.
            print(f"[trace] failed to record {self._task_name}: {err}", file=sys.stderr)
