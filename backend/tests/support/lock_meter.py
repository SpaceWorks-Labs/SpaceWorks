"""Count the queries of one call and time how long its space row lock is held (PostgreSQL only)."""
from contextlib import contextmanager
from time import monotonic

from django.db import connection, transaction

_SPACE_LOCK = 'UPDATE OF "makerspaces_makerspace"'


class Meter:
    queries = 0
    locked_at = released_at = None

    @property
    def seconds_held(self):
        return self.released_at - self.locked_at


@contextmanager
def space_lock_meter():
    """The call inside must open and commit its own transaction (use a `transaction=True` test)."""
    meter = Meter()

    def wrapper(execute, sql, params, many, context):
        if meter.released_at is None:
            meter.queries += 1
        result = execute(sql, params, many, context)
        if meter.locked_at is None and _SPACE_LOCK in sql:
            meter.locked_at = monotonic()
            # Registered first, so it runs first after the commit that releases the lock.
            transaction.on_commit(lambda: setattr(meter, "released_at", monotonic()))
        return result

    with connection.execute_wrapper(wrapper):
        yield meter
    assert meter.locked_at is not None and meter.released_at is not None, "no space lock was taken"
