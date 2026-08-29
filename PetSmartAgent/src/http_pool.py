"""Process-wide pooled httpx clients.

Why this exists, measured rather than assumed: every outbound HTTP call site
in src/ used to open its own `httpx.AsyncClient` inside an `async with`, which
means a fresh TCP + TLS handshake **per call** — and from inside the agent
container that handshake crosses the Docker Desktop VM boundary. A single run
makes dozens of these: one per LLM call (models/*_client.py), and roughly two
per state mutation (state/store.py — the write plus its notify_run). Traces
measured 44 LLM calls on one real run and ~150 state round trips on a complex
one, each paying setup cost that a reused connection does not.

httpx does keep-alive connection pooling internally, but only across calls
that share a client object. So the fix is simply to stop throwing the client
away: one client per (name, base_url, timeout), created on first use and
reused for the life of the process.

Two constraints this shape respects:

  - **Created lazily, never at import time.** An `httpx.AsyncClient` binds to
    the running event loop; building one at module scope would bind it to
    whatever loop happened to be current at import (or none), which breaks
    the moment the real loop starts.
  - **Closed explicitly before the process exits.** The inner loop's entry
    point (run_from_token.py) is a bare one-shot script — `asyncio.run(main())`
    and then the interpreter goes away — so there is no framework lifespan to
    hook. It calls `aclose_all()` itself. Without that, connections are left
    to the garbage collector and httpx logs unclosed-client warnings.

No lock is needed around creation despite the concurrency in gather_context:
the check-and-insert below has no `await` between reading `_clients` and
writing it, and asyncio is cooperatively scheduled on one thread, so two
coroutines cannot interleave inside it.
"""
import httpx

_clients: dict[tuple, httpx.AsyncClient] = {}


def get_client(name: str, *, base_url: str = "", timeout: float = 30.0) -> httpx.AsyncClient:
    """The shared client for this (name, base_url, timeout). `name` only keeps
    unrelated callers from sharing a client whose settings they didn't choose —
    base_url and timeout are part of the key because changing either genuinely
    needs a different client."""
    key = (name, base_url, timeout)
    client = _clients.get(key)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(base_url=base_url, timeout=timeout) if base_url else httpx.AsyncClient(timeout=timeout)
        _clients[key] = client
    return client


async def aclose_all() -> None:
    """Close every pooled client. Safe to call more than once, and never
    raises: this runs on the way out of a process that has already done its
    real work, so a failure to close a connection must not turn a successful
    run into a failed one."""
    for client in list(_clients.values()):
        try:
            await client.aclose()
        except Exception:  # noqa: BLE001 — teardown must not mask the run's own outcome
            pass
    _clients.clear()
