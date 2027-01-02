"""Strict product xfails must never absorb a broken fixture or first request."""
from contextlib import contextmanager


class ReplayMismatch(AssertionError):
    """Only the known replay assertion failed, after its baseline succeeded."""


@contextmanager
def replay_assertion():
    try:
        yield
    except AssertionError as error:
        raise ReplayMismatch(str(error)) from error
