"""screens-08-r3 F1: which workspace events are marked as already shown in the organization's own list (no database)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from apps.events import website_visibility
from apps.makerspaces import editions
from apps.organizations import public_catalog, workspace_payload as payload
from apps.separability import registry

START = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
SPACE = SimpleNamespace(timezone="Asia/Kolkata")


class Events(list):
    """As much of a queryset as the payload uses."""

    def order_by(self, *fields):
        return self

    def values(self, field):
        return {event.pk for event in self}

    def filter(self, pk__in):
        return Events(event for event in self if event.pk in pk__in)

    def exclude(self, pk__in):
        return Events(event for event in self if event.pk not in pk__in)


def _event(pk):
    start = START + timedelta(days=pk)
    return SimpleNamespace(pk=pk, title=f"Event {pk}", starts_at=start, ends_at=start, location="", public_token=pk,
                           timezone_name="Europe/Berlin" if pk == 2 else "Asia/Kolkata")


@pytest.fixture
def shown(monkeypatch):
    """The payload's (title, organized) pairs for the space's events and the ids in the organization's own list."""
    monkeypatch.setattr(registry, "runtime_active", lambda app: True)
    monkeypatch.setattr(editions, "public_surface_available", lambda key: True)
    monkeypatch.setattr(payload, "module_available", lambda key: True)
    monkeypatch.setattr(payload, "module_enabled", lambda space, key: True)
    monkeypatch.setattr(payload, "EVENT_LIMIT", 2)

    def rows(listed, own):
        monkeypatch.setattr(website_visibility, "listed_events", lambda space: Events(map(_event, listed)))
        monkeypatch.setattr(public_catalog, "public_events_for", lambda organization, **_more: Events(map(_event, own)))
        return [(row["title"], row["organized"]) for row in payload._events(SPACE, object())]
    return rows


def test_an_event_shows_in_its_own_zone_not_the_spaces(shown):
    shown([1, 2], [])
    zones = [row["timezone"] for row in payload._events(SPACE, object())]
    assert zones == ["Asia/Kolkata", "Europe/Berlin"]  # decision 2236


def test_only_events_of_the_organizations_own_list_are_marked(shown):
    assert shown([1, 2], [2, 9]) == [("Event 1", False), ("Event 2", True)]
    assert shown([1, 2], []) == [("Event 1", False), ("Event 2", False)]  # an organization without a public list


def test_a_full_own_list_never_hides_the_other_events(shown):
    assert shown([1, 2, 3, 4], [1, 2, 3]) == [("Event 1", True), ("Event 2", True), ("Event 4", False)]


def test_a_past_event_of_the_organization_shows_in_its_own_zone_too(monkeypatch):
    from apps.makerspaces import public_page_access
    monkeypatch.setattr(public_page_access, "canonical_url", lambda *_args: "https://lab.example.test")
    event = _event(2)
    event.description, event.makerspace = "Past", SimpleNamespace(name="Lab", timezone="Asia/Kolkata")
    assert public_catalog.archive_card(event)["timezone"] == "Europe/Berlin"
