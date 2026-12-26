"""Inheritance preview and PATCH use the same schedule/detail grant calculation."""
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.events import services
from apps.events.models import EventStaffGrant
from tests.events.collab_helpers import client_for
from tests.events.test_staff_grant_series_matrix import series_fixture
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
EMPTY = {"price_drop": {"items": [], "count": 0, "truncated": False, "totals": [],
                        "other_currency": {"count": 0, "items": [], "currencies": []},
                        "not_covered": {"count": 0, "items": []}}}


@pytest.mark.parametrize("field", ["starts_at", "ends_at"])
@pytest.mark.parametrize("held", ["publish_schedule", "edit_details"])
@pytest.mark.parametrize("mixed", [False, True])
def test_occurrence_inheritance_preview_matches_real_schedule_authority(field, held, mixed):
    manager, helper, series = series_fixture(held)
    event = series.occurrences.get()
    services.update_event(event, actor=manager, starts_at=event.starts_at + timedelta(minutes=10),
                          ends_at=event.ends_at + timedelta(minutes=10))
    event.refresh_from_db()
    original = getattr(event, field)
    grants = list(EventStaffGrant.objects.filter(user=helper).values())
    payload = {"inherit_fields": [field], **({"title": "Mixed edit"} if mixed else {})}
    url = reverse("admin-event-detail", args=[event.pk])
    client = client_for(helper)
    before = domain_snapshot()
    preview = client.patch(url + "?price_drop_preview=1", payload, format="json")
    allowed = held == "publish_schedule" and not mixed
    expected = (200, None) if allowed else (403, "permission_denied")
    assert response_pair(preview) == expected, preview.data
    if allowed:
        assert preview.data == EMPTY
    assert domain_snapshot() == before
    event.refresh_from_db()
    assert getattr(event, field) == original
    assert field in event.series_override_fields

    response = client.patch(url, payload, format="json")
    assert response_pair(response) == expected, response.data
    event.refresh_from_db()
    if allowed:
        assert getattr(event, field) != original
        assert field not in event.series_override_fields
    else:
        assert domain_snapshot() == before
        assert getattr(event, field) == original and event.title != "Mixed edit"
    assert list(EventStaffGrant.objects.filter(user=helper).values()) == grants
