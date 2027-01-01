"""Which admission staff read the places of an order under. No database."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from apps.encryption.events_admission import (
    EventsAdmissionRequired, grant_scope, issue_grant, require_grant, strict_scope,
)
from apps.events import services_write_boundary, views_ticketing_staff as views

SERIES = SimpleNamespace(pk=5, makerspace_id=7)
OCCURRENCES = (11, 12)


@pytest.fixture
def boundary(monkeypatch):
    @contextmanager
    def read_boundary(target, *, actor, command, revalidate, context=None):
        assert target is SERIES and command == "views_ticketing_staff.series_places_read"
        with grant_scope():
            issue_grant(event_ids=OCCURRENCES, tenant_ids=(7,), account_ids=(), subject=(command,), capabilities=("events",))
            yield target
    monkeypatch.setattr(services_write_boundary, "read_boundary", read_boundary)


def _read(monkeypatch, *, series_staff, series=SERIES, events=OCCURRENCES):
    monkeypatch.setattr(views.event_authority, "can", lambda actor, target, permission, **_more: series_staff)
    with strict_scope(fresh=True):
        issue_grant(event_ids=OCCURRENCES[:1], tenant_ids=(7,), account_ids=(), subject=("one",), capabilities=("events",))
        with views.places_read(object(), series, 7):
            for event_id in events:
                require_grant(event_id=event_id, tenant_id=7)


def test_series_staff_read_the_places_of_every_occurrence(monkeypatch, boundary):
    _read(monkeypatch, series_staff=True)


@pytest.mark.parametrize("series", [None, SERIES], ids=["event-without-series", "staff-of-one-occurrence"])
def test_staff_of_one_event_keep_the_admission_of_that_event(monkeypatch, boundary, series):
    _read(monkeypatch, series_staff=False, series=series, events=OCCURRENCES[:1])


def test_staff_of_one_occurrence_are_admitted_for_nothing_more(monkeypatch, boundary):
    with pytest.raises(EventsAdmissionRequired):
        _read(monkeypatch, series_staff=False)
