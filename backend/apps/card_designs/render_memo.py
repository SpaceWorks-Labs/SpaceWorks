"""Reuse shared render inputs within one chunk or request."""
from contextlib import contextmanager
from contextvars import ContextVar

_memo = ContextVar("card_render_memo", default=None)


@contextmanager
def render_scope():
    token = _memo.set({})
    try:
        yield
    finally:
        _memo.reset(token)


def memoized(group, key, load):
    cache = _memo.get()
    if cache is None:
        return load()
    key = (group, key)
    if key not in cache:
        cache[key] = load()
    return cache[key]
