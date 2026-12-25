"""screens-08-r2 F11: the workspace list says which of its events the organization's own list already shows."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.models import Event
from apps.events.organizer_models import EventOrganizer
from apps.organizations import workspace_payload as payload
from apps.makerspaces.space_kind import apply_kind_defaults
from tests.makerspaces.space_pack_helpers import person
from tests.parity_0120.o_b6.helpers import workspace

pytestmark = pytest.mark.django_db


def _event(space, title, days):
    start = timezone.now() + timedelta(days=days)
    return Event.objects.create(makerspace=space, title=title, status="published", starts_at=start,
                                ends_at=start + timedelta(hours=2), capacity=10, is_public=True)


def _workspace():
    space, org = workspace("twice")
    space = apply_kind_defaults(person("twice-root", superadmin=True), space)
    org.review_status = "approved"
    org.save(update_fields=["review_status"])
    return space, org


def test_an_organized_event_is_marked_and_another_is_not():
    space, org = _workspace()
    own = _event(space, "Tournament", 1)
    _event(space, "Club night", 2)
    EventOrganizer.objects.create(event=own, organization=org)
    rows = payload.workspace_payload(org)["events"]
    assert [(row["title"], row["organized"]) for row in rows] == [("Tournament", True), ("Club night", False)]


def test_a_full_first_list_never_hides_the_other_events(monkeypatch):
    monkeypatch.setattr(payload, "EVENT_LIMIT", 1)
    space, org = _workspace()
    EventOrganizer.objects.create(event=_event(space, "Tournament", 1), organization=org)
    _event(space, "Club night", 2)
    assert [row["title"] for row in payload.workspace_payload(org)["events"]] == ["Tournament", "Club night"]


def test_an_event_missing_from_the_organizations_own_list_is_not_marked():
    """The mark repeats what the organization's own list shows, so an empty list marks nothing. A private organization
    has no page at all (its workspace block is null), so the rule is read one step lower (screens-08-r3 F1)."""
    space, org = _workspace()
    EventOrganizer.objects.create(event=_event(space, "Tournament", 1), organization=org)
    org.public_profile_enabled = False
    org.save(update_fields=["public_profile_enabled"])
    assert payload.workspace_payload(org) is None
    assert [row["organized"] for row in payload._events(space, org)] == [False]
