"""How long a payment provider may take while a checkout holds its rows.

Opening a hosted page or a native payment keeps the charge, the space's payment settings and, for platform accounts,
the one platform row locked during the provider's answer, so that one charge gets one page. Every other checkout that
needs those rows waits. Under `locked_provider_time` all calls together get `LOCKED_SECONDS` and none is repeated;
the fixed idempotency keys give the person's next try the same page. Elsewhere a caller's own limit applies.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

LOCKED_SECONDS = 8
CONNECT_SECONDS = 2
_window = ContextVar("payment_provider_window", default=None)


@contextmanager
def locked_provider_time(seconds=LOCKED_SECONDS):
    """Bound the provider calls made inside. The time starts with the first call, not while waiting for the locks."""
    token = _window.set({"seconds": seconds, "ends": None})
    try:
        yield
    finally:
        _window.reset(token)


def is_bounded():
    return _window.get() is not None


def seconds_left(limit, refusal):
    """What the next call may take: `limit`, or what is left of the time under the locks; `refusal` when none is."""
    window = _window.get()
    if window is None:
        return limit
    if window["ends"] is None:
        window["ends"] = monotonic() + window["seconds"]
    left = window["ends"] - monotonic()
    if left < 1:
        raise refusal("The payment provider is too slow right now. Try again in a moment.")
    return min(limit, left)
