"""Short-lived scope helpers for the decision-583 fence (split from events_admission, file ceiling)."""
from contextlib import contextmanager

from .events_admission import _Lifetime, _grant, _scope, _strict


@contextmanager
def outside_fence():
    """A NON-events private read (minor clearance, 223 (k)) made before any admission exists. Never around an events row."""
    token = _strict.set(False)
    try:
        yield
    finally:
        _strict.reset(token)


@contextmanager
def grant_scope():
    """Restore admission before a boundary releases locks or runs on_commit."""
    lifetime = _Lifetime()
    scope_token = _scope.set(lifetime)
    token = _grant.set(_grant.get())
    try:
        yield
    finally:
        lifetime.active = False
        _scope.reset(scope_token)
        _grant.reset(token)
