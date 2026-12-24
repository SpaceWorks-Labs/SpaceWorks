"""backend-B09-r2 F12: the hub's travel requests and claims follow the reader's unit (PostgreSQL)."""
import pytest
from django.utils import timezone

from apps.operations.requests_hub import sources_events

from .helpers import requested, submitted
from .test_unit_scope_b22 import scoped  # noqa: F401  (fixture: a finance manager limited to one unit)

pytestmark = pytest.mark.django_db(transaction=True)


def _count(source, reader, space):
    return source(reader, space, timezone.now()).count()


def test_travel_requests_of_another_unit_are_not_in_the_hub(world, scoped, monkeypatch):  # noqa: F811
    requested(world)
    assert _count(sources_events._grant_requests, scoped.reader, world.space) == 0
    scoped.admit(world.owner)
    assert _count(sources_events._grant_requests, scoped.reader, world.space) == 1


def test_claims_of_another_unit_are_not_in_the_hub(world, scoped, monkeypatch):  # noqa: F811
    submitted(world, monkeypatch)
    assert _count(sources_events._claims, scoped.reader, world.space) == 0
    scoped.admit(world.owner)
    assert _count(sources_events._claims, scoped.reader, world.space) == 1
