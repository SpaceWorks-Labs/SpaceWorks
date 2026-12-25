"""An audit log in memory, to call a service that books once per Idempotency-Key without a database (money-once)."""

from datetime import datetime, timezone
from types import SimpleNamespace

from apps.audit import command_retry

BOOKED = datetime(2026, 12, 21, 9, 30, tzinfo=timezone.utc)
ACTOR, OTHER = SimpleNamespace(pk=3), SimpleNamespace(pk=4)


class Rows:
    """`objects` of a model: `create` keeps the row, `get(pk=...)` finds it again."""

    def __init__(self, model, **defaults):
        self.model, self.defaults, self.made = model, defaults, []

    def create(self, **values):
        row = SimpleNamespace(**{**self.defaults, **values}, pk=100 + len(self.made), _meta=self.model._meta)
        self.made.append(row)
        return row

    def get(self, *, pk, **_scope):
        return next(row for row in self.made if str(row.pk) == str(pk))

    def filter(self, **_wanted):
        return self

    select_for_update = none = filter

    def first(self):
        return None

    exists = first


class Log:
    def __init__(self, monkeypatch):
        self.rows, self.objects = [], self
        monkeypatch.setattr(command_retry, "AuditLog", self)

    def record(self, actor, action, *, makerspace=None, target=None, meta=None, **_other):
        self.rows.append(SimpleNamespace(
            makerspace_id=getattr(makerspace, "pk", None), action=action, target_type=target._meta.label_lower,
            target_id=str(target.pk), meta=dict(meta or {}), created_at=BOOKED))

    def filter(self, *, action__in, **wanted):
        found = [row for row in self.rows if row.action in action__in and all(
            (row.meta.get(name[6:]) if name.startswith("meta__") else getattr(row, name)) == value
            for name, value in wanted.items())]
        return SimpleNamespace(first=lambda: found[0] if found else None)


def books_once(send, count, other):
    """`send(key, actor)` books one row per key; `other(key)` sends another body. `count()` is what was booked."""
    import pytest

    first = send("k1", ACTOR)
    assert not hasattr(first, "repeat_of")
    again = send("k1", ACTOR)
    assert again.pk == first.pk and again.repeat_of == BOOKED and count() == 1
    for changed in (lambda: other("k1"), lambda: send("k1", OTHER)):
        with pytest.raises(command_retry.IdempotencyConflict):
            changed()
    assert count() == 1
    send("k2", ACTOR)
    send("", ACTOR)
    assert count() == 3
