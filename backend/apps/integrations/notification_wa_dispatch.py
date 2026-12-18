"""Track whether the current worker crossed a WhatsApp message boundary."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable

from .messaging.legacy_probe import ProbeDeadlineExpired, assert_before_cutoff


@dataclass
class MessageDispatch:
    dispatched: bool = False
    before_submit: Callable[[], None] | None = None


_dispatch = ContextVar("whatsapp_message_dispatch", default=None)


@contextmanager
def track_message_dispatch():
    parent = _dispatch.get()
    attempt = MessageDispatch(before_submit=parent.before_submit if parent else None)
    token = _dispatch.set(attempt)
    try:
        yield attempt
    finally:
        _dispatch.reset(token)
        if parent is not None and attempt.dispatched:
            parent.dispatched = True


def submit_message(transport, *args, cutoff=None, **kwargs):
    attempt = _dispatch.get()
    if attempt is not None and attempt.before_submit is not None:
        attempt.before_submit()
    assert_before_cutoff(cutoff)
    previously_dispatched = attempt is not None and attempt.dispatched
    if attempt is not None:
        attempt.dispatched = True
    try:
        return transport(*args, **kwargs)
    except ProbeDeadlineExpired:
        # Twilio's HTTPS handler can prove it refused locally inside the opener.
        if attempt is not None:
            attempt.dispatched = previously_dispatched
        raise
