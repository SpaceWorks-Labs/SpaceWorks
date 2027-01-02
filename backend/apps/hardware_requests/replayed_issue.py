"""An accepted request handed out while the server was away (decision 2406a).

The item is already out, so the rules decision 2401 added do not refuse its record; they are collected and audited.
Everything refused before 2401 (waiver, check-in, deposit, restriction, guest pass, overdue, limits) still is, and an
online issue always gets the full check. Only the replay dispatcher opens this scope. The server cannot know whether
the Station really was offline: an operator with a live lease could send a fresh handover as a replay. That operator
is identified and the unmet rules are on the record.
"""
from contextlib import contextmanager
from contextvars import ContextVar

_UNMET = ContextVar("replayed_issue_unmet", default=None)


@contextmanager
def replayed_issue():
    """Yields the set that fills with the names of the rules the recorded handover did not meet."""
    token = _UNMET.set(set())
    try:
        yield _UNMET.get()
    finally:
        _UNMET.reset(token)


def collector():
    return _UNMET.get()
