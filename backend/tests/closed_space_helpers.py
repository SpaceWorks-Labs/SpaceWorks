"""Shared checks that a scheduled sweep leaves closed (archived or paused) spaces out of its bounded batch.

A closed space refuses the write, so its due rows stay due. A sweep that takes the first N due rows would
pick the same ones on every run and never reach an open space behind them.
"""
from django.core.exceptions import EmptyResultSet
from django.db.models.query import QuerySet
from django.utils import timezone

CLOSED = ("archived", "suspended")


def close(space, how):
    changes = {"archived_at": timezone.now()} if how == "archived" else {"lifecycle_state": "suspended"}
    type(space).objects.filter(pk=space.pk).update(**changes)


def sweep_queries(monkeypatch, sweep):
    """The SELECTs `sweep` would run, with every read answered empty (no database)."""
    seen = []

    def note(queryset):
        try:
            seen.append(str(queryset.query))
        except EmptyResultSet:
            pass  # `pk IN ()`: Django sends no query at all

    def fetch(queryset):
        note(queryset)
        queryset._result_cache = []

    def iterator(queryset, *args, **kwargs):
        note(queryset)
        return iter(())

    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda *args, **kwargs: {1})
    monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
    monkeypatch.setattr(QuerySet, "iterator", iterator)
    sweep()
    return seen


def assert_open_spaces_only(queries):
    assert queries
    for sql in queries:
        assert '"makerspaces_makerspace"."archived_at" IS NULL' in sql, sql
        assert '"makerspaces_makerspace"."lifecycle_state" IN (active)' in sql, sql
